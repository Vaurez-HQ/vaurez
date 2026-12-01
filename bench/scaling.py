"""Model size sweeps: N parallel stations (each its own pool), N pools behind one Service with
alternatives, and a dispatcher backlog of B requests waiting on one unit (the full scan in
Dispatcher.run). Run: uv run python bench/scaling.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import drive, emit, table, timed  # noqa: E402

from vz import Model, dist  # noqa: E402
from vz.blocks import Service, Sink, Source  # noqa: E402
from vz.resources import ResourcePool  # noqa: E402

UNTIL = 1000.0


def stations(n):
    """n independent Source -> Service(own pool of 1) -> Sink lines, load 0.8 each."""
    m = Model(seed=1)
    for i in range(n):
        p = m.add(ResourcePool(f"p{i}", 1))
        src, svc = m.add(Source(f"src{i}", dist.expo(1.25))), m.add(Service(f"svc{i}", p, dist.expo(1.0)))
        m.connect(src.out, svc.inp)
        m.connect(svc.out, m.add(Sink(f"k{i}")).inp)
    return m


def pools(n):
    """One Service whose request may use any of n single-unit pools; load 0.8 overall."""
    m = Model(seed=1)
    ps = [m.add(ResourcePool(f"p{i}", 1)) for i in range(n)]
    src = m.add(Source("src", dist.expo(1 / (0.8 * n))))
    svc = m.add(Service("svc", alternatives=ps, delay=dist.expo(1.0)))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, m.add(Sink("k")).inp)
    return m


def backlog(b):
    """b entities arrive at once and wait on one unit; each release grants the next."""
    m = Model(seed=1)
    p = m.add(ResourcePool("p", 1))
    src, svc = m.add(Source("src", 1e-9, limit=b)), m.add(Service("svc", p, 1.0))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, m.add(Sink("k")).inp)
    return m


def one(case):
    kind, n = case["sweep"], case["n"]
    model = {"stations": stations, "pools": pools, "backlog": backlog}[kind](n)
    until = n + 1.0 if kind == "backlog" else UNTIL
    r, wall = timed(lambda: model.run(until=until))
    rows = r.trace.num_rows
    emit(**case, until=until, wall_s=round(wall, 2), rows=rows, events_per_s=round(rows / wall))


CASES = ([{"sweep": "stations", "n": n} for n in (10, 100, 1000)]
         + [{"sweep": "pools", "n": n} for n in (10, 100, 1000)]
         + [{"sweep": "backlog", "n": n} for n in (100, 1000, 10000, 30000)])

if __name__ == "__main__":
    if "--case" in sys.argv:
        one(json.loads(sys.argv[sys.argv.index("--case") + 1]))
    else:
        rows = drive(__file__, CASES)
        print(table(rows, ("sweep", "n", "until", "rows", "wall_s", "events_per_s", "peak_rss_mb", "error")))
