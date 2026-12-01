"""Shared bench helpers: run one case per subprocess (so peak RSS is that case's), time it."""
import json
import resource
import subprocess
import sys
import time


def peak_rss_mb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 2**20 if sys.platform == "darwin" else r / 2**10  # bytes on macOS, KiB on Linux


def timed(fn):
    t = time.perf_counter()
    out = fn()
    return out, time.perf_counter() - t


def emit(**row):
    print(json.dumps({**row, "peak_rss_mb": round(peak_rss_mb(), 1)}), flush=True)


def drive(script, cases, timeout=900):
    """Run `script --case <json>` for each case in its own process; collect its JSON lines."""
    rows = []
    for case in cases:
        try:
            p = subprocess.run([sys.executable, script, "--case", json.dumps(case)], capture_output=True,
                               text=True, timeout=timeout)
            out = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]
            if p.returncode != 0:
                out = [{**case, "error": (p.stderr.strip().splitlines() or ["?"])[-1][:120]}]
        except subprocess.TimeoutExpired:
            out = [{**case, "error": f"timeout after {timeout}s"}]
        for r in out:
            print(json.dumps(r), flush=True)
        rows += out
    return rows


def table(rows, cols) -> str:
    """Markdown table of `rows` (dicts) with `cols`."""
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "".join("| " + " | ".join(_fmt(r.get(c, "")) for c in cols) + " |\n" for r in rows)


def _fmt(v):
    if isinstance(v, float):
        return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.3g}"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v)
