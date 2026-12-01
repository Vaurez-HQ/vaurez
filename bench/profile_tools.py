"""cProfile of summarize and build_report on a ~1M-row M/M/1 trace, plus a timing split of the
report into data work vs plotly HTML. Writes docs/perf/deep/profile_tools.txt.
Run: uv run python bench/profile_tools.py"""
import cProfile
import io
import pstats
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from throughput import mm1  # noqa: E402

from vz import report  # noqa: E402
from vz.core.trace import meta, rows  # noqa: E402
from vz.stats import per_rep, summarize  # noqa: E402

OUT = Path(__file__).parents[1] / "docs/perf/deep/profile_tools.txt"
tbl = mm1().run(until=110_000, replications=1).trace
n = tbl.num_rows
out = [f"trace rows {n:,}\n"]


def prof(label, fn):
    pr = cProfile.Profile()
    t = time.perf_counter()
    pr.enable()
    fn()
    pr.disable()
    s = io.StringIO()
    pstats.Stats(pr, stream=s).sort_stats("tottime").print_stats(18)
    out.append(f"\n==== {label}\n{s.getvalue()}")


def clock(label, fn):
    t = time.perf_counter()
    fn()
    dt = time.perf_counter() - t
    out.append(f"{label}: {dt:.2f} s = {dt / n * 1e9:,.0f} ns per row\n")
    return dt


clock("rows() over the whole trace (one Python tuple per row)", lambda: sum(1 for _ in rows(tbl)))
clock("per_rep (all per-replication metric families)", lambda: per_rep(tbl))
clock("summarize", lambda: summarize(tbl))
clock("summarize by=['kind'] plus period bins", lambda: summarize(tbl, by=["x"], period=1000, bin=100))
m = meta(tbl)
clock("report: contents (all block step series + plotly)", lambda: report.contents(tbl, m))
clock("report: output_rate", lambda: report.output_rate(tbl, m))
clock("report: time_in_system histogram", lambda: report.time_in_system(tbl, m))
clock("report: replications", lambda: report.replications(tbl))
clock("report: whole build_report", lambda: report.build_report(tbl))
html = report.build_report(tbl)
out.append(f"report HTML {len(html) / 2**20:.1f} MB, of which plotly.js about {len(report._plotly()[2].get_plotlyjs()) / 2**20:.1f} MB\n")
prof("summarize", lambda: summarize(tbl))
prof("build_report", lambda: report.build_report(tbl))
OUT.write_text("".join(out))
print("".join(out[:12]))
