"""vz command line."""
import argparse
import json
import math
import runpy
import threading
import webbrowser
from collections import Counter
from urllib.parse import quote

import pyarrow as pa
import pyarrow.compute as pc

from rich.console import Console
from rich.table import Table

from pathlib import Path

from vz.core import trace
from vz.core.errors import SimError
from vz.core.model import Model
from vz.stats import INTEGER, STATES, Estimate, levels, summarize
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
    if str(path).endswith(".json"):
        from vz import modelfile
        try:
            return modelfile.load(path)
        except modelfile.ModelFileError as e:
            raise SystemExit("\n".join([f"{path}:", *(f"  {q['where']}: {q['message']}" for q in e.problems)])) from None
    model = runpy.run_path(str(path)).get("model")
    if not isinstance(model, Model):
        raise SystemExit(f"{path}: define a module-level `model = Model(...)`")
    return model


def fmt(st, key, reps) -> str:
    """A cell: counts as integers with separators, and `(n/N)` when only n of N replications
    had data for this metric."""
    if key not in st:
        return ""
    e = st[key]
    if key[2] in INTEGER and not math.isnan(e.mean):
        text = f"{e.mean:,.0f}" + ("" if math.isnan(e.half) else f" ± {e.half:,.2g}" if e.half < 100 else f" ± {e.half:,.0f}")
    else:
        text = str(e)
    return text + (f" ({e.n}/{reps})" if 0 < e.n < reps else "")


def scoped_table(st, scope, title=None, label=None, reps=1) -> Table | None:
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
        table.add_row(i, *(fmt(st, (scope, i, m), reps) for m in metrics))
    return table


def cmd_run(args, console):
    model = load_model(args.model)
    if args.seed is not None:
        model.seed = args.seed
    # flag, else the model file's "run", else the old default
    for name, key, default in (("until", "until", 1000.0), ("reps", "replications", 1), ("warmup", "warmup", 0.0)):
        if getattr(args, name) is None:
            setattr(args, name, type(default)(model.run_defaults.get(key, default)))
    result = model.run(until=args.until, replications=args.reps, warmup=args.warmup)
    if (args.period is None) != (args.bin is None):
        raise SystemExit("--period and --bin go together")
    st = summarize(result.trace, by=args.by or (), period=args.period, bin=args.bin, sl=args.sl)
    table = Table(title=f"{args.model}  until={args.until} reps={args.reps} warmup={args.warmup} seed={model.seed}")
    gates = any(k[2] == "fraction_open" for k in st)
    blocking = any(k[2] == "mean_blocked" and st[k].mean > 0 for k in st)
    walking = any(k[2] == "mean_distance" and k[0] == "block" for k in st)
    for col in ("block", "entries", "exits", "drops", "mean contents", "max", "mean time",
                *(("mean blocked",) if blocking else ()), *(("open",) if gates else ()),
                *(("distance",) if walking else ()), "contents (rep 0)"):
        table.add_column(col)
    n = args.reps
    for b, blk in model.blocks.items():
        if not blk.inputs and not blk.outputs:
            continue  # clocks and other port-less Customs: nothing flows through them
        cell = lambda m: fmt(st, ("block", b, m), n)
        table.add_row(b, cell("entries"), cell("exits"), cell("drops"), cell("mean_contents"),
                      cell("max_contents"), cell("mean_time"), *((cell("mean_blocked"),) if blocking else ()),
                      *((cell("fraction_open"),) if gates else ()),
                      *((cell("mean_distance") if ("block", b, "mean_distance") in st else "",) if walking else ()),
                      sparkline(levels(result.trace, b), args.until))
    console.print(table)
    station_cols = ("mean_wait", "preemptions", *(f"share_{x}" for x in STATES))
    stations = [b for b in model.blocks if ("block", b, "mean_wait") in st]
    if stations:
        t = Table(title="stations (Service and Seize): wait for units, preemptions, time shares by state")
        for col in ("block", *(c.removeprefix("share_") for c in station_cols)):
            t.add_column(col)
        for b in stations:
            t.add_row(b, *(fmt(st, ("block", b, c), n) for c in station_cols))
        console.print(t)
    if model.pools:
        pools = Table(title="resource pools")
        for col in ("pool", "mean busy", "mean capacity", "utilization", "mean failed", "seizes", "failures"):
            pools.add_column(col)
        for pid in model.pools:
            cell = lambda m: fmt(st, ("pool", pid, m), n)
            pools.add_row(pid, cell("mean_busy"), cell("mean_capacity"), cell("utilization"),
                          cell("mean_failed"), cell("seizes"), cell("failures"))
        console.print(pools)
    system = Table(title="system")
    system.add_column("metric")
    system.add_column("value (mean ± 95% CI)")
    for (scope, _, metric), est in st.items():
        if scope == "system":
            system.add_row(metric, fmt(st, (scope, "", metric), n))
    console.print(system)
    for scope, title, label in (("population", "populations (created and removed after warmup; size over the window)",
                                 "population"),
                                ("var", "vars (mean, min, max over the window; final at the end)", "var"),
                                ("custom", "custom row fields (emit)", "block field")):
        t = scoped_table(st, scope, title, label, n)
        if t is not None:
            console.print(t)
    for attr in args.by or ():
        for scope in (f"by {attr}", f"pool by {attr}"):
            t = scoped_table(st, scope, reps=n)
            if t is not None:
                console.print(t)
    if args.period is not None:
        console.print(scoped_table(st, "bin", f"by time of day (period {args.period:g}, bin {args.bin:g}, by creation time)",
                                   label="bin start", reps=n))
    if args.out:
        result.write(args.out)
        console.print(f"trace written to {args.out}")


