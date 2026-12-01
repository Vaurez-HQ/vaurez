"""Hand-written M/M/1 (lambda 0.9, mu 1) in plain Python with heapq: the pure-Python floor.
Records 9 rows per customer into preallocated typed arrays, like a columnar trace would."""
import heapq
import random
import sys
import time
from array import array

until = float(sys.argv[1]) if len(sys.argv) > 1 else 1e6
rng = random.Random(1)
ts, kinds, ents = array("d"), array("b"), array("q")
heap = [(rng.expovariate(0.9), 0, 0)]  # (t, kind 0 arrival / 1 departure, entity)
queue, busy, nid, n = [], False, 1, 0
t0 = time.perf_counter()
while heap:
    t, k, e = heapq.heappop(heap)
    if t > until:
        break
    if k == 0:
        for kk in (0, 1, 2):  # create, exit src, enter q
            ts.append(t); kinds.append(kk); ents.append(e)
        heapq.heappush(heap, (t + rng.expovariate(0.9), 0, nid))
        nid += 1
        queue.append(e)
    else:
        for kk in (5, 6, 7):  # exit s, enter sink, destroy
            ts.append(t); kinds.append(kk); ents.append(e)
        busy = False
    if not busy and queue:
        e2 = queue.pop(0)
        for kk in (3, 4, 4):  # exit q, enter s (padding to 9 rows per customer)
            ts.append(t); kinds.append(kk); ents.append(e2)
        heapq.heappush(heap, (t + rng.expovariate(1.0), 1, e2))
        busy = True
wall = time.perf_counter() - t0
rows = len(ts)
print(f"pure Python M/M/1 until {until:g}: {rows:,} rows, {wall:.2f} s, {rows / wall:,.0f} rows/s, "
      f"{wall / rows * 1e9:.0f} ns/row, {rows * (8 + 1 + 8) / 2**20:.0f} MB of columns")
