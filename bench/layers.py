"""Own time (cProfile tottime) grouped by layer, per model, as a share of the profiled run.
Writes docs/perf/deep/layers.md. Run: uv run python bench/layers.py"""
import cProfile
import pstats
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scaling import backlog, stations  # noqa: E402
from throughput import factory, mm1, mmc_service  # noqa: E402

OUT = Path(__file__).parents[1] / "docs/perf/deep/layers.md"
CASES = {"mm1": (mm1, 100_000), "mmc_service": (mmc_service, 50_000), "factory": (factory, 50_000),
         "stations100": (lambda: stations(100), 300), "backlog5000": (lambda: backlog(5000), 5001)}

LAYERS = [  # first match wins: (layer, substring of "file:function")
    ("dispatcher (resources/dispatch.py)", "resources/dispatch.py"),
    ("pools and units (resources/pool.py)", "resources/pool.py"),
    ("trace recording (model.record, Recorder.add)", "core/model.py:94(record"),
    ("trace recording (model.record, Recorder.add)", "core/trace.py:42(add"),
    ("trace to Arrow (Recorder.table)", "core/trace.py:48(table"),
    ("JSON encoding (trace data, attrs)", "json/"),
    ("JSON encoding (trace data, attrs)", "core/trace.py"),
    ("JSON encoding (trace data, attrs)", "entity.py:40(traced_values"),
    ("ports: offer, transfer, drain", "core/ports.py"),
    ("block logic (blocks/*.py, core/block.py)", "/blocks/"),
    ("block logic (blocks/*.py, core/block.py)", "core/block.py"),
    ("entities (core/entity.py, new_entity)", "core/entity.py"),
    ("entities (core/entity.py, new_entity)", "new_entity"),
    ("callables and samplers (rng)", "core/callables.py"),
    ("callables and samplers (rng)", "dist.py"),
    ("callables and samplers (rng)", "random.py"),
    ("callables and samplers (rng)", "_random"),
    ("SimPy kernel (simpy/*)", "simpy/"),
    ("SimPy kernel (simpy/*)", "heapq"),
    ("SimPy kernel (simpy/*)", "generator"),
    ("builtins (isinstance, len, append, sorted, ...)", "~:0"),
]


def layer(key):
    file, line, fn = key
    s = f"{file}:{line}({fn}"
    for name, sub in LAYERS:
        if sub in s:
            return name
    return "other"


lines = ["# Own time by layer (cProfile tottime share; profiling inflates small calls)\n"]
for name, (make, until) in CASES.items():
    pr = cProfile.Profile()
    m = make()
    pr.enable()
    r = m.run(until=until)
    pr.disable()
    st = pstats.Stats(pr).stats
    total = sum(v[2] for v in st.values())
    by = {}
    for k, v in st.items():
        by[layer(k)] = by.get(layer(k), 0.0) + v[2]
    rows = r.trace.num_rows
    lines.append(f"\n## {name} (until {until}, {rows:,} rows, profiled {total:.2f} s, "
                 f"{total / rows * 1e9:,.0f} ns/row profiled)\n\n| layer | share | ns per row (profiled) |\n|---|---|---|\n")
    for k, v in sorted(by.items(), key=lambda kv: -kv[1]):
        lines.append(f"| {k} | {v / total:.1%} | {v / rows * 1e9:,.0f} |\n")
OUT.write_text("".join(lines))
print("".join(lines))
