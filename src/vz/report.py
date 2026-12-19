"""Self-contained offline HTML report built from a trace alone (no Python model needed)."""
import bisect
import html
import json
import math
from collections import defaultdict

from vz.core.trace import meta, rows
from vz.stats import DELTA, per_rep, pool_levels, population_levels, state_levels, summarize, var_levels

# The same colours and type as the editor (ui/src/index.css); written out here because a report is one file.
CSS = """body{font:14px/1.5 ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;margin:0 auto;padding:2.5rem 2rem 4rem;
max-width:1100px;color:#161a21;background:#fff;font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}
h1{font-size:1.7rem;letter-spacing:-.02em;margin:0 0 1.5rem}h2{font-size:1.15rem;letter-spacing:-.01em;margin:2.75rem 0 .9rem;
padding-bottom:.45rem;border-bottom:1px solid #e1e4ea}h3{font-size:.95rem;margin:1.5rem 0 .5rem;color:#434b58}
table{border-collapse:collapse;margin:.5rem 0 1.5rem;font-size:13px}td,th{border-bottom:1px solid #e1e4ea;padding:.4rem .9rem .4rem .7rem;
text-align:left;vertical-align:top}th{background:#f3f4f7;color:#434b58;font-weight:600;border-bottom-color:#cbd0d9;white-space:nowrap}
tr:hover td{background:#f7f8fa}a{color:#0a6451}"""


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


def walking(table, m, st) -> str:
    """Where entities walked, after warmup: each Move block, each route, and the distance per
    entity that left. Nothing for a model with no Move."""
    moves = [b["id"] for b in m["graph"]["blocks"] if b.get("type") == "Move"]
    if not moves:
        return ""
    unit = m["graph"].get("space", {}).get("unit", "")
    u = f" ({unit})" if unit else ""

    def place(at):  # a walk starts at a place, part way along a path, or at a free point
        if isinstance(at, str):
            return at
        return f"{at['at']:g} along {at['path']}" if "path" in at else f"({at['x']:g}, {at['y']:g})"

    routes = defaultdict(int)  # (from, to, length) -> walks, all replications
    for _, _, t, kind, _, b, _, _, _, data in rows(table):
        if kind == "move" and b is not None and t >= m["warmup"]:  # a Move block's walk, not an agent's
            d = json.loads(data)
            routes[(place(d["from"]), d["to"], round(d["length"], 6))] += 1
    by_move = _table(("move", "walks", f"mean distance{u}", f"mean speed{u[:-1] + ' per time unit)' if u else ''}", "mean time walking"),
                     [(b, *(st.get(("block", b, mt), "") for mt in ("entries", "mean_distance", "mean_speed", "mean_time"))) for b in moves])
    by_route = _table(("from", "to", "walks", f"length{u}"),
                      [(a, b, n, f"{length:g}") for (a, b, length), n in sorted(routes.items(), key=lambda kv: -kv[1])])
    # ponytail: tables only; a histogram of distance per entity needs stats to hand out each entity's total
    total = _table(("metric", "mean ± 95% CI"), [(f"distance walked per entity that left{u}", st.get(("system", "", "mean_distance"), ""))])
    return _section("walking", "Walking", f"<h3>Move blocks</h3>{by_move}<h3>Routes (all replications)</h3>{by_route}<h3>System</h3>{total}")


def _step(go, series, name, **kw):
    return go.Scatter(x=[t for t, _ in series], y=[v for _, v in series], name=name, line_shape="hv", **kw)


