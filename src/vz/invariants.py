"""Trace invariants. Every trace a test produces is checked against these."""
import math
from collections import defaultdict

import json

from vz.core.trace import meta, rows

_MISSING = object()


class InvariantError(AssertionError):
    pass


def _check_move(fail, r, where, walked, movers, space):
    """A `move` row: at a Move block, for an entity in it, once per visit, along paths that exist and join."""
    e, b, data = r[4], r[5], r[9]
    if b not in movers:
        fail(f"move row at {b}, which is not a Move", r)
    if where.get(e) != b:
        fail(f"move for an entity not in {b}", r)
    if e in walked:
        fail("move twice in one visit", r)
    walked.add(e)
    if space is None:
        fail("move row, but the header has no space", r)
    places, ends = space
    d = json.loads(data) if data else {}
    if not {"from", "to", "paths", "length", "time"} <= set(d) or not isinstance(d["paths"], list):
        fail("move row needs from, to, paths, length, and time", r)
    for key in ("length", "time"):
        v = d[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not v >= 0:
            fail(f"move {key} must be a number >= 0", r)
    if d["to"] not in places:
        fail(f"move to {d['to']!r}: no place {d['to']!r} in the space", r)
    for p in d["paths"]:
        if p not in ends:
            fail(f"move along {p!r}: no path {p!r} in the space", r)
    for p, q in zip(d["paths"], d["paths"][1:]):
        if not ends[p] & ends[q]:
            fail(f"move along {p} then {q}, which share no place", r)


def _loc_ok(v, space, nothing=False) -> bool:
    """A location in row data: a place id, {"x", "y"}, {"path", "at"}, or (for a `from`) null."""
    places, ends = space
    if v is None:
        return nothing
    if isinstance(v, str):
        return v in places
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    if isinstance(v, dict) and set(v) == {"x", "y"}:
        return num(v["x"]) and num(v["y"])
    return isinstance(v, dict) and set(v) == {"path", "at"} and v["path"] in ends and num(v["at"])


def _check_agent_move(fail, r, agents, walks, space):
    """An agent's `move` row (block null): a live agent, real locations, and a walk that had ended
    starts where it ended."""
    e, t, data = r[4], r[2], r[9]
    if e not in agents:
        fail("move with no block for an entity that is not a live agent", r)
    if space is None:
        fail("move row, but the header has no space", r)
    d = json.loads(data) if data else {}
    if not {"from", "to", "paths", "length", "time"} <= set(d) or not isinstance(d["paths"], list):
        fail("move row needs from, to, paths, length, and time", r)
    for key in ("length", "time"):
        v = d[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not v >= 0:
            fail(f"move {key} must be a number >= 0", r)
    if not _loc_ok(d["from"], space, nothing=True) or not _loc_ok(d["to"], space):
        fail("move from or to is not a location of the space", r)
    places, ends = space
    for p in d["paths"]:
        if p not in ends:
            fail(f"move along {p!r}: no path {p!r} in the space", r)
    last = walks.get(e)
    # ponytail: a walk cut short (a new move, a stop) is not checked against the point reached,
    # which needs the geometry; a walk that had ended must start the next one where it ended.
    if last is not None and t > last[0] + last[1] and d["from"] != last[2]:
        fail(f"walk starts at {d['from']!r}, but the last one ended at {last[2]!r}", r)
    walks[e] = (t, d["time"], d["to"])


def check(table) -> None:
    m = meta(table)
    cap = {b["id"]: b.get("capacity") or math.inf for b in m["graph"]["blocks"]}
    size = {p["id"]: p["size"] for p in m["graph"].get("pools", [])}
    gates = {b["id"] for b in m["graph"]["blocks"] if "gate" in b}
    names = {v["name"] for v in m["graph"].get("vars", [])}
    movers = {b["id"] for b in m["graph"]["blocks"] if b.get("type") == "Move"}
    sp = m["graph"].get("space")
    space = sp and ({p["id"] for p in sp.get("places", [])}, {p["id"]: {p["from"], p["to"]} for p in sp.get("paths", [])})
    pops = {p["name"] for p in m["graph"].get("populations", [])}
    charts = {t: {c: set(leaves) for c, leaves in cs.items()} for t, cs in m["graph"].get("statecharts", {}).items()}
    by_rep = defaultdict(list)
    for r in rows(table):
        by_rep[r[0]].append(r)
    for rep, rs in by_rep.items():
        _check_rep(rep, rs, cap, size, gates, names, movers, space, pops, charts)


def _check_states(fail, r, values, charts):
    """Each statechart key among `values` holds a declared leaf state of that chart."""
    for k, v in values.items():
        if k in charts and v not in charts[k]:
            fail(f"statechart {k} in {v!r}, which is not one of its leaf states", r)


def _check_rep(rep, rs, cap, size, gates, names, movers=frozenset(), space=None, pops=frozenset(), charts=None):
    def fail(msg, r):
        raise InvariantError(f"rep {rep}: {msg} at {r}")

    where = {}  # entity -> block id it is in; None between exit and enter/drop; ("batch", id) inside a batch
    inside = defaultdict(int)  # batch entity -> members inside it
    ended = set()
    level = defaultdict(int)
    holder = {}  # (pool, unit) -> entity
    failed = set()
    holding = defaultdict(int)  # entity -> units held
    created = destroyed = dropped = 0
    walked = set()  # entities with a move row in their present block visit
    agents = {}  # live agent -> its population (an entity created with no block)
    agent_charts = {}  # agent -> {chart: leaf states} of its type, when the header lists statecharts
    walks = {}  # agent -> (t, time, to) of its last move row
    last_t = -math.inf
    for i, r in enumerate(rs):
        _, seq, t, kind, e, b, _, res, unit, data = r
        key = (res, unit)
        if res is not None and unit is not None and not 0 <= unit < size.get(res, 0):
            fail(f"pool {res} has no unit {unit}", r)
        if seq != i:
            fail(f"seq {seq} != expected {i}", r)
        if not t >= last_t:  # also NaN
            fail("time went backwards or is NaN", r)
        last_t = t
        if isinstance(where.get(e), tuple) and kind not in ("unbatch", "attr", "custom"):  # not movement
            fail(f"{kind} for an entity inside a batch", r)
        if kind in ("enter", "exit"):
            walked.discard(e)
        if kind == "move" and b is None:
            _check_agent_move(fail, r, agents, walks, space)
        elif kind == "move":
            _check_move(fail, r, where, walked, movers, space)
        elif kind == "create" and b is None:
            d = json.loads(data) if data else {}
            pop = d.get("population")
            if charts:
                agent_charts[e] = charts.get(d.get("type"), {})
                _check_states(fail, r, d.get("attrs", {}), agent_charts[e])
            if e in where or e in ended or e in agents:
                fail("entity created twice", r)
            if pop not in pops:
                fail(f"agent created in {pop!r}, which is not a population of the model", r)
            agents[e] = pop
            created += 1
        elif kind == "destroy" and b is None:
            if e not in agents:
                fail("destroy with no block for an entity that is not a live agent", r)
            del agents[e]
            ended.add(e)
            destroyed += 1
        elif kind == "create":
            if e in where or e in ended:
                fail("entity created twice", r)
            orig = json.loads(data).get("clone_of") if data else None
            if orig is not None and orig not in where:
                fail(f"clone of {orig}, which is not in the system", r)
            where[e] = b
            level[b] += 1
            created += 1
        elif kind == "enter":
            if where.get(e, _MISSING) is not None:
                fail("enter without a preceding exit", r)
            where[e] = b
            level[b] += 1
        elif kind == "exit":
            if where.get(e) != b:
                fail(f"exit from {b}, but entity is not in it", r)
            nxt = rs[i + 1] if i + 1 < len(rs) else None
            if nxt is None or nxt[4] != e or nxt[3] not in ("enter", "drop"):
                fail("exit not immediately followed by enter or drop", r)
            where[e] = None
            level[b] -= 1
        elif kind == "batch":
            if where.get(e) != b:
                fail(f"batch in {b}, but entity is not in it", r)
            into = json.loads(data)["into"]
            where[e] = ("batch", into)
            inside[into] += 1
            level[b] -= 1
        elif kind == "unbatch":
            frm = json.loads(data)["from"]
            if where.get(e) != ("batch", frm) or where.get(frm) != b:
                fail(f"unbatch in {b} of an entity that is not a member of a batch there", r)
            where[e] = b
            inside[frm] -= 1
            level[b] += 1
        elif kind == "destroy":
            if where.get(e) != b:
                fail(f"destroy in {b}, but entity is not in it", r)
            del where[e]
            ended.add(e)
            level[b] -= 1
            destroyed += 1
        elif kind == "drop":
            if where.get(e, _MISSING) is not None:
                fail("drop of an entity that did not just exit", r)
            del where[e]
            ended.add(e)
            dropped += 1
        elif kind == "seize":
            if key in holder:
                fail("seized a unit that is already held", r)
            if key in failed:
                fail("seized a failed unit", r)
            holder[key] = e
            holding[e] += 1
        elif kind in ("release", "preempt"):
            if holder.get(key, _MISSING) != e:
                fail(f"{kind} by an entity that does not hold the unit", r)
            if kind == "release":
                del holder[key]
                holding[e] -= 1
        elif kind == "fail":
            if key in holder:
                fail("failed a unit that is held", r)
            if key in failed:
                fail("failed a unit that is already failed", r)
            failed.add(key)
        elif kind == "gate":
            if b not in gates:
                fail(f"gate event for {b}, which is not a Hold", r)
        elif kind == "var":
            d = json.loads(data) if data else {}
            if d.get("name") not in names or "value" not in d or e is not None or b is not None:
                fail("var row must name a declared var, carry a value, and have no entity or block", r)
        elif kind == "repair":
            if key not in failed:
                fail("repaired a unit that is not failed", r)
            failed.discard(key)
        elif kind == "attr" and b is None and (e in agents or e in ended):
            if agent_charts.get(e):  # an agent's variable or statechart
                _check_states(fail, r, json.loads(data), agent_charts[e])
        elif kind in ("block", "unblock", "attr"):
            batched_attr = kind == "attr" and b is None and isinstance(where.get(e), tuple)
            if e not in ended and where.get(e) != b and not batched_attr:
                fail(f"{kind} for an entity not in {b}", r)
        if kind in ("destroy", "drop") and holding[e]:
            fail(f"{kind} of an entity still holding units", r)
        if kind in ("destroy", "drop") and inside[e]:
            fail(f"{kind} of a batch entity with members inside", r)
        if b is not None and kind in ("create", "enter", "exit", "destroy", "unbatch"):
            if level[b] < 0:
                fail(f"{b} contents went negative", r)
            if level[b] > cap.get(b, math.inf):
                fail(f"{b} over capacity", r)
    batched = sum(isinstance(w, tuple) for w in where.values())
    if created != destroyed + dropped + len(where) + len(agents):
        raise InvariantError(f"rep {rep}: conservation broken: created {created} != destroyed {destroyed}"
                             f" + dropped {dropped} + in system {len(where)} ({batched} inside batches)"
                             f" + live agents {len(agents)}")
    if sum(level.values()) != len(where) - batched:
        raise InvariantError(f"rep {rep}: block contents {sum(level.values())} != entities in blocks"
                             f" {len(where) - batched}")
