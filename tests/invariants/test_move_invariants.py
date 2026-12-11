import json

import pytest

from vz.core.trace import Recorder
from vz.invariants import InvariantError, check

SPACE = {"unit": "m", "speed": 1, "places": [{"id": p, "kind": "point", "x": i, "y": 0} for i, p in enumerate("abcd")],
         "paths": [{"id": "p1", "from": "a", "to": "b"}, {"id": "p2", "from": "b", "to": "c"}, {"id": "p3", "from": "c", "to": "d"}]}
WALK = {"from": "a", "to": "c", "paths": ["p1", "p2"], "length": 2.0, "time": 2.0}


def table(rows, space=SPACE):
    rec = Recorder()
    for i, (t, kind, e, b, *data) in enumerate(rows):
        rec.add(0, i, t, kind, e, b, None, None, None, data[0] if data else None)
    graph = {"blocks": [{"id": "src", "type": "Source"}, {"id": "walk", "type": "Move"}, {"id": "sink", "type": "Sink"}],
             "connections": [], **({"space": space} if space else {})}
    return rec.table({"until": 10, "warmup": 0.0, "replications": 1, "graph": graph})


def trip(move_rows):
    return [(1, "create", 0, "src"), (1, "exit", 0, "src"), (1, "enter", 0, "walk"), *move_rows,
            (3, "exit", 0, "walk"), (3, "enter", 0, "sink"), (3, "destroy", 0, "sink")]


def test_a_good_walk_passes():
    check(table(trip([(1, "move", 0, "walk", WALK)])))
    check(table(trip([(1, "move", 0, "walk", {**WALK, "from": {"path": "p1", "at": 0.5}})])))
    check(table(trip([(1, "move", 0, "walk", {**WALK, "paths": [], "from": {"x": 1.0, "y": 2.0}})])))
    check(table(trip([(1, "move", 0, "walk", {**WALK, "time": 0.0, "length": 0.0, "paths": [], "to": "a"})])))


@pytest.mark.parametrize("rows, msg", [
    ([(1, "create", 0, "src"), (1, "move", 0, "src", WALK)], "not a Move"),
    (trip([(1, "move", 1, "walk", WALK)]), "not in walk"),
    (trip([(1, "move", 0, "walk", WALK), (2, "move", 0, "walk", WALK)]), "twice in one visit"),
    (trip([(1, "move", 0, "walk", {**WALK, "time": -1.0})]), "time"),
    (trip([(1, "move", 0, "walk", {**WALK, "length": "far"})]), "length"),
    (trip([(1, "move", 0, "walk", {**WALK, "length": True})]), "length"),
    (trip([(1, "move", 0, "walk", {**WALK, "paths": ["p1", "p9"]})]), "no path 'p9'"),
    (trip([(1, "move", 0, "walk", {**WALK, "to": "z"})]), "no place 'z'"),
    (trip([(1, "move", 0, "walk", {**WALK, "paths": ["p1", "p3"]})]), "share no place"),
    (trip([(1, "move", 0, "walk")]), "move row needs"),
    (trip([(1, "move", 0, "walk", {"to": "c"})]), "move row needs"),
])
def test_violations_are_caught(rows, msg):
    with pytest.raises(InvariantError, match=msg):
        check(table(rows))


def test_a_move_row_needs_a_space_in_the_header():
    with pytest.raises(InvariantError, match="no space"):
        check(table(trip([(1, "move", 0, "walk", WALK)]), space=None))


def test_a_second_visit_may_move_again():
    rows = [(1, "create", 0, "src"), (1, "exit", 0, "src"), (1, "enter", 0, "walk"), (1, "move", 0, "walk", WALK),
            (3, "exit", 0, "walk"), (3, "enter", 0, "walk"), (3, "move", 0, "walk", WALK)]
    check(table(rows))
