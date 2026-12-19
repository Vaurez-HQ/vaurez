"""Kanjurmarg acceptance (agent layer, stage 1): run the three scenarios, 30 replications each, and
compare every number with the AnyLogic reference by Welch's two-sample t test at 99%.

    uv run python bench/kanjurmarg.py [seed]

Reference: mean, sample sd, and n of its 30 replications per scenario (credit:
github.com/biprabhanu/Kanjurmarg-simulation). See docs/dogfood/kanjurmarg.md.
"""
import json
import math
import statistics
import sys
import time
from pathlib import Path

from vz.experiments import load_recipe, run_experiment
from vz.stats import t_quantile

ROOT = Path(__file__).parents[1]
REFERENCE = {  # scenario multiplier -> metric -> (mean, sd), n = 30
    1.0: {"fob2_crossings": (4184.3, 78.7235), "fob3_crossings": (1993.8, 46.1664), "direct_pf1": (3957.7667, 61.9737),
          "fob2_mean_util": (21.6848, 0.4080), "fob3_mean_util": (9.2306, 0.2137)},
    1.1: {"fob2_crossings": (4598.9333, 82.0622), "fob3_crossings": (2191.1667, 52.4096), "direct_pf1": (4355.4333, 65.9209),
          "fob2_mean_util": (23.8336, 0.4253), "fob3_mean_util": (10.1443, 0.2426)},
    1.2: {"fob2_crossings": (5022.6333, 87.6924), "fob3_crossings": (2387.8, 55.3736), "direct_pf1": (4750.5667, 68.4834),
          "fob2_mean_util": (26.0294, 0.4545), "fob3_mean_util": (11.0546, 0.2564)},
}
N_REF = 30


def welch(xs, mean, sd, n):
    """(t, df, critical value at 99%) of the sample `xs` against a sample of n with that mean and sd."""
    a, b = statistics.variance(xs) / len(xs), sd ** 2 / n
    t = (statistics.fmean(xs) - mean) / math.sqrt(a + b)
    df = (a + b) ** 2 / (a ** 2 / (len(xs) - 1) + b ** 2 / (n - 1))
    return t, df, t_quantile(0.995, df)


def main(seed=None):
    model, spec = load_recipe(ROOT / "examples/dogfood/kanjurmarg_scenarios.vzexp.json")
    if seed is not None:
        spec["seed"] = seed
    t0 = time.perf_counter()
    res = run_experiment(model, spec)
    wall = time.perf_counter() - t0
    rejected = 0
    print(f"seed {spec['seed']}: {len(res.cases)} cases x {spec['replications']} replications in {wall:.1f} s")
    print("| Scenario | Number | Reference mean (sd) | Vaurez mean (sd) | Welch t | 99% bound | Verdict |")
    print("|---|---|---|---|---|---|---|")
    for case in res.cases:
        k = case["inputs"]["multiplier"]
        for name, (mean, sd) in REFERENCE[k].items():
            xs = [r["metrics"][name] for r in case["replications"]]
            t, df, crit = welch(xs, mean, sd, N_REF)
            ok = abs(t) <= crit
            rejected += not ok
            print(f"| x{k} | {name} | {mean:.4g} ({sd:.4g}) | {statistics.fmean(xs):.4g} ({statistics.stdev(xs):.4g}) "
                  f"| {t:+.2f} | {crit:.2f} | {'agrees' if ok else '**rejects**'} |")
    print(f"{rejected} of 15 reject at 99%")
    return rejected


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else None) and 1)
