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
