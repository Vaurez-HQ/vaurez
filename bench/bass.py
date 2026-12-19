"""Bass acceptance 3 and 6 (docs/dogfood/bass.md): the mean adopter curve of 30 replications
against the Bass closed form at ten times, within 2% of N, and the wall time. Then the Output
half_adoption (charts and data stage 1): its 99% interval, widened by 2% of N in days, against
the closed form's half adoption time ln(2 + q/p) / (p + q).

    uv run python bench/bass.py [--seed 1]
"""
import argparse
import importlib.util
import json
import math
import time
from pathlib import Path

import statistics

import pyarrow.compute as pc

from vz.stats import t_quantile

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("bass", ROOT / "examples/dogfood/bass.py")
bass = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bass)

CASES = {"A (lab model)": dict(n=5000, p=0.1, c=1.0, f=0.1), "B (spec)": dict(n=10000, p=0.01, c=1.0, f=0.4)}
HORIZON, REPS, TIMES = 40.0, 30, [4.0 * k for k in range(1, 11)]


def closed(t, p, q):
    e = math.exp(-(p + q) * t)
    return (1 - e) / (1 + q / p * e)


def run(case, seed):
    m = bass.make(seed=seed, **case)
    t0 = time.perf_counter()
    table = m.run(until=HORIZON, replications=REPS).trace
    wall = time.perf_counter() - t0
    attr = table.filter(pc.equal(table["kind"], "attr")).select(["t", "data"]).to_pylist()
    times = sorted(r["t"] for r in attr if json.loads(r["data"]).get("adoption") == "Adopter")
    counts, i = [], 0
    for t in TIMES:  # adopters at t over all replications, then the mean
        while i < len(times) and times[i] <= t:
            i += 1
        counts.append(i / REPS)
    custom = table.filter(pc.equal(table["kind"], "custom")).select(["data"]).to_pylist()
    half = [d["v"] for r in custom if (d := json.loads(r["data"])).get("data") == "half_adoption"]
    return counts, wall, table.num_rows, half


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    seed = ap.parse_args().seed
    ok_all = True
    for name, case in CASES.items():
        n, p, q = case["n"], case["p"], case["c"] * case["f"]
        counts, wall, rows, half = run(case, seed)
        tol = 0.02 * n
        print(f"\nCase {name}: N {n}, p {p}, q {q:g}, {REPS} replications of {HORIZON:g} days, seed {seed}")
        print("| t | N F(t) | Vaurez mean | gap | within 2% of N |")
        print("|---|---|---|---|---|")
        worst = 0.0
        for t, got in zip(TIMES, counts):
            want = n * closed(t, p, q)
            gap = got - want
            worst = max(worst, abs(gap))
            ok_all &= abs(gap) <= tol
            print(f"| {t:g} | {want:.1f} | {got:.1f} | {gap:+.1f} | {'yes' if abs(gap) <= tol else 'NO'} |")
        print(f"largest gap {worst:.1f} of {tol:g} allowed; wall time {wall:.1f} s for the run ({rows:,} trace rows)")
        want = math.log(2 + q / p) / (p + q)
        gap = 0.02 / ((p + q / 2) / 2)  # 2% of N in days, at the curve's slope at the half
        mean = statistics.fmean(half)
        h99 = t_quantile(0.995, len(half) - 1) * statistics.stdev(half) / math.sqrt(len(half))
        ok = abs(mean - want) <= h99 + gap
        ok_all &= ok and len(half) == REPS
        print(f"half adoption: {len(half)} replications, mean {mean:.4f} days, 99% interval [{mean - h99:.4f}, "
              f"{mean + h99:.4f}], closed form {want:.4f}, gap allowed {gap:.4f}: {'contains' if ok else 'DOES NOT contain'}")
    print("\nverdict:", "all within tolerance" if ok_all else "OUTSIDE tolerance")


if __name__ == "__main__":
    main()
