"""Rebuild "who is where" at any time t from a trace rep. Movement mirrors vz/invariants.py."""
import copy
import json
from bisect import bisect_right

from vz.core.trace import meta, rows

Row = tuple  # (seq, t, kind, entity, block, port, resource, unit, data); data already parsed


def reps(table) -> list[int]:
    return sorted(set(table.column("rep").to_pylist()))


def new_state(meta: dict) -> dict:
    g = meta["graph"]
    s = {
        "t": 0.0, "seq": -1, "where": {}, "blocked": {}, "out": {},
        "pools": {p["id"]: {"busy": {}, "failed": [], "capacity": p["size"]} for p in g.get("pools", [])},
        "vars": {v["name"]: v["initial"] for v in g.get("vars", [])},
        "gates": {b["id"]: b["gate"]["open"] for b in g["blocks"] if "gate" in b},
    }
    if "space" in g:  # only then, so a trace with no space replays as it always did
        # ponytail: `of` and `lines` never change, yet ride in the state (and every snapshot), so
        # apply keeps its two arguments; pass them beside the state if snapshots get heavy
        s["floor"] = {"of": {b["id"]: b["place"] for b in g["blocks"] if b.get("place")},
                      "lines": [p["id"] for p in g["space"].get("places", []) if p.get("kind") == "line"],
                      "at": {}, "key": {}, "slot": {}, "used": {}, "walk": {}, "ent": {}}
    if g.get("populations"):  # only then, so a trace with no agents replays as it always did
        s["agents"] = {}  # agent -> its population
        if "floor" in s:
            s["floor"]["pos"] = {}  # agent -> where it stands when that is not a place: a point, or along a path
    charts = g.get("statecharts")
    if charts:  # only then, so a trace with no statechart replays as it always did
        s["charts"] = {p["name"]: {c: {leaf: 0 for leaf in leaves} for c, leaves in charts[p["agent"]].items()}
                       for p in g.get("populations", []) if p["agent"] in charts}  # population -> chart -> leaf -> count
        s["chart_of"] = {}  # agent -> chart -> its leaf
    if g.get("data"):  # only then, so a trace with no data elements replays as it always did
        # per data element, pooled over owners: values added so far, their sum, the last x and v
        s["data"] = {d["name"]: {"n": 0, "sum": 0, "x": None, "v": None} for d in g["data"]}
    return s


def _charts(state: dict, row: Row) -> None:
    """Statecharts: the count of each population's agents in each leaf state, and each agent's leaf."""
    _, _, kind, e, b, _, _, _, data = row
    if b is not None:
        return
    k, of = str(e), state["chart_of"]
    if kind == "create":
        counts = state["charts"].get(data["population"])
        if counts is not None:
            of[k] = held = {c: data["attrs"][c] for c in counts}
            for c, leaf in held.items():
                counts[c][leaf] += 1
    elif kind == "attr" and k in of:
        counts = state["charts"][state["agents"][k]]
        for c, leaf in data.items():
            if c in of[k]:
                counts[c][of[k][c]] -= 1
                counts[c][leaf] += 1
                of[k][c] = leaf
    elif kind == "destroy" and k in of:
        counts = state["charts"][state["agents"][k]]
        for c, leaf in of.pop(k).items():
            counts[c][leaf] -= 1


def _leave(f: dict, k: str) -> None:
    """`k` stands nowhere now: its slot is free."""
    place = f["at"].pop(k, None)
    f["key"].pop(k, None)
    i = f["slot"].pop(k, None)
    if i is not None:
        f["used"][place].pop(str(i), None)


def _arrive(f: dict, k: str, place: str, key: float) -> None:
    """`k` stands at `place` (or is walking to it) from `key` on: the order in a line, and, at any
    other place, the lowest free slot. Taken as the walk starts, so every change comes from a row."""
    _leave(f, k)
    f["at"][k], f["key"][k] = place, key
    if place not in f["lines"]:
        used, i = f["used"].setdefault(place, {}), 0
        while str(i) in used:
            i += 1
        used[str(i)], f["slot"][k] = k, i


def _copy(f: dict, k: str, src: str, t: float) -> None:
    """`k` is where `src` is: the same place, or the same point of a walk cut short."""
    if src in f["at"]:
        _arrive(f, k, f["at"][src], t)
    elif src in f["walk"]:
        f["walk"][k] = list(f["walk"][src])


