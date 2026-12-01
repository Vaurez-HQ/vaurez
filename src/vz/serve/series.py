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
    }


def entity_journey(table, rep: int, eid: int) -> list[dict]:
    return [v for v in cli.journey(table, eid) if v["rep"] == rep]