def _est(row) -> str:
    """A summary row's mean ± 95% half-width; empty when no replication had a value."""
    if row["mean"] is None:
        return ""
    return str(Estimate(row["mean"], math.nan if row["half"] is None else row["half"], row["n"]))


def cmd_experiment(args, console):
    from vz import experiments
    total = []
    try:
        model, spec = experiments.load_recipe(args.recipe)
        result = experiments.run_experiment(
            model, spec, out=args.out, keep_traces=args.keep_traces,
            start=lambda cases, reps: (total.append(cases), console.print(
                f"{spec.get('mode')}: {cases} case{'s' * (cases != 1)} x {reps} replication{'s' * (reps != 1)}"
                f" = {cases * reps} runs")),
            progress=lambda case: console.print(
                f"[{case['case'] + 1}/{total[0]}] case {case['case']}  {experiments.canon(case['inputs'])}  "
                + "  ".join(f"{name} {_est(s)}" for name, s in case["summary"].items())))
    except experiments.ExperimentError as e:
        # the model's own error, with where the engine says it was raised, under the case that met it
        raise SystemExit("\n".join([f"vz experiment: {e}", *getattr(e.__cause__, "__notes__", ())])) from None
    data, metrics = result.data, list(result.data["metrics"])
    varied = [k for k in data["baseline"] if len({experiments.canon(c["inputs"][k]) for c in data["cases"]}) > 1]
    by_case = {}
    for row in result.summary:
        by_case.setdefault((row.get("axis"), row["case"]), {})[row["metric"]] = row
    # a plain line, not a table title: a title wraps to its table's width
    console.print(f"{args.recipe}  {data['mode']}  until={data['until']} reps={data['replications']} "
                  f"warmup={data['warmup']} seed={data['seed']}  (mean ± 95% CI)")
    if data["mode"] == "sensitivity":
        console.print(f"baseline {experiments.canon(data['baseline'])}; in brackets, the mean less the baseline's")
        for axis in dict.fromkeys(a for a, _ in by_case):
            t = Table(title=f"axis {axis}")
            for col in (axis, "case", *metrics):
                t.add_column(col)
            for (a, _), rows in by_case.items():
                if a == axis:
                    first = next(iter(rows.values()))
                    t.add_row(experiments.canon(first["value"]), str(first["case"]), *(
                        _est(rows[m]) + ("" if rows[m]["delta"] is None else f"  ({rows[m]['delta']:+.4g})") for m in metrics))
            console.print(t)
    else:
        t = Table()
        for col in ("case", *varied, *metrics):
            t.add_column(col)
        for (_, i), rows in by_case.items():
            inputs = data["cases"][i]["inputs"]
            t.add_row(str(i), *(experiments.canon(inputs[k]) for k in varied), *(_est(rows[m]) for m in metrics))
        console.print(t)
    if result.distributions:
        of = next(iter(result.distributions.values()))["of"].replace("_", " ")
        console.print(f"distribution of {of}: 5th percentile, median, 95th, and a histogram from the least to the greatest")
        t = Table()
        for col in ("metric", "n", "p05", "median", "p95", "least", "histogram", "greatest"):
            t.add_column(col)
        for name, d in result.distributions.items():
            h = d["histogram"]
            top = max(h["counts"]) if h else 1
            t.add_row(name, str(d["n"]), *("" if d[k] is None else f"{d[k]:.5g}" for k in ("p05", "median", "p95")),
                      *((f"{h['lo']:.5g}", "".join(BARS[round(c / top * (len(BARS) - 1))] for c in h["counts"]),
                         f"{h['hi']:.5g}") if h else ("", "", "")))
        console.print(t)
    console.print(f"results written to {args.out}")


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