def _floor(f: dict, row: Row) -> None:
    """Where each entity stands and walks. Mirrors the engine's location rules (core spec, Space and movement)."""
    _, t, kind, e, b, _, _, _, data = row
    k = str(e)
    if kind == "create" and b is None and "population" in data:  # an agent: no block, maybe a place or a point
        f["ent"][k] = [data.get("type"), dict(data.get("attrs") or {}), t, t, data["population"]]
        at = data.get("at")
        if isinstance(at, str):
            _arrive(f, k, at, t)
        elif at is not None:
            f["pos"][k] = at
    elif kind == "move" and b is None:  # an agent's walk: no block, to a place or a point
        had = f["slot"].get(k) if f["at"].get(k) == data["from"] else None
        f["walk"][k] = [t, data["time"], data["from"], data["to"], data["paths"], None, None, had]
        if isinstance(data["to"], str):
            f["pos"].pop(k, None)
            _arrive(f, k, data["to"], t + data["time"])
        else:
            _leave(f, k)
            f["pos"][k] = data["to"]
    elif kind == "create":
        f["ent"][k] = [data.get("type"), dict(data.get("attrs") or {}), t, t]  # type, attrs, created, since (in its block)
        if data.get("clone_of") is not None:
            _copy(f, k, str(data["clone_of"]), t)
        elif b in f["of"]:
            _arrive(f, k, f["of"][b], t)
        # else a batch at an unplaced block: its first member's `batch` row has put it where that member was
    elif kind == "attr":
        if k in f["ent"] and data:
            f["ent"][k][1].update(data)
    elif kind == "enter":
        if k in f["ent"]:
            f["ent"][k][3] = t
        place = f["of"].get(b)
        if place is not None and f["at"].get(k) != place:
            f["walk"].pop(k, None)
            _arrive(f, k, place, t)
    elif kind == "move":
        had = f["slot"].get(k) if f["at"].get(k) == data["from"] else None  # the slot it leaves: the page starts the walk there
        f["walk"][k] = [t, data["time"], data["from"], data["to"], data["paths"], b, None, had]
        _arrive(f, k, data["to"], t + data["time"])
    elif kind == "exit":
        w = f["walk"].get(k)
        if w is not None and w[5] == b and w[6] is None:
            if t < w[0] + w[1]:  # cut short: it stays at the point it had reached
                w[6] = t
                _leave(f, k)
            else:
                del f["walk"][k]
    elif kind == "batch":
        into = str(data["into"])
        if into not in f["at"] and into not in f["walk"]:
            _copy(f, into, k, t)  # the batch entity's `create` comes next: it starts where its first member is
        _leave(f, k)
        f["walk"].pop(k, None)
    elif kind == "unbatch":
        if k in f["ent"]:
            f["ent"][k][3] = t
        _copy(f, k, str(data["from"]), t)
    elif kind in ("destroy", "drop"):
        _leave(f, k)
        f["walk"].pop(k, None)
        f["ent"].pop(k, None)
        if "pos" in f:
            f["pos"].pop(k, None)


def apply(state: dict, row: Row) -> None:
    seq, t, kind, e, b, _, res, unit, data = row
    where, k = state["where"], str(e)
    if kind == "enter" or (kind == "create" and b is not None):
        where[k] = b
    elif kind == "create":  # an agent: in a population, not in a block
        state["agents"][k] = data["population"]
        if "charts" in state:
            _charts(state, row)
    elif kind == "exit":
        where[k] = None
        state["blocked"].pop(k, None)
    elif kind == "batch":
        where[k] = ["batch", data["into"]]
    elif kind == "unbatch":
        where[k] = b
    elif kind in ("destroy", "drop"):
        where.pop(k, None)
        if b is None and "charts" in state:
            _charts(state, row)  # before the agent leaves `agents`: its population is read there
        if b is None and "agents" in state:
            state["agents"].pop(k, None)
        if b is not None:  # cumulative per block, the "out" series of /api/series
            state["out"][b] = state["out"].get(b, 0) + 1
        state["blocked"].pop(k, None)
    elif kind == "block":
        state["blocked"][k] = b
    elif kind == "unblock":
        state["blocked"].pop(k, None)
    elif kind == "seize":
        state["pools"][res]["busy"][str(unit)] = e
    elif kind == "release":
        state["pools"][res]["busy"].pop(str(unit), None)
    elif kind == "fail":
        state["pools"][res]["failed"].append(unit)
    elif kind == "repair":
        state["pools"][res]["failed"].remove(unit)
    elif kind == "capacity":
        state["pools"][res]["capacity"] = data["capacity"]
    elif kind == "var":
        state["vars"][data["name"]] = data["value"]
    elif kind == "gate":
        state["gates"][b] = data["open"]
    elif kind == "attr" and "charts" in state:
        _charts(state, row)
    elif kind == "custom" and b is None and "data" in state and isinstance(data, dict) \
            and isinstance(data.get("data"), str) and data["data"] in state["data"]:
        d = state["data"][data["data"]]  # a user's own emit with a "data" key that names no element is left alone
        d["x"], d["v"] = data.get("x"), data["v"]
        if data["v"] is not None:  # an Output of None adds no value
            d["n"] += 1
            d["sum"] += data["v"]
    if "floor" in state:
        _floor(state["floor"], row)
    state["t"], state["seq"] = t, seq


class Index:
    def __init__(self, table, rep: int, every: int = 10_000):
        self.meta = meta(table)
        self.end = self.meta["until"]
        # ponytail: whole rep in memory as Python tuples; read Parquet row groups on demand when traces outgrow RAM
        self.rows: list[Row] = [
            (r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], json.loads(r[9]) if r[9] else None)
            for r in rows(table) if r[0] == rep
        ]
        if not self.rows:
            raise KeyError(f"rep {rep} has no rows")
        self.every = every
        self.times = [r[1] for r in self.rows]
        s, self.snapshots = new_state(self.meta), []
        for i, r in enumerate(self.rows):
            if i % every == 0:
                self.snapshots.append(copy.deepcopy(s))
            apply(s, r)

    def state_at(self, t: float) -> tuple[dict, list[Row]]:
        n = bisect_right(self.times, t)  # rows[:n] have time <= t
        k = min(n // self.every, len(self.snapshots) - 1)
        return self.snapshots[k], self.rows[k * self.every:n]
