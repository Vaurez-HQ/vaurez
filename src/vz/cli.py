"""vz command line."""
import argparse
import json
import runpy
import webbrowser
from collections import Counter

import pyarrow as pa
import pyarrow.compute as pc

from rich.console import Console
from rich.table import Table

from pathlib import Path

from vz.core import trace
from vz.core.model import Model
from vz.stats import STATES, levels, summarize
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


def scoped_table(st, scope, title=None, label=None) -> Table | None:
    """One row per id of `scope`, one column per metric; None if the scope has no metrics."""
    ids = list(dict.fromkeys(k[1] for k in st if k[0] == scope))
    if not ids:
        return None
    if "by " in scope:
        ids.sort()
    metrics = list(dict.fromkeys(k[2] for k in st if k[0] == scope))
    table = Table(title=title or scope)
    for col in (label or (scope.split(" ")[-1] if scope.startswith("by ") else "pool"), *metrics):
        table.add_column(col)
    for i in ids:
        table.add_row(i, *(str(st[(scope, i, m)]) if (scope, i, m) in st else "" for m in metrics))
    return table


def cmd_run(args, console):
    model = load_model(args.model)
    if args.seed is not None:
        model.seed = args.seed
    result = model.run(until=args.until, replications=args.reps, warmup=args.warmup)
    if (args.period is None) != (args.bin is None):
        raise SystemExit("--period and --bin go together")
    st = summarize(result.trace, by=args.by or (), period=args.period, bin=args.bin, sl=args.sl)
    table = Table(title=f"{args.model}  until={args.until} reps={args.reps} warmup={args.warmup} seed={model.seed}")
    gates = any(k[2] == "fraction_open" for k in st)
    blocking = any(k[2] == "mean_blocked" and st[k].mean > 0 for k in st)
    for col in ("block", "entries", "exits", "drops", "mean contents", "max", "mean time",
                *(("mean blocked",) if blocking else ()), *(("open",) if gates else ()), "contents (rep 0)"):
        table.add_column(col)
    for b in model.blocks:
        cell = lambda m: str(st[("block", b, m)]) if ("block", b, m) in st else ""
        table.add_row(b, cell("entries"), cell("exits"), cell("drops"), cell("mean_contents"),
                      cell("max_contents"), cell("mean_time"), *((cell("mean_blocked"),) if blocking else ()),
                      *((cell("fraction_open"),) if gates else ()),
                      sparkline(levels(result.trace, b), args.until))
    console.print(table)
    station_cols = ("mean_wait", "preemptions", *(f"share_{x}" for x in STATES))
    stations = [b for b in model.blocks if ("block", b, "mean_wait") in st]
    if stations:
        t = Table(title="stations (Service and Seize): wait for units, preemptions, time shares by state")
        for col in ("block", *(c.removeprefix("share_") for c in station_cols)):
            t.add_column(col)
        for b in stations:
            t.add_row(b, *(str(st[("block", b, c)]) if ("block", b, c) in st else "" for c in station_cols))
        console.print(t)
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
    for scope, title, label in (("var", "vars (mean, min, max over the window; final at the end)", "var"),
                                ("custom", "custom row fields (emit)", "block field")):
        t = scoped_table(st, scope, title, label)
        if t is not None:
            console.print(t)
    for attr in args.by or ():
        for scope in (f"by {attr}", f"pool by {attr}"):
            t = scoped_table(st, scope)
            if t is not None:
                console.print(t)
    if args.period is not None:
        console.print(scoped_table(st, "bin", f"by time of day (period {args.period:g}, bin {args.bin:g}, by creation time)",
                                   label="bin start"))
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


LINK_KEYS = ("into", "from", "clone_of", "combined_into", "by", "members")


def names(data, eid) -> bool:
    """True if a row's data JSON links it to entity `eid` (batch, unbatch, clone, combine, preempt)."""
    d = json.loads(data)
    return isinstance(d, dict) and any(d.get(k) == eid or (isinstance(d.get(k), list) and eid in d[k])
                                       for k in LINK_KEYS)


