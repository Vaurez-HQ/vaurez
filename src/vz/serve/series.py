"""Downsampled dashboard series and per-rep journeys, derived from the trace."""
from bisect import bisect_right

from vz import cli, stats
from vz.core.trace import meta, rows


def sample(step: list[tuple[float, float]], t0: float, t1: float, points: int) -> list[float]:
    # ponytail: sample-and-hold can hide a spike between points; per-bucket max if charts miss peaks
    ts = [s[0] for s in step]
    ps = [t0 + (t1 - t0) * i / (points - 1) for i in range(points)] if points > 1 else [t1]
    return [step[i - 1][1] if (i := bisect_right(ts, p)) else 0 for p in ps]


def series(table, rep: int, t0: float, t1: float, points: int) -> dict:
    g = meta(table)["graph"]
    pools = [p["id"] for p in g.get("pools", [])]
    pl = {p: stats.pool_levels(table, p, rep) for p in pools}
    outs: dict[str, list] = {}
    for r in rows(table):
        if r[0] == rep and r[3] in ("destroy", "drop") and r[5] is not None:
            s = outs.setdefault(r[5], [(0.0, 0)])
            s.append((r[2], s[-1][1] + 1))
    pts = lambda s: sample(s, t0, t1, points)  # noqa: E731
    return {
        "t": [t0 + (t1 - t0) * i / (points - 1) for i in range(points)] if points > 1 else [t1],
        "contents": {b["id"]: pts(stats.levels(table, b["id"], rep)) for b in g["blocks"]},
        "busy": {p: pts(pl[p]["busy"]) for p in pools},
        "capacity": {p: pts([(0.0, next(q["size"] for q in g["pools"] if q["id"] == p))] + pl[p]["capacity"][1:]) for p in pools},
        "vars": {v["name"]: pts([(0.0, v["initial"])] + stats.var_levels(table, v["name"], rep)) for v in g.get("vars", [])},
        "out": {b: pts(s) for b, s in outs.items()},
        **({"populations": {p["name"]: pts(stats.population_levels(table, p["name"], rep)) for p in g["populations"]}}
           if g.get("populations") else {}),
        **({"states": {p["name"]: {c: {leaf: pts(lv) for leaf, lv in stats.state_levels(table, p["name"], c, rep).items()}
                                   for c in g["statecharts"][p["agent"]]}
                       for p in g.get("populations", []) if p["agent"] in g["statecharts"]}}
           if g.get("statecharts") else {}),
        **({"data": data_points(table, rep)} if g.get("data") else {}),
    }


def agent_history(table, rep: int, eid: int) -> dict | None:
    """What the drawer shows of agent `eid`: type, population, values at creation (params and
    traced vars), each change of a traced var as [t, name, value], walks, created and removed
    times. None if `eid` is not an agent in that replication. With statecharts, `charts` holds
    each chart's [t, state] from creation on, and chart names are kept out of attrs and changes."""
    import json
    charts = meta(table)["graph"].get("statecharts", {})
    out = names = None
    for r in rows(table):
        if r[0] != rep or r[4] != eid or r[5] is not None:
            continue
        data = json.loads(r[9]) if r[9] else None
        if r[3] == "create" and data and "population" in data:
            names = charts.get(data["type"], {})
            attrs = data.get("attrs", {})
            out = {"type": data["type"], "population": data["population"], "created": r[2], "removed": None,
                   "attrs": {k: v for k, v in attrs.items() if k not in names}, "changes": [], "walks": 0}
            if names:
                out["charts"] = {c: [[r[2], attrs[c]]] for c in names}
        elif out is None:
            continue
        elif r[3] == "attr":
            for name, value in data.items():
                if name in names:
                    out["charts"][name].append([r[2], value])
                else:
                    out["changes"].append([r[2], name, value])
        elif r[3] == "move":
            out["walks"] += 1
        elif r[3] == "destroy":
            out["removed"] = r[2]
    return out


def entity_journey(table, rep: int, eid: int) -> list[dict]:
    return [v for v in cli.journey(table, eid) if v["rep"] == rep]


def data_points(table, rep: int) -> dict:
    """Per data element, its rows in replication `rep` pooled over owners: {"t", "x", "v"} lists
    (x None where an element has none), a null Output left out."""
    import json
    names = {d["name"] for d in meta(table)["graph"].get("data", [])}
    out = {n: {"t": [], "x": [], "v": []} for n in names}
    for r in rows(table):
        if r[0] == rep and r[3] == "custom" and r[5] is None and r[9] and '"data"' in r[9]:
            d = json.loads(r[9])
            p = out.get(d.get("data")) if isinstance(d, dict) and isinstance(d.get("data"), str) else None
            if p is not None and d["v"] is not None:
                p["t"].append(r[2])
                p["x"].append(d.get("x"))
                p["v"].append(d["v"])
    return out


