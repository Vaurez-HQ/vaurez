"""cProfile of one replication per model: top functions by own time, total calls, calls and ns
per trace row. Writes docs/perf/deep/profile_<model>.txt. Run: uv run python bench/profile_models.py"""
import cProfile
import io
import pstats
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scaling import backlog, stations  # noqa: E402
from throughput import factory, mm1, mmc_service  # noqa: E402

OUT = Path(__file__).parents[1] / "docs/perf/deep"
CASES = {"mm1": (mm1, 100_000), "mmc_service": (mmc_service, 50_000), "factory": (factory, 50_000),
         "stations100": (lambda: stations(100), 300), "backlog5000": (lambda: backlog(5000), 5001)}

for name, (make, until) in CASES.items():
    m = make()
    t = time.perf_counter()
    plain = m.run(until=until).trace.num_rows
    wall = time.perf_counter() - t
    m = make()
    pr = cProfile.Profile()
    pr.enable()
    r = m.run(until=until)
    pr.disable()
    st = pstats.Stats(pr)
    calls = sum(v[1] for v in st.stats.values())  # primitive + recursive call counts
    s = io.StringIO()
    st.stream = s
    st.sort_stats("tottime").print_stats(30)
    head = (f"model {name} until {until}: {plain:,} rows, {wall:.2f} s unprofiled, "
            f"{wall / plain * 1e9:,.0f} ns per row, {calls:,} Python calls profiled = {calls / plain:.1f} per row\n")
    (OUT / f"profile_{name}.txt").write_text(head + s.getvalue())
    print(head, end="")