def filter_trace(tbl, args):
    mask = pa.array([True] * len(tbl))
    if args.rep is not None:
        mask = pc.and_(mask, pc.equal(tbl["rep"], args.rep))
    if args.block:
        mask = pc.and_(mask, pc.equal(tbl["block"], args.block))
    if args.kind:
        mask = pc.and_(mask, pc.is_in(tbl["kind"], pa.array(args.kind)))
    if args.t_from is not None:
        mask = pc.and_(mask, pc.greater_equal(tbl["t"], args.t_from))
    if args.t_to is not None:
        mask = pc.and_(mask, pc.less_equal(tbl["t"], args.t_to))
    if args.entity is not None:
        own = pc.fill_null(pc.equal(tbl["entity"], args.entity), False)
        hint = pc.fill_null(pc.match_substring(tbl["data"], str(args.entity)), False)  # cheap prefilter
        data = tbl["data"].to_pylist()
        linked = [bool(h) and names(data[i], args.entity) for i, h in enumerate(hint.to_pylist())]
        mask = pc.and_(mask, pc.or_(own, pa.array(linked)))
    return tbl.filter(mask)


def cmd_trace(args, console):
    tbl = filter_trace(trace.read(args.trace), args)
    if args.summary:
        for title, col in (("per kind", "kind"), ("per block", "block")):
            t = Table(title=title)
            t.add_column(col)
            t.add_column("rows")
            for k, n in sorted(Counter(tbl[col].to_pylist()).items(), key=lambda kv: (-kv[1], str(kv[0]))):
                t.add_row(str(k), str(n))
            console.print(t)
        return
    shown = tbl.slice(0, args.limit) if args.limit is not None else tbl
    if args.format == "jsonl":
        for r in trace.rows(shown):
            print(trace.dumps(dict(zip(trace.SCHEMA.names, r))))
        return
    t = Table(title=f"{args.trace}  rows {len(shown)} of {len(tbl)}")
    for name in trace.SCHEMA.names:
        t.add_column(name)
    for r in trace.rows(shown):
        t.add_row(*("" if v is None else str(v) for v in r))
    console.print(t)


def cmd_report(args, console):
    from vz.report import build_report
    out = Path(args.output or Path(args.trace).with_suffix(".html"))
    out.write_text(build_report(trace.read(args.trace), by=args.by or ()), encoding="utf-8")
    console.print(f"report written to {out}")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())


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
    r.add_argument("--by", action="append", metavar="ATTR",
                   help="also group by this entity attribute (from create rows) or unit attribute (repeatable)")
    r.add_argument("--period", type=float, help="time-of-day period for --bin tables, e.g. 1440")
    r.add_argument("--bin", type=float, help="bin width within --period, e.g. 60")
    r.add_argument("--sl", type=float, help="service level threshold: share first granted within this wait")
    v = sub.add_parser("validate", help="run the analytical validation cases against closed-form theory")
    v.add_argument("--case", action="append", help="case name (repeatable); default: all")
    v.add_argument("--seeds", type=int, default=3, choices=range(1, len(SEEDS) + 1), metavar="N",
                   help=f"run on the first N of the fixed seeds {SEEDS}")
    v.add_argument("--deep", action="store_true", help="4x replications, 2x horizon and warmup")
    v.add_argument("--list", action="store_true", help="list the cases and exit")
    t = sub.add_parser("trace", help="filter and inspect a trace file")
    t.add_argument("trace", help=".parquet or .jsonl trace")
    t.add_argument("--rep", type=int)
    t.add_argument("--entity", type=int, help="follow one entity, including batch, unbatch, and clone rows naming it")
    t.add_argument("--block")
    t.add_argument("--kind", action="append", choices=sorted(trace.KINDS))
    t.add_argument("--from", dest="t_from", type=float)
    t.add_argument("--to", dest="t_to", type=float)
    t.add_argument("--limit", type=int)
    t.add_argument("--format", choices=("table", "jsonl"), default="table")
    t.add_argument("--summary", action="store_true", help="counts per kind and per block instead of rows")
    rp = sub.add_parser("report", help="write a self-contained HTML report from a trace")
    rp.add_argument("trace", help=".parquet or .jsonl trace")
    rp.add_argument("-o", "--output", help="HTML file (default: the trace path with .html)")
    rp.add_argument("--no-open", action="store_true", help="do not open the report in a browser")
    rp.add_argument("--by", action="append", metavar="ATTR", help="add grouped tables, as in `vz run --by`")
    args = p.parse_args(argv)
    console = Console(width=160)
    {"run": cmd_run, "validate": cmd_validate, "trace": cmd_trace, "report": cmd_report}[args.cmd](args, console)
