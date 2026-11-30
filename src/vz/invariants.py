"""Trace invariants. Every trace a test produces is checked against these."""
import math
from collections import defaultdict

from vz.core.trace import meta, rows

_MISSING = object()


class InvariantError(AssertionError):
    pass


def check(table) -> None:
    m = meta(table)
    cap = {b["id"]: b.get("capacity") or math.inf for b in m["graph"]["blocks"]}
    by_rep = defaultdict(list)
    for r in rows(table):
        by_rep[r[0]].append(r)
    for rep, rs in by_rep.items():
        _check_rep(rep, rs, cap)


def _check_rep(rep, rs, cap):
    def fail(msg, r):
        raise InvariantError(f"rep {rep}: {msg} at {r}")

    where = {}  # entity -> block id it is in; None between exit and enter/drop
    ended = set()
    level = defaultdict(int)
    created = destroyed = dropped = 0
    last_t = -math.inf
    for i, r in enumerate(rs):
        _, seq, t, kind, e, b = r[:6]
        if seq != i:
            fail(f"seq {seq} != expected {i}", r)
        if t < last_t:
            fail("time went backwards", r)
        last_t = t
        if kind == "create":
            if e in where or e in ended:
                fail("entity created twice", r)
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
        elif kind in ("block", "unblock", "attr"):
            if e not in ended and where.get(e) != b:
                fail(f"{kind} for an entity not in {b}", r)
        if b is not None and kind in ("create", "enter", "exit", "destroy"):
            if level[b] < 0:
                fail(f"{b} contents went negative", r)
            if level[b] > cap.get(b, math.inf):
                fail(f"{b} over capacity", r)
    if created != destroyed + dropped + len(where):
        raise InvariantError(f"rep {rep}: conservation broken: created {created} != destroyed {destroyed}"
                             f" + dropped {dropped} + in system {len(where)}")
    if sum(level.values()) != len(where):
        raise InvariantError(f"rep {rep}: block contents {sum(level.values())} != entities in system {len(where)}")