def journey(tbl, eid) -> list:
    """One row per block visit of entity `eid`: rep, block, in, out, duration, waited (enter to
    first grant there), outcome (exit port, or what ended or absorbed it there)."""
    visits = []
    for rep, _, t, kind, e, b, port, _, _, data in trace.rows(tbl):
        if e != eid:
            continue
        if kind in ("create", "enter", "unbatch"):
            visits.append({"rep": rep, "block": b, "in": t, "out": None, "waited": None, "outcome": ""})
            continue
        v = visits[-1] if visits else None
        if v is None:
            continue
        if kind == "seize" and v["waited"] is None and b == v["block"]:
            v["waited"] = t - v["in"]
        elif kind == "exit":
            v["out"], v["outcome"] = t, port
        elif kind in ("destroy", "batch", "drop"):
            if kind != "drop":
                v["out"] = t
            v["outcome"] = {"destroy": "destroyed", "batch": "batched", "drop": "dropped"}[kind] + (f" {data}" if data else "")
    return visits


def cmd_trace(args, console):
    tbl = filter_trace(trace.read(args.trace), args)
    if args.journey:
        if args.entity is None:
            raise SystemExit("--journey needs --entity")
        t = Table(title=f"{args.trace}  journey of entity {args.entity}")
        for col in ("rep", "block", "in", "out", "duration", "waited", "outcome"):
            t.add_column(col)
        f4 = lambda x: "" if x is None else f"{x:.4f}"
        for v in journey(tbl, args.entity):
            t.add_row(str(v["rep"]), v["block"], f4(v["in"]), f4(v["out"]),
                      f4(None if v["out"] is None else v["out"] - v["in"]), f4(v["waited"]), v["outcome"])
        console.print(t)
        return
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
        t.add_row(*("" if v is None else f"{v:.4f}" if isinstance(v, float) else str(v) for v in r))
    console.print(t)


def cmd_report(args, console):
    from vz.report import build_report
    out = Path(args.output or Path(args.trace).with_suffix(".html"))
    if (args.period is None) != (args.bin is None):
        raise SystemExit("--period and --bin go together")
    out.write_text(build_report(trace.read(args.trace), by=args.by or (), period=args.period, bin=args.bin),
                   encoding="utf-8")
    console.print(f"report written to {out}")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())


def cmd_serve(args, console):
    tbl = trace.read(args.trace)
    until = trace.meta(tbl)["until"]
    if not math.isfinite(until):
        raise SystemExit(f"vz: the trace has until={until}; a replay needs a finite end time, so rerun with a finite --until")
    try:
        import uvicorn
        from vz.serve import app as serve_app
    except ImportError:
        raise SystemExit('vz serve needs the serve extra: pip install "vz[serve]"') from None
    if not (serve_app.STATIC / "index.html").exists():
        raise SystemExit("vz serve: the UI is not built; run: npm --prefix ui ci && npm --prefix ui run build")
    if args.open:
        threading.Timer(1.0, webbrowser.open, [f"http://{args.host}:{args.port}/"]).start()
    uvicorn.run(serve_app.create_app(tbl, serve_app.STATIC, args.host), host=args.host, port=args.port)


