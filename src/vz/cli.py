"""vz command line."""
import argparse
import runpy

from rich.console import Console
from rich.table import Table

from vz.core.model import Model
from vz.stats import levels
from vz.validation import cases, run_case
from vz.validation.verdict import verdict

SEEDS = (11, 13, 17, 19, 23, 29, 31, 37, 41, 43)

BARS = "▁▂▃▄▅▆▇█"


def sparkline(series, until, width=40) -> str:
    """Step series [(t, level), ...] sampled at `width` evenly spaced points."""
    # ponytail: point samples, not bin averages; good enough to eyeball, report charts are exact
    samples, j, lvl = [], 0, 0
    for i in range(width):
        x = (i + 0.5) * until / width
        while j < len(series) and series[j][0] <= x:
            lvl = series[j][1]
            j += 1
        samples.append(lvl)
    hi = max(samples) or 1
    return "".join(BARS[round(v / hi * (len(BARS) - 1))] for v in samples)


def load_model(path) -> Model:
    model = runpy.run_path(str(path)).get("model")
    if not isinstance(model, Model):
        raise SystemExit(f"{path}: define a module-level `model = Model(...)`")
    return model


def cmd_run(args, console):
    model = load_model(args.model)
    if args.seed is not None:
        model.seed = args.seed
    result = model.run(until=args.until, replications=args.reps, warmup=args.warmup)
    st = result.stats
    table = Table(title=f"{args.model}  until={args.until} reps={args.reps} warmup={args.warmup} seed={model.seed}")
    gates = any(k[2] == "fraction_open" for k in st)
    for col in ("block", "entries", "exits", "drops", "mean contents", "max", "mean time",
                *(("open",) if gates else ()), "contents (rep 0)"):
        table.add_column(col)
    for b in model.blocks:
        cell = lambda m: str(st[("block", b, m)]) if ("block", b, m) in st else ""
        table.add_row(b, cell("entries"), cell("exits"), cell("drops"), cell("mean_contents"),
                      cell("max_contents"), cell("mean_time"), *((cell("fraction_open"),) if gates else ()),
                      sparkline(levels(result.trace, b), args.until))
    console.print(table)
    if model.pools:
        pools = Table(title="resource pools")
        for col in ("pool", "mean busy", "mean capacity", "utilization", "mean failed", "seizes", "failures"):
            pools.add_column(col)
        for pid in model.pools:
            cell = lambda m: str(st[("pool", pid, m)])
            pools.add_row(pid, cell("mean_busy"), cell("mean_capacity"), cell("utilization"),
                          cell("mean_failed"), cell("seizes"), cell("failures"))
        console.print(pools)
    system = Table(title="system")
    system.add_column("metric")
    system.add_column("value (mean ± 95% CI)")
    for (scope, _, metric), est in st.items():
        if scope == "system":
            system.add_row(metric, str(est))
    console.print(system)
    if args.out:
        result.write(args.out)
        console.print(f"trace written to {args.out}")


def cmd_validate(args, console):
    if args.list:
        for c in cases.CASES:
            console.print(f"{c.name:24} {c.description}")
        return
    chosen = [cases.find(n) for n in args.case] if args.case else cases.CASES
    seeds = SEEDS[:args.seeds]
    table = Table(title=f"vz validate  seeds={list(seeds)}{'  deep' if args.deep else ''}  (mean ± 99% CI)")
    for col in ("case", "check", "theory", *(f"seed {s}" for s in seeds), "bias", "verdict"):
        table.add_column(col)
    failed = False
    for case in chosen:
        per_seed = [run_case(case, s, scale=4 if args.deep else 1) for s in seeds]
        for i, check in enumerate(case.checks):
            ests = [r[i][1] for r in per_seed]
            label, bias = verdict(ests, check.theory, check.tol)
            failed |= label == "FAIL"
            color = {"PASS": "green", "NOISE": "yellow", "FAIL": "red"}[label]
            cells = [f"{e.mean:.4g} ± {check.tol * abs(check.theory) if check.tol is not None else e.half99:.2g}"
                     for e in ests]
            table.add_row(case.name, check.name, f"{check.theory:.4g}", *cells, f"{bias:+.2f}",
                          f"[{color}]{label}[/{color}]")
    console.print(table)
    if failed:
        raise SystemExit(1)


def main(argv=None):
    p = argparse.ArgumentParser(prog="vz")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a model file and print a summary")
    r.add_argument("model", help="python file defining a module-level `model`")
    r.add_argument("--until", type=float, default=1000.0)
    r.add_argument("--reps", type=int, default=1)
    r.add_argument("--warmup", type=float, default=0.0)
    r.add_argument("--seed", type=int)
    r.add_argument("--out", help="write the trace here (.parquet or .jsonl)")
    v = sub.add_parser("validate", help="run the analytical validation cases against closed-form theory")
    v.add_argument("--case", action="append", help="case name (repeatable); default: all")
    v.add_argument("--seeds", type=int, default=3, choices=range(1, len(SEEDS) + 1), metavar="N",
                   help=f"run on the first N of the fixed seeds {SEEDS}")
    v.add_argument("--deep", action="store_true", help="4x replications, 2x horizon and warmup")
    v.add_argument("--list", action="store_true", help="list the cases and exit")
    args = p.parse_args(argv)
    console = Console(width=160)
    {"run": cmd_run, "validate": cmd_validate}[args.cmd](args, console)
