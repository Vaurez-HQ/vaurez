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
    return {
        "t": 0.0, "seq": -1, "where": {}, "blocked": {}, "out": {},
        "pools": {p["id"]: {"busy": {}, "failed": [], "capacity": p["size"]} for p in g.get("pools", [])},
        "vars": {v["name"]: v["initial"] for v in g.get("vars", [])},
        "gates": {b["id"]: b["gate"]["open"] for b in g["blocks"] if "gate" in b},
    }


def apply(state: dict, row: Row) -> None:
    seq, t, kind, e, b, _, res, unit, data = row
    where, k = state["where"], str(e)
    if kind in ("create", "enter"):
        where[k] = b
    elif kind == "exit":
        where[k] = None
        state["blocked"].pop(k, None)
    elif kind == "batch":
        where[k] = ["batch", data["into"]]
    elif kind == "unbatch":
        where[k] = b
    elif kind in ("destroy", "drop"):
        where.pop(k, None)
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