def cmd_edit(args, console):
    try:
        import uvicorn
        from vz.serve import edit
    except ImportError:
        raise SystemExit('vz edit needs the serve extra: pip install "vz[serve]"') from None
    path = Path(args.model).resolve()
    if path.is_dir():  # a folder: the start screen
        root, file = path, None
    else:  # a file: its folder, opened on the file
        root, file = path.parent, path.name
        if not root.is_dir():
            raise SystemExit(f"vz edit: no such folder: {root}")
        try:
            edit.inside(root, file)
        except edit.HTTPException:
            raise SystemExit(f"vz edit: a model file name ends in {edit.SUFFIX} and does not start with a dot: {path.name}") from None
        try:
            edit.read(path)  # refuse now what the editor could only throw away
        except SimError as ex:
            raise SystemExit(f"vz edit: {ex}") from None
    if not (edit.STATIC / "index.html").exists():
        raise SystemExit("vz edit: the UI is not built; run: npm --prefix ui ci && npm --prefix ui run build")
    if args.open:
        url = f"http://{args.host}:{args.port}/" + (f"?file={quote(file)}" if file else "")
        threading.Timer(1.0, webbrowser.open, [url]).start()
    app = edit.create_app(root, edit.STATIC, args.host)
    try:
        uvicorn.run(app, host=args.host, port=args.port)
    finally:
        app.state.runs.close()  # a run or an experiment still going must not outlive the editor
        app.state.experiments.close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="vz")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a model file and print a summary")
    r.add_argument("model", help="python file defining a module-level `model`, or a .vz.json model file")
    r.add_argument("--until", type=float)
    r.add_argument("--reps", type=int)
    r.add_argument("--warmup", type=float)
    r.add_argument("--seed", type=int)
    r.add_argument("--out", help="write the trace here (.parquet or .jsonl)")
    r.add_argument("--by", action="append", metavar="ATTR",
                   help="also group by this entity attribute (from create rows) or unit attribute (repeatable)")
    r.add_argument("--period", type=float, help="time-of-day period for --bin tables, e.g. 1440")
    r.add_argument("--bin", type=float, help="bin width within --period, e.g. 60")
    r.add_argument("--sl", type=float, help="service level threshold: share first granted within this wait")
    x = sub.add_parser("experiment", help="run a Parameter Variation, Monte Carlo, or Sensitivity Analysis recipe")
    x.add_argument("recipe", help="a .vzexp.json recipe; its `model` is a .vz.json path relative to it")
    x.add_argument("--out", required=True, help="a fresh directory for results.json, replications.csv, and summary.csv")
    x.add_argument("--keep-traces", action="store_true", help="also keep each case's trace, in OUT/traces")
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
    t.add_argument("--kind", action="extend", nargs="+", choices=sorted(trace.KINDS),
                   help="one or more kinds (repeatable)")
    t.add_argument("--from", dest="t_from", type=float)
    t.add_argument("--to", dest="t_to", type=float)
    t.add_argument("--limit", type=int)
    t.add_argument("--format", choices=("table", "jsonl"), default="table")
    t.add_argument("--summary", action="store_true", help="counts per kind and per block instead of rows")
    t.add_argument("--journey", action="store_true", help="with --entity: one row per block visit")
    rp = sub.add_parser("report", help="write a self-contained HTML report from a trace")
    rp.add_argument("trace", help=".parquet or .jsonl trace")
    rp.add_argument("-o", "--out", "--output", dest="output", help="HTML file (default: the trace path with .html)")
    rp.add_argument("--no-open", action="store_true", help="do not open the report in a browser")
    rp.add_argument("--by", action="append", metavar="ATTR", help="add grouped tables, as in `vz run --by`")
    rp.add_argument("--period", type=float, help="fold contents and output-rate charts onto one period")
    rp.add_argument("--bin", type=float, help="bin width within --period")
    sv = sub.add_parser("serve", help="serve the replay UI for a trace")
    sv.add_argument("trace", help=".parquet or .jsonl trace")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--open", action="store_true", help="open the UI in a browser")
    ed = sub.add_parser("edit", help="open the model editor on a folder of .vz.json files, or on one file")
    ed.add_argument("model", nargs="?", default=".",
                    help="a folder (default: this one), or a .vz.json file to open (made on first save if missing)")
    ed.add_argument("--port", type=int, default=8766)
    ed.add_argument("--host", default="127.0.0.1")
    ed.add_argument("--open", action="store_true", help="open the editor in a browser")
    args = p.parse_args(argv)
    console = Console(width=160, markup=False)  # block ids are data: "[/]" must print, not parse
    try:
        {"run": cmd_run, "experiment": cmd_experiment, "validate": cmd_validate, "trace": cmd_trace, "report": cmd_report,
         "serve": cmd_serve, "edit": cmd_edit}[args.cmd](args, console)
    except trace.TraceError as e:
        raise SystemExit(f"vz: {e}") from None
