"""Events per second, wall time, peak RSS, trace rows, and Parquet size for three models over
horizons 1e3 to 1e6. One replication each. Run: uv run python bench/throughput.py"""
import json
import os
import runpy
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import drive, emit, table, timed  # noqa: E402

from vz import Model, dist  # noqa: E402
from vz.blocks import Delay, Queue, Service, Sink, Source  # noqa: E402
from vz.resources import ResourcePool  # noqa: E402

ROOT = Path(__file__).parents[1]


def mm1():
    m = Model(seed=1)
    src, q, s = m.add(Source("src", dist.expo(1 / 0.9))), m.add(Queue("q")), m.add(Delay("s", dist.expo(1.0), capacity=1))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, m.add(Sink("k")).inp)
    return m


def mmc_service():
    m = Model(seed=1)
    p = m.add(ResourcePool("servers", 3))
    src, svc = m.add(Source("src", dist.expo(1 / 2.7))), m.add(Service("svc", p, dist.expo(1.0)))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, m.add(Sink("k")).inp)
    return m


def factory():
    return runpy.run_path(str(ROOT / "examples/dogfood/factory_line.py"))["model"]


MODELS = {"mm1": mm1, "mmc_service": mmc_service, "factory": factory}


def one(case):
    model = MODELS[case["model"]]()
    r, wall = timed(lambda: model.run(until=case["until"]))
    rows = r.trace.num_rows
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "t.parquet"
        _, wwall = timed(lambda: r.write(path))
        size = os.path.getsize(path) / 2**20
    emit(**case, wall_s=round(wall, 2), rows=rows, events_per_s=round(rows / wall), write_s=round(wwall, 2),
         parquet_mb=round(size, 1), bytes_per_row=round(size * 2**20 / rows, 1))


CASES = [{"model": m, "until": u} for m in MODELS for u in (1e3, 1e4, 1e5, 1e6)]

if __name__ == "__main__":
    if "--case" in sys.argv:
        one(json.loads(sys.argv[sys.argv.index("--case") + 1]))
    else:
        rows = drive(__file__, CASES)
        print(table(rows, ("model", "until", "rows", "wall_s", "events_per_s", "peak_rss_mb", "parquet_mb",
                           "bytes_per_row", "write_s", "error")))