def _intervals(until, warm, period, bin):
    """For each bin of the period, the pieces [a, b) of [warm, until] that fall in it."""
    n = round(period / bin)
    out = [[] for _ in range(n)]
    k = int(warm // period)
    while k * period < until:
        for j in range(n):
            a, b = max(k * period + j * bin, warm), min(k * period + (j + 1) * bin, until)
            if a < b:
                out[j].append((a, b))
        k += 1
    return out


def _area(series, a, b) -> float:
    """Integral of a step series [(t, level), ...] over [a, b)."""
    i = max(bisect.bisect_right(series, (a, math.inf)) - 1, 0)
    total = 0.0
    while i < len(series) and series[i][0] < b:
        t, v = series[i]
        end = series[i + 1][0] if i + 1 < len(series) else math.inf
        lo, hi = max(t, a), min(end, b)
        if lo < hi:
            total += v * (hi - lo)
        i += 1
    return total


def folded(series_per_rep, until, warm, period, bin) -> list:
    """Time-weighted mean level per bin of the period, over every day and replication."""
    out = []
    for pieces in _intervals(until, warm, period, bin):
        span = sum(b - a for a, b in pieces) * len(series_per_rep)
        out.append(sum(_area(s, a, b) for s in series_per_rep for a, b in pieces) / span if span else math.nan)
    return out


def _small(go, title, ytitle, until, height=180):
    fig = go.Figure()
    fig.update_layout(title=title, xaxis_title="t", yaxis_title=ytitle, height=height,
                      margin=dict(t=35, b=30, l=50, r=10), showlegend=False)
    fig.update_xaxes(range=[0, until])
    return fig


def _all_levels(table) -> dict:
    """{(rep, block): step series of contents}, in one pass over the trace."""
    out = defaultdict(lambda: [(0.0, 0)])
    for r in rows(table):
        d = DELTA.get(r[3])
        if d and r[5] is not None:
            s = out[(r[0], r[5])]
            s.append((r[2], s[-1][1] + d))
    return out


def contents(table, m, period=None, bin=None) -> str:
    """One small chart per block on a shared x range: replication 0 as a step line, or with a
    period the mean over periods and replications per bin."""
    go, _, _ = _plotly()
    figs = []
    reps = range(m["replications"])
    lv = _all_levels(table)
    for b in m["graph"]["blocks"]:
        if period:
            ys = folded([lv[(r, b["id"])] for r in reps], m["until"], m["warmup"], period, bin)
            fig = _small(go, f"Contents of {b['id']} (mean over periods and replications)", "entities", period)
            fig.add_trace(go.Bar(x=[(j + 0.5) * bin for j in range(len(ys))], y=ys, width=bin))
        else:
            s = lv[(0, b["id"])]
            fig = _small(go, f"Contents of {b['id']} (replication 0)", "entities", m["until"])
            fig.add_trace(_step(go, [*s, (m["until"], s[-1][1])], b["id"]))
        figs.append(_fig(fig))
    return _section("contents", "Contents over time", "".join(figs))


def output_rate(table, m, period=None, bin=None) -> str:
    """Departures per time unit per Sink, mean over replications (folded onto one period if given)."""
    go, _, _ = _plotly()
    until, warm, n = m["until"], m["warmup"], m["replications"]
    if period:
        pieces = _intervals(until, warm, period, bin)
        width, nb = bin, len(pieces)
        cover = [sum(b - a for a, b in p) * n for p in pieces]
        place = lambda t: int(t % period // bin)
    else:
        nb = 50
        width = until / nb
        cover = [width * n] * nb
        place = lambda t: min(int(t // width), nb - 1)
    departures = defaultdict(list)
    for r in rows(table):
        if r[3] == "destroy":
            departures[r[5]].append(r[2])
    figs = []
    for b in (b["id"] for b in m["graph"]["blocks"] if b["type"] == "Sink"):
        counts = [0] * nb
        for t in departures.get(b, ()):
            if t >= warm or not period:
                counts[place(t)] += 1
        ys = [c / cv if cv else math.nan for c, cv in zip(counts, cover)]
        title = f"Output rate of {b}" + (" (mean over periods and replications)" if period else " (mean over replications)")
        fig = _small(go, title, "per time unit", period or until)
        fig.add_trace(go.Bar(x=[(j + 0.5) * width for j in range(nb)], y=ys, width=width))
        figs.append(_fig(fig))
    return _section("output-rate", "Output rate per Sink", "".join(figs) or "<p>No sinks.</p>")


def layers(g) -> dict:
    """Layer of each block: shortest number of connections from a block nothing feeds (BFS, so
    loops do not push blocks further right). Unreachable blocks go to layer 0."""
    nxt, fed = {}, set()
    for c in g["connections"]:
        nxt.setdefault(c["from"], []).append(c["to"])
        fed.add(c["to"])
    layer = {b["id"]: 0 for b in g["blocks"] if b["id"] not in fed}
    frontier = list(layer)
    while frontier:
        new = []
        for a in frontier:
            for b in nxt.get(a, []):
                if b not in layer:
                    layer[b] = layer[a] + 1
                    new.append(b)
        frontier = new
    for b in g["blocks"]:
        layer.setdefault(b["id"], 0)
    return layer


def diagram(m) -> str:
    """A plain layered SVG of the model graph: one column per layer, arrows for connections."""
    g = m["graph"]
    if not g["blocks"]:  # an agent model may have none
        return ""
    lay = layers(g)
    cols = {}
    for b in g["blocks"]:
        cols.setdefault(lay[b["id"]], []).append(b)
    W, H, GX, GY = 130, 36, 60, 18
    pos = {b["id"]: (x * (W + GX) + 10, y * (H + GY) + 10) for x, bs in cols.items() for y, b in enumerate(bs)}
    width = (max(cols) + 1) * (W + GX) + 20
    height = max(len(bs) for bs in cols.values()) * (H + GY) + 20
    parts = ['<defs><marker id="arr" markerWidth="8" markerHeight="8" refX="8" refY="4" orient="auto">'
             '<path d="M0,0 L8,4 L0,8 z" fill="#8a93a3"/></marker></defs>']
    for c in g["connections"]:
        (x1, y1), (x2, y2) = pos[c["from"]], pos[c["to"]]
        parts.append(f'<line x1="{x1 + W}" y1="{y1 + H / 2}" x2="{x2}" y2="{y2 + H / 2}" stroke="#8a93a3" '
                     f'marker-end="url(#arr)"/>')
    for b in g["blocks"]:
        x, y = pos[b["id"]]
        parts.append(f'<rect x="{x}" y="{y}" width="{W}" height="{H}" rx="5" fill="#fff" stroke="#cbd0d9"/>'
                     f'<text x="{x + W / 2}" y="{y + 15}" text-anchor="middle" font-size="12">{html.escape(b["id"])}</text>'
                     f'<text x="{x + W / 2}" y="{y + 29}" text-anchor="middle" font-size="10" fill="#6b7482">'
                     f'{html.escape(b.get("type", ""))}</text>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">{"".join(parts)}</svg>'
    return _section("diagram", "Model diagram", svg)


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


def populations(table, m, st) -> str:
    """Each population: its numbers (mean ± 95% CI) and its size over time in replication 0."""
    pops = [p["name"] for p in m["graph"].get("populations", [])]
    if not pops:
        return ""
    go, _, _ = _plotly()
    metrics = ("created", "removed", "mean_size", "max_size", "final_size", "mean_time_alive")
    parts = [_table(("population", *metrics), [(p, *(st.get(("population", p, mt), "") for mt in metrics)) for p in pops])]
    for p in pops:
        s = population_levels(table, p)
        fig = go.Figure(_step(go, [*s, (m["until"], s[-1][1])], p))
        fig.update_layout(title=f"Population {p} (replication 0)", xaxis_title="t", yaxis_title="agents", height=300)
        parts.append(_fig(fig))
    g = m["graph"]
    for p in g.get("populations", []):  # per statechart, its agents by leaf state, stacked
        got = g.get("statechart_fills", {}).get(p["agent"], [])
        got = [got] if isinstance(got, dict) else got  # a stage 2 trace: one object, its first chart's
        own = {c["chart"]: c["fills"] for c in got}
        for chart in g.get("statecharts", {}).get(p["agent"], {}):
            fig = go.Figure()
            levels = state_levels(table, p["name"], chart)
            ts = sorted({t for lv in levels.values() for t, _ in lv} | {m["until"]})  # stacked bands share their x
            for leaf, lv in levels.items():
                at = dict(lv)  # the last count at each time
                held, ys = 0, []
                for t in ts:
                    held = at.get(t, held)
                    ys.append(held)
                color = own.get(chart, {}).get(leaf)
                fig.add_trace(_step(go, list(zip(ts, ys)), leaf, stackgroup="one",
                                    **({"fillcolor": color, "line_color": color} if color else {})))
            fig.update_layout(title=f"{p['name']}: {chart} by state (replication 0)", xaxis_title="t",
                              yaxis_title="agents", height=300)
            parts.append(_fig(fig))
    return _section("populations", "Populations", "".join(parts))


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


def charts(table, m) -> str:
    """Each chart of the model, as the Dashboard draws it at the end of the run: the time kinds and
    plot for replication 0; a histogram of the values of every replication; bar and stack one group
    per replication; pie the mean over replications of each value at the end."""
    from vz.serve.series import chart_data, data_points, series
    g = m["graph"]
    if not g.get("charts"):
        return ""
    go, _, _ = _plotly()
    until, reps = m["until"], m["replications"]
    first = series(table, 0, 0, until, 400, cap=None)  # every point: the report is exact
    need_all = any(c["kind"] in ("bar", "stack", "pie") for c in g["charts"])
    each = [first, *(series(table, r, 0, until, 400, cap=None) for r in range(1, reps))] if need_all else [first]
    pooled = dict(first)
    if g.get("data"):
        points = [first["data"], *(data_points(table, r) for r in range(1, reps))]
        pooled["data"] = {n: {k: [x for p in points for x in p[n][k]] for k in ("t", "x", "v")} for n in first["data"]}
    at_end = [chart_data(g, s, until) for s in each]
    hist = {d["name"]: d for d in chart_data(g, pooled, until)}
    figs = []
    for i, c in enumerate(g["charts"]):
        names = [x.get("title") or " ".join(x["source"][1:]) for x in c["series"]]
        colors = [x.get("color") for x in c["series"]]
        d, k = at_end[0][i], c["kind"]
        fig = go.Figure()
        title = c.get("title") or c["name"]
        if k in ("time_plot", "time_stack"):
            for j, y in enumerate(d["y"]):
                fig.add_trace(go.Scatter(x=d["t"], y=y, name=names[j], mode="lines", line_shape="hv",
                                         line_color=colors[j], **({"stackgroup": "one"} if k == "time_stack" else {})))
            title += " (replication 0)"
        elif k == "plot":
            for j in range(len(names)):
                fig.add_trace(go.Scatter(x=d["x"][j], y=d["y"][j], name=names[j], mode="markers", marker_color=colors[j]))
            title += " (replication 0)"
        elif k == "histogram":
            h = hist[c["name"]]
            mids = [(a + b) / 2 for a, b in zip(h["edges"], h["edges"][1:])]
            for j, counts in enumerate(h["counts"]):
                fig.add_trace(go.Bar(x=mids, y=counts, name=names[j], marker_color=colors[j]))
            title += f" (all {reps} replications)"
        elif k in ("bar", "stack"):
            runs = [f"Run {r + 1}" for r in range(len(at_end))]
            for j in range(len(names)):
                fig.add_trace(go.Bar(x=runs, y=[a[i]["values"][j] for a in at_end], name=names[j], marker_color=colors[j]))
            fig.update_layout(barmode="stack" if k == "stack" else "group")
            title += " (at the end, each replication)"
        else:
            means = []
            for j in range(len(names)):
                vs = [a[i]["values"][j] for a in at_end if a[i]["values"][j] is not None]
                means.append(max(0, sum(vs) / len(vs)) if vs else 0)
            fig.add_trace(go.Pie(labels=names, values=means, marker_colors=colors if all(colors) else None, sort=False))
            title += f" (at the end, mean of {len(at_end)} replications)"
        fig.update_layout(title=title, height=320, showlegend=c.get("legend", True), xaxis_title="t" if k.startswith("time") else None)
        if c.get("y_min") is not None or c.get("y_max") is not None:
            fig.update_yaxes(range=[c.get("y_min"), c.get("y_max")])
        figs.append(f'<div data-chart="{html.escape(c["name"])}">{_fig(fig)}</div>')
    return _section("charts", "Charts", "".join(figs))


def data_table(st, m) -> str:
    """Each data element's numbers, mean ± 95% CI over replications."""
    from vz.stats import DATA_METRICS
    decls = m["graph"].get("data", [])
    if not decls:
        return ""
    cols = list(dict.fromkeys(x for ms in DATA_METRICS.values() for x in ms))
    body = [(d["name"], d["kind"] + (" (continuous)" if d.get("continuous") else ""), d.get("agent", "main"),
             *(st.get(("data", d["name"], c), "") if c in DATA_METRICS[d["kind"]] else "" for c in cols)) for d in decls]
    return _section("data", "Data (mean ± 95% CI)", _table(("element", "kind", "owner", *cols), body))


def build_report(table, by=(), period=None, bin=None) -> str:
    if (period is None) != (bin is None):
        raise ValueError("give both period and bin")
    _, _, po = _plotly()
    m = meta(table)
    st = summarize(table, by=by)
    body = "".join([header(m), diagram(m), graph(m), summary(st, by), walking(table, m, st),
                    contents(table, m, period, bin), output_rate(table, m, period, bin), pools(table, m),
                    populations(table, m, st), charts(table, m), data_table(st, m), variables(table, m),
                    time_in_system(table, m), replications(table)])
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>vz report</title><style>{CSS}</style>"
            f"<script>{po.get_plotlyjs()}</script></head><body><h1>vz report</h1>{body}</body></html>")
