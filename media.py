"""Book media backed by PostgreSQL before migration and by private S3 objects after it."""
import os
from functools import lru_cache
from hashlib import sha256
from io import BytesIO

from flask import Blueprint, Response, abort, jsonify, request
from minio import Minio
from minio.error import S3Error
from urllib3 import PoolManager
from urllib3.exceptions import HTTPError

from db import DB

BUCKET = "library-media"
PNG = b"\x89PNG\r\n\x1a\n"
LIMIT = 8 * 1024 * 1024
media = Blueprint("media", __name__)


@lru_cache(maxsize=1)
def storage():
    return Minio(os.environ["LIBRARY_S3_ENDPOINT"],
                 access_key=os.environ["LIBRARY_S3_ACCESS"],
                 secret_key=os.environ["LIBRARY_S3_SECRET"],
                 secure=False, region="us-east-1",
                 http_client=PoolManager(timeout=5.0, retries=False))


def object_key(kind, content):
    return f"{kind}s/{sha256(content).hexdigest()}.png"


def store_object(kind, content):
    key = object_key(kind, content)
    storage().put_object(BUCKET, key, BytesIO(content), len(content), content_type="image/png")
    return key


def fetch_object(key):
    response = storage().get_object(BUCKET, key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


@media.app_errorhandler(S3Error)
@media.app_errorhandler(HTTPError)
def unavailable(error):
    return jsonify(error="Файл временно недоступен"), 503


@media.get("/api/books/<int:book_id>")
def book(book_id):
    with DB() as db:
        rows = db.query("""SELECT b.id, b.title,
            (b.cover IS NOT NULL OR b.cover_key IS NOT NULL) AS has_cover,
            s.book_id IS NOT NULL AS has_scan
            FROM books b LEFT JOIN book_scans s ON s.book_id = b.id
            WHERE b.id = %s""", (book_id,))
    if not rows:
        abort(404)
    row = rows[0]
    return jsonify(id=row["id"], title=row["title"],
                   cover=f"/api/books/{book_id}/cover" if row["has_cover"] else None,
                   scan=f"/api/books/{book_id}/scan" if row["has_scan"] else None)


@media.get("/api/books/<int:book_id>/<any(cover,scan):kind>")
def download(book_id, kind):
    query = {
        "cover": "SELECT cover AS payload, cover_key AS object_key FROM books WHERE id = %s",
        "scan": "SELECT payload, object_key FROM book_scans WHERE book_id = %s",
    }[kind]
    with DB() as db:
        rows = db.query(query, (book_id,))
    if not rows or rows[0]["payload"] is None and rows[0]["object_key"] is None:
        abort(404)
    row = rows[0]
    content = fetch_object(row["object_key"]) if row["object_key"] else row["payload"]
    return Response(content, mimetype="image/png", headers={"X-Content-Type-Options": "nosniff"})


@media.put("/api/books/<int:book_id>/<any(cover,scan):kind>")
def upload(book_id, kind):
    with DB() as db:
        if not db.query("SELECT id FROM books WHERE id = %s FOR UPDATE", (book_id,)):
            abort(404)
        if request.content_length is not None and request.content_length > LIMIT:
            abort(413)
        content = request.stream.read(LIMIT + 1)
        if len(content) > LIMIT:
            abort(413)
        if request.mimetype != "image/png" or not content.startswith(PNG):
            abort(415)
        key = store_object(kind, content)
        if kind == "cover":
            db.query("UPDATE books SET cover = NULL, cover_key = %s WHERE id = %s", (key, book_id))
        else:
            db.query("""INSERT INTO book_scans (book_id, object_key) VALUES (%s, %s)
                ON CONFLICT (book_id) DO UPDATE SET payload = NULL, object_key = EXCLUDED.object_key""",
                     (book_id, key))
    return jsonify(key=key, size=len(content), sha256=sha256(content).hexdigest())
