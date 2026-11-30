"""Self-contained offline HTML report built from a trace alone (no Python model needed)."""
import html
import math

from vz.core.trace import meta, rows
from vz.stats import levels, per_rep, pool_levels, summarize, var_levels

CSS = """body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:1100px;color:#222}
table{border-collapse:collapse;margin:.5rem 0 1.5rem}td,th{border:1px solid #ccc;padding:.25rem .6rem;text-align:left}
th{background:#f3f3f3}h2{margin-top:2.5rem;border-bottom:1px solid #ddd}"""


def _plotly():
    try:
        import plotly.graph_objects as go
        import plotly.io as pio
        import plotly.offline as po
    except ImportError:
        raise SystemExit("vz report needs plotly: pip install vz[report]") from None
    return go, pio, po


def _table(header, body) -> str:
    th = "".join(f"<th>{html.escape(str(h))}</th>" for h in header)
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in body)
    return f"<table><tr>{th}</tr>{trs}</table>"


def _section(id, title, body) -> str:
    return f'<section id="{id}"><h2>{html.escape(title)}</h2>{body}</section>'


def _fig(fig) -> str:
    _, pio, _ = _plotly()
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def header(m) -> str:
    keys = ("seed", "replications", "until", "warmup", "version")
    return _section("run", "Run", _table(keys, [[m.get(k, "") for k in keys]]))


def graph(m) -> str:
    g = m["graph"]
    blocks = _table(("block", "type", "params"), [
        (b["id"], b["type"], ", ".join(f"{k}={v}" for k, v in b.items() if k not in ("id", "type") and v is not None))
        for b in g["blocks"]])
    pools = _table(("pool", "capacity", "schedule", "failures"), [
        (p["id"], p["capacity"], p.get("schedule") or "", p.get("failures") or "") for p in g.get("pools", [])])
    conns = _table(("from", "out", "to", "in"), [(c["from"], c["out"], c["to"], c["in"]) for c in g["connections"]])
    return _section("graph", "Model graph", f"<h3>Blocks</h3>{blocks}<h3>Pools</h3>{pools}<h3>Connections</h3>{conns}")


def summary(st, by=()) -> str:
    """The same tables as `vz run`, mean ± 95% CI over replications."""
    parts = []
    grouped = [(s, s.capitalize()) for a in by for s in (f"by {a}", f"pool by {a}")]
    for scope, title in (("block", "Blocks"), ("pool", "Pools"), ("system", "System"), ("var", "Vars"),
                         ("custom", "Custom row fields"), *grouped):
        ids = list(dict.fromkeys(k[1] for k in st if k[0] == scope))
        metrics = list(dict.fromkeys(k[2] for k in st if k[0] == scope))
        if not metrics:
            continue
        if scope == "system":
            parts.append(f"<h3>{title}</h3>" + _table(("metric", "mean ± 95% CI"), [(mt, st[(scope, "", mt)]) for mt in metrics]))
        else:
            body = [(i, *(st.get((scope, i, mt), "") for mt in metrics)) for i in ids]
            parts.append(f"<h3>{title}</h3>" + _table((scope, *metrics), body))
    return _section("summary", "Summary (mean ± 95% CI)", "".join(parts))


def _step(go, series, name, **kw):
    return go.Scatter(x=[t for t, _ in series], y=[v for _, v in series], name=name, line_shape="hv", **kw)


def contents(table, m) -> str:
    go, _, _ = _plotly()
    series = {b["id"]: levels(table, b["id"]) for b in m["graph"]["blocks"]}
    fig = go.Figure([_step(go, [*s, (m["until"], s[-1][1])], b) for b, s in series.items()])
    fig.update_layout(title="Contents per block (replication 0)", xaxis_title="t", yaxis_title="entities")
    return _section("contents", "Contents over time", _fig(fig))


def pools(table, m) -> str:
    go, _, _ = _plotly()
    figs = []
    for p in m["graph"].get("pools", []):
        lv = {k: [*s, (m["until"], s[-1][1])] for k, s in pool_levels(table, p["id"]).items()}
        fig = go.Figure([_step(go, lv["failed"], "failed", fill="tozeroy", line_color="rgba(214,39,40,.6)"),
                         _step(go, lv["capacity"], "capacity", line_dash="dash"),
                         _step(go, lv["busy"], "busy")])
        fig.update_layout(title=f"Pool {p['id']} (replication 0)", xaxis_title="t", yaxis_title="units")
        figs.append(_fig(fig))
    return _section("pools", "Pools: busy vs capacity, failed shaded", "".join(figs) or "<p>No pools.</p>")


def variables(table, m) -> str:
    go, _, _ = _plotly()
    figs = []
    for v in m["graph"].get("vars", []):
        s = var_levels(table, v["name"])
        fig = go.Figure(_step(go, [*s, (m["until"], s[-1][1])], v["name"]))
        fig.update_layout(title=f"Var {v['name']} (replication 0)", xaxis_title="t", yaxis_title="value", height=300)
        figs.append(_fig(fig))
    return _section("vars", "Vars over time", "".join(figs)) if figs else ""


def sojourns(table, warmup) -> list:
    """Time in system of every entity created after warmup that left through a Sink, all replications."""
    born, out = {}, []
    for rep, _, t, kind, e, _, _, _, _, data in rows(table):
        if kind == "create":
            born[(rep, e)] = t
        elif kind == "destroy" and data is None and born[(rep, e)] >= warmup:
            out.append(t - born[(rep, e)])
    return out


def time_in_system(table, m) -> str:
    go, _, _ = _plotly()
    fig = go.Figure(go.Histogram(x=sojourns(table, m["warmup"]), name="time in system"))
    fig.update_layout(title="Time in system (all replications, after warmup)", xaxis_title="t", yaxis_title="entities")
    return _section("time-in-system", "Time in system", _fig(fig))


def replications(table) -> str:
    go, _, _ = _plotly()
    reps = per_rep(table)
    metrics = [k for k in reps[0] if k[0] == "system"]
    figs = []
    for k in metrics:
        ys = [r[k] for r in reps]
        if all(isinstance(y, float) and math.isnan(y) for y in ys):
            continue
        fig = go.Figure(go.Scatter(x=list(range(len(ys))), y=ys, mode="markers", name=k[2]))
        fig.update_layout(title=k[2], xaxis_title="replication", height=260, margin=dict(t=40, b=30))
        figs.append(_fig(fig))
    return _section("replications", "Per replication system metrics", "".join(figs))


def build_report(table, by=()) -> str:
    _, _, po = _plotly()
    m = meta(table)
    body = "".join([header(m), graph(m), summary(summarize(table, by=by), by), contents(table, m), pools(table, m), variables(table, m),
                    time_in_system(table, m), replications(table)])
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>vz report</title><style>{CSS}</style>"
            f"<script>{po.get_plotlyjs()}</script></head><body><h1>vz report</h1>{body}</body></html>")
