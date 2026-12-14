import base64, json, os, time, hashlib
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

token = base64.b64encode(('librarian:'+os.environ['API_PASSWORD']).encode()).decode()
def fetch(i):
    start = time.perf_counter()
    try:
        req = Request('http://proxy:8080/api/summary', headers={'Authorization':'Basic '+token})
        with urlopen(req, timeout=20) as r:
            data = r.read()
            elapsed = time.perf_counter()-start
            obj = json.loads(data)
            assert obj['on_hands']==5000 and len(obj['top_books'])==10
            return [i,round(1000*elapsed,3),r.headers['X-Backend'],r.status,hashlib.sha256(data).hexdigest(),float(r.headers['X-DB-MS'])]
    except Exception as e:
        return [i,None,None,type(e).__name__]

with ThreadPoolExecutor(80) as pool:
    for count in (160,960):
        jobs = []
        start = time.perf_counter()
        for i in range(count):
            time.sleep(max(0,start+i/32-time.perf_counter()))
            jobs.append(pool.submit(fetch,i))
        rows = [j.result() for j in jobs]
        elapsed = time.perf_counter()-start
    print(json.dumps(dict(rate=32,seconds=elapsed,rows=rows)))