def _hold(xs, vs, grid):
    """Each grid point's value: the v of the last point whose x is at or before it, None before any.
    The points come in time order; a Data Set filled by hand may give x in any order, so sort."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    xs, vs = [xs[i] for i in order], [vs[i] for i in order]
    return [vs[i - 1] if (i := bisect_right(xs, p)) else None for p in grid]


def chart_data(graph: dict, s: dict, at: float) -> list[dict]:
    """What each chart of `graph` draws at time `at`, from `s` (what `series` gives, with "data"
    from `data_points`). Time kinds: {"t", "y"}, a column per series on the grid up to `at` (a
    window keeps the latest stretch). plot: {"x", "y"}, per series the points so far. histogram:
    {"edges", "counts"}, bins shared by the series over the values so far. bar, stack, pie:
    {"values"}, one per series at `at`. Ported line for line to ui/src/dashboard.ts."""
    kinds = {d["name"]: d for d in graph.get("data", [])}
    pts = s.get("data", {})
    n = 0
    while n < len(s["t"]) and s["t"][n] <= at:
        n += 1

    def so_far(name):
        p = pts.get(name, {"t": [], "x": [], "v": []})
        k = 0
        while k < len(p["t"]) and p["t"][k] <= at:
            k += 1
        return p["x"][:k], p["v"][:k]

    def column(src):
        """A source's values on the whole grid."""
        scope, id = src[0], src[1]
        if scope == "var":
            return s["vars"][id]
        if scope == "population":
            return s["populations"][id] if src[2] == "size" else s["states"][id][src[2].split(".")[0]][src[2].split(".", 1)[1]]
        if scope == "pool":
            busy, cap = s["busy"][id], s["capacity"][id]
            return busy if src[2] == "in_use" else [b / c if c else 0 for b, c in zip(busy, cap)]
        if scope == "block":
            return s["contents"][id]
        xs, vs = so_far(id)
        return _hold(xs, vs, s["t"])

    def now(src):
        """A source's value at `at`: on the grid, or from the data so far."""
        if src[0] != "data":
            col = column(src)
            return col[n - 1] if n else None
        _, vs = so_far(src[1])
        d = kinds[src[1]]
        if not vs:
            return None
        if d["kind"] in ("dataset", "output") or d.get("continuous"):
            return vs[-1]
        total = 0
        for v in vs:  # in order, not sum(): CPython's sum of floats is compensated, JavaScript's is not
            total += v
        return total / len(vs)

    out = []
    for c in graph.get("charts", []):
        srcs = [x["source"] for x in c["series"]]
        got = {"name": c["name"], "kind": c["kind"]}
        if c["kind"] in ("time_plot", "time_stack"):
            lo = 0
            if c.get("window") is not None:
                while lo < n and s["t"][lo] < at - c["window"]:
                    lo += 1
            got["t"] = s["t"][lo:n]
            got["y"] = [column(src)[lo:n] for src in srcs]
        elif c["kind"] == "plot":
            got["x"], got["y"] = [], []
            for src in srcs:
                xs, vs = so_far(src[1])
                got["x"].append(xs)
                got["y"].append(vs)
        elif c["kind"] == "histogram":
            values = [so_far(src[1])[1] for src in srcs]
            decls = [kinds[src[1]] for src in srcs]
            bins = max([d["bins"] for d in decls if d["kind"] == "histogram"] or [10])  # Statistics declare none
            lows = [d["low"] if d.get("low") is not None else min(v) for d, v in zip(decls, values)
                    if d.get("low") is not None or v]
            highs = [d["high"] if d.get("high") is not None else max(v) for d, v in zip(decls, values)
                     if d.get("high") is not None or v]
            if not lows or not highs:
                got["edges"], got["counts"] = [], [[] for _ in srcs]
            else:
                low, high = min(lows), max(highs)
                span = high - low
                got["edges"] = [low + span * i / bins for i in range(bins)] + [high]
                got["counts"] = []
                for v in values:
                    counts = [0] * bins
                    for x in v:
                        if low <= x <= high:
                            counts[min(int((x - low) * bins / span), bins - 1) if span else 0] += 1
                    got["counts"].append(counts)
        else:
            got["values"] = [now(src) for src in srcs]
        out.append(got)
    return out
