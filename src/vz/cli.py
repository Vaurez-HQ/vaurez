"""vz command line."""
import argparse
import runpy

from rich.console import Console
from rich.table import Table

from vz.core.model import Model
from vz.stats import levels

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
    args = p.parse_args(argv)
    console = Console(width=160)
    if args.cmd == "run":
        cmd_run(args, console)
