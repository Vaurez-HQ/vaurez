"""Invariants for agents: an entity created with no block (agent layer, stage 1)."""
import json

import pytest

from vz.core.trace import Recorder
from vz.invariants import InvariantError, check

SPACE = {"places": [{"id": "a", "kind": "point", "x": 0, "y": 0}, {"id": "b", "kind": "point", "x": 6, "y": 8}],
         "paths": [{"id": "p1", "from": "a", "to": "b"}]}
MAKE = (0.0, "create", 0, {"type": "W", "attrs": {}, "population": "ws", "at": "a"})


def walk(frm, to, time=5.0, paths=()):
    return {"from": frm, "to": to, "paths": list(paths), "length": 10.0, "time": time}


def table(rows, pops=("ws",)):
    rec = Recorder()
    for i, (t, kind, e, data) in enumerate(rows):
        rec.add(0, i, t, kind, e, None, None, None, None, data)
    graph = {"blocks": [], "connections": [], "space": SPACE, "populations": [{"name": p, "agent": "W"} for p in pops]}
    return rec.table({"until": 10, "warmup": 0.0, "replications": 1, "graph": graph})


def test_a_good_agent_life_passes():
    check(table([MAKE, (0.0, "attr", 0, {"n": 1}), (0.0, "move", 0, walk("a", "b", paths=["p1"])),
                 (5.5, "move", 0, walk("b", {"x": 1, "y": 2})), (6.0, "move", 0, walk({"x": 1, "y": 2}, "a")),
                 (9.0, "destroy", 0, None)]))


def test_a_live_agent_at_the_end_conserves():
    check(table([MAKE]))


@pytest.mark.parametrize("rows, msg", [
    ([(0.0, "create", 0, {"type": "W", "attrs": {}, "population": "nope"})], "not a population"),
    ([(0.0, "create", 0, {"type": "W", "attrs": {}})], "not a population"),
    ([MAKE, MAKE], "twice"),
    ([(1.0, "destroy", 0, None)], "not a live agent"),
    ([(1.0, "move", 0, walk("a", "b"))], "not a live agent"),
    ([MAKE, (1.0, "move", 0, walk("a", "zz"))], "not a location"),
    ([MAKE, (1.0, "move", 0, walk("a", "b", paths=["p9"]))], "no path"),
    ([MAKE, (1.0, "move", 0, {"from": "a", "to": "b"})], "needs from"),
    ([MAKE, (0.0, "move", 0, walk("a", "b")), (6.0, "move", 0, walk("a", "b"))], "last one ended at 'b'"),
])
def test_agent_violations_are_caught(rows, msg):
    with pytest.raises(InvariantError, match=msg):
        check(table(rows))


def test_a_replaced_walk_may_start_anywhere_on_the_way():
    check(table([MAKE, (0.0, "move", 0, walk("a", "b")), (2.0, "move", 0, walk({"x": 2, "y": 3}, "a"))]))
