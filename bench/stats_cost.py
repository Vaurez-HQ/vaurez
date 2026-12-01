"""Cost of summarize, vz report, and vz trace on traces of about 1M and 10M rows (an M/M/1 run
long enough to produce them). Run: uv run python bench/stats_cost.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import drive, emit, table, timed  # noqa: E402
from throughput import mm1  # noqa: E402

from vz.core import trace  # noqa: E402

ROWS_PER_T = 9.06  # M/M/1 rows per time unit (measured)


def one(case):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "t.parquet"
        until = case["rows"] / ROWS_PER_T
        r, run_s = timed(lambda: mm1().run(until=until))
        r.write(path)
        del r
        rows = trace.read(path).num_rows
        tool = case["tool"]
        if tool == "summarize":
            from vz.stats import summarize
            _, wall = timed(lambda: summarize(trace.read(path)))
        elif tool == "report":
            from vz.report import build_report
            html, wall = timed(lambda: build_report(trace.read(path)))
            emit(**case, actual_rows=rows, run_s=round(run_s, 1), wall_s=round(wall, 1), html_mb=round(len(html) / 2**20, 1))
            return
        else:  # trace: follow one entity, then counts per kind
            from vz.cli import main
            devnull = open(os.devnull, "w")
            stdout, sys.stdout = sys.stdout, devnull
            try:
                _, wall = timed(lambda: (main(["trace", str(path), "--entity", "1000", "--format", "jsonl"]),
                                         main(["trace", str(path), "--summary"])))
            finally:
                sys.stdout = stdout
        emit(**case, actual_rows=rows, run_s=round(run_s, 1), wall_s=round(wall, 1))


CASES = [{"tool": t, "rows": n} for n in (1_000_000, 10_000_000) for t in ("summarize", "report", "trace")]

if __name__ == "__main__":
    if "--case" in sys.argv:
        one(json.loads(sys.argv[sys.argv.index("--case") + 1]))
    else:
        rows = drive(__file__, CASES, timeout=1800)
        print(table(rows, ("tool", "rows", "actual_rows", "run_s", "wall_s", "peak_rss_mb", "html_mb", "error")))
