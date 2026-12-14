import json, statistics, math
from collections import Counter
from pathlib import Path

hashes = set()
for n in (1, 2):
    run = json.loads(Path(f'evidence/scale{n}.json').read_text())
    rows = run['rows']
    assert len(rows) == 960 and all(row[3] == 200 for row in rows)
    hashes.update(row[4] for row in rows)
    times = sorted(row[1] for row in rows)
    print(n, Counter(row[2] for row in rows), 'p50', statistics.median(times),
          'p95', times[math.ceil(.95*len(times))-1], 'rps', len(rows)/run['seconds'])
assert len(hashes) == 1
