"""Prepare the study fixture or migrate its media. Run inside the application container."""
import argparse
import json
import random
import struct
import zlib
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from db import DB
from media import BUCKET, fetch_object, object_key, storage, store_object


def png(seed, width, height):
    randomizer = random.Random(seed)

    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))

    pixels = bytearray()
    for y in range(height):
        pixels.append(0)
        for x in range(width):
            noise = randomizer.randrange(26)
            if seed == 41:
                color = (15, 57, 78) if x < 42 or y > height * .8 else (31, 123, 123)
                if width * .18 < x < width * .82 and height * .24 < y < height * .29:
                    color = (207, 174, 100)
            else:
                line = x > 58 and x < width - 58 and 65 < y < height - 90 and y % 22 < 3
                color = (101, 105, 117) if line else (224, 222, 209)
            pixels.extend(channel + noise for channel in color)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(pixels))
            + chunk(b"IEND", b""))


def prepare_schema(db):
    db.query("ALTER TABLE books ADD COLUMN IF NOT EXISTS cover_key text")
    db.query("ALTER TABLE books ALTER COLUMN cover DROP NOT NULL")
    db.query("""CREATE TABLE IF NOT EXISTS book_scans (
        book_id int PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
        payload bytea, object_key text,
        CHECK ((payload IS NULL) <> (object_key IS NULL)))""")
    db.query("ALTER TABLE books DROP CONSTRAINT IF EXISTS books_media_location")
    db.query("""ALTER TABLE books ADD CONSTRAINT books_media_location
                CHECK ((cover IS NULL) <> (cover_key IS NULL))""")


def fixture():
    # Keep the pre-existing PNG of the remaining 9,999 books.
    cover = png(41, 360, 500)
    scan = png(52, 420, 560)
    with DB() as db:
        prepare_schema(db)
        db.query("UPDATE books SET cover = %s, cover_key = NULL WHERE id = 1", (cover,))
        db.query("""INSERT INTO book_scans (book_id, payload) VALUES (1, %s)
                    ON CONFLICT (book_id) DO UPDATE SET payload = EXCLUDED.payload, object_key = NULL""",
                 (scan,))
    Path("/app/results").mkdir(exist_ok=True)
    for name, data in {"cover": cover, "scan": scan, "new": png(63, 180, 260)}.items():
        Path(f"/app/results/{name}.png").write_bytes(data)


def migrate():
    if not storage().bucket_exists(BUCKET):
        storage().make_bucket(BUCKET)
    with DB() as db:
        prepare_schema(db)
        db.query("LOCK TABLE books, book_scans IN SHARE ROW EXCLUSIVE MODE")
        for kind, source, update in (
            ("cover", "SELECT id, cover AS payload FROM books WHERE cover IS NOT NULL",
             "UPDATE books SET cover_key = %s, cover = NULL WHERE id = ANY(%s)"),
            ("scan", "SELECT book_id AS id, payload FROM book_scans WHERE payload IS NOT NULL",
             "UPDATE book_scans SET object_key = %s, payload = NULL WHERE book_id = ANY(%s)"),
        ):
            groups = defaultdict(list)
            for row in db.query(source):
                groups[row["payload"]].append(row["id"])
            for content, book_ids in groups.items():
                key = store_object(kind, content)
                downloaded = fetch_object(key)
                if sha256(downloaded).digest() != sha256(content).digest():
                    raise RuntimeError(f"Object integrity check failed for {key}")
                db.query(update, (key, book_ids))
                print(f"{kind}: {len(book_ids)} rows, {len(content)} bytes, {key}")
        db.query("ANALYZE books")


def volume():
    with DB() as db:
        row = db.query("""SELECT count(cover) AS cover_bytes_rows, count(cover_key) AS cover_keys,
            coalesce(sum(octet_length(cover)),0) AS cover_bytes,
            (SELECT count(*) FROM book_scans) AS scans,
            (SELECT coalesce(sum(octet_length(payload)),0) FROM book_scans) AS scan_bytes
            FROM books""")[0]
    objects = list(storage().list_objects(BUCKET, recursive=True)) if storage().bucket_exists(BUCKET) else []
    print(json.dumps({"db": row, "objects": {obj.object_name: obj.size for obj in objects}}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["fixture", "migrate", "volume"])
    args = parser.parse_args()
    {"fixture": fixture, "migrate": migrate, "volume": volume}[args.action]()
