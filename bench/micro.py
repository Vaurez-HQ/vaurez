"""Microbenchmarks of the building blocks under one trace row, unprofiled (best of 5).
Writes docs/perf/deep/micro.md. Run: uv run python bench/micro.py"""
import heapq
import io
import json
import random
import sys
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import simpy

sys.path.insert(0, str(Path(__file__).parent))
from throughput import mm1  # noqa: E402

from vz import Entity, traced  # noqa: E402
from vz.core.trace import Recorder, dumps  # noqa: E402

OUT = Path(__file__).parents[1] / "docs/perf/deep/micro.md"
N = 1_000_000
res = []


def bench(name, fn, n=N, note=""):
    best = min(_t(fn, n) for _ in range(5))
    res.append((name, best / n * 1e9, note))
    print(f"{name}: {best / n * 1e9:,.1f} ns")


def _t(fn, n):
    t = time.perf_counter()
    fn(n)
    return time.perf_counter() - t


def loop(n):
    for _ in range(n):
        pass


def call(n):
    f = lambda: None  # noqa: E731
    for _ in range(n):
        f()


def tup(n):
    out = []
    for i in range(n):
        out.append((0, i, 1.5, "enter", i, "blk", "inp", None, None, None))


def heap(n):
    h = []
    for i in range(n):
        heapq.heappush(h, (random.random(), i))
    for _ in range(n):
        heapq.heappop(h)


def simpy_timeouts(n):
    env = simpy.Environment()

    def p():
        for _ in range(n):
            yield env.timeout(1.0)
    env.process(p())
    env.run()


def simpy_events(n):
    env = simpy.Environment()

    def p():
        for _ in range(n):
            ev = env.event()
            ev.succeed()
            yield ev
    env.process(p())
    env.run()


def record_none(n):
    r = Recorder()
    for i in range(n):
        r.add(0, i, 1.5, "enter", i, "blk", "inp", None, None, None)


def record_dict(n):
    r = Recorder()
    d = {"to": "blk"}
    for i in range(n):
        r.add(0, i, 1.5, "block", i, "blk", "out", None, None, d)


def json_small(n):
    d = {"attrs": {}, "type": "Entity"}
    for _ in range(n):
        dumps(d)


def json_stdlib(n):
    d = {"attrs": {}, "type": "Entity"}
    for _ in range(n):
        json.dumps(d)


class Part(Entity):
    color = traced("red")
    size = traced(1)


def traced_vals(n):
    e = Part()
    for _ in range(n):
        e.traced_values()


def expo(n):
    rng = random.Random(1)
    for _ in range(n):
        rng.expovariate(1.0)


def to_arrow(n):
    r = Recorder()
    for i in range(n):
        r.add(0, i, 1.5, "enter", i, "blk", "inp", None, None, None)
    t = time.perf_counter()
    r.table({})
    to_arrow.only = time.perf_counter() - t


def pa_floats(n):
    xs = [float(i) for i in range(n)]
    t = time.perf_counter()
    pa.array(xs, type=pa.float64())
    pa_floats.only = time.perf_counter() - t


bench("empty Python for-loop iteration", loop)
bench("Python call of an empty lambda", call)
bench("build and append one 10-field row tuple", tup)
bench("heappush + heappop (per item)", heap, note="SimPy's scheduler core")
bench("SimPy: one yielded env.timeout", simpy_timeouts, note="schedule + pop + generator resume")
bench("SimPy: one env.event().succeed() then yield", simpy_events)
bench("Recorder.add, data None", record_none)
bench("Recorder.add, data dict (JSON-encoded)", record_dict)
bench("vz dumps of a create-row dict", json_small)
bench("stdlib json.dumps of the same dict", json_stdlib)
bench("Entity.traced_values (2 traced attrs)", traced_vals)
bench("random.expovariate", expo)
to_arrow(N)
res.append(("Recorder.table per row (10 columns, from list of tuples)", to_arrow.only / N * 1e9, "transpose + lists + Arrow"))
pa_floats(N)
res.append(("pa.array from a Python float list, per element", pa_floats.only / N * 1e9, ""))

# whole-trace I/O on a real 1M-row M/M/1 trace
r = mm1().run(until=110_000)
tbl = r.trace
rows = tbl.num_rows
buf = io.BytesIO()
t = time.perf_counter(); pq.write_table(tbl, buf); w = time.perf_counter() - t
size = buf.tell()
buf.seek(0)
t = time.perf_counter(); pq.read_table(buf); rd = time.perf_counter() - t
t = time.perf_counter(); tbl.to_pylist(); tl = time.perf_counter() - t
from vz.core.trace import rows as trows  # noqa: E402
t = time.perf_counter(); list(trows(tbl)); tr = time.perf_counter() - t
res += [("Parquet write per row (1M-row trace, in memory)", w / rows * 1e9, f"{size / rows:.1f} B/row, {size / w / 2**20:,.0f} MB/s"),
        ("Parquet read per row", rd / rows * 1e9, f"{size / rd / 2**20:,.0f} MB/s"),
        ("Arrow table.to_pylist per row (dicts)", tl / rows * 1e9, ""),
        ("vz.core.trace.rows per row (tuples; what stats iterate)", tr / rows * 1e9, "")]
sizes = [("10-field row tuple (getsizeof)", sys.getsizeof((0,) * 10)), ("float", sys.getsizeof(1.5)),
         ("small int (cached below 257)", sys.getsizeof(1)), ("int above 256", sys.getsizeof(10**6)),
         ("str 'enter' (interned literal, shared)", sys.getsizeof("enter")),
         ("JSON data str '{\"to\": \"q\"}'", sys.getsizeof('{"to": "q"}')),
         ("Entity instance (+ __dict__)", sys.getsizeof(Part()) + sys.getsizeof(Part().__dict__)),
         ("simpy Timeout event", sys.getsizeof(simpy.Environment().timeout(1)))]

lines = ["# Microbenchmarks (best of 5, unprofiled, Apple M3, Python 3.12)\n\n| operation | ns | note |\n|---|---|---|\n"]
lines += [f"| {n} | {v:,.1f} | {note} |\n" for n, v, note in res]
lines += ["\n# Object sizes (bytes, sys.getsizeof)\n\n| object | bytes |\n|---|---|\n"]
lines += [f"| {n} | {b} |\n" for n, b in sizes]
OUT.write_text("".join(lines))
print("".join(lines))
