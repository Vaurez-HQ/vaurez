import pytest

from helpers import golden_model
from vz.core.trace import Recorder
from vz.invariants import InvariantError, check


def table(rows, caps=(("a", None), ("b", 1))):
    rec = Recorder()
    for i, (t, kind, e, b) in enumerate(rows):
        rec.add(0, i, t, kind, e, b, None, None, None, None)
    graph = {"blocks": [{"id": bid, "capacity": cap} for bid, cap in caps], "connections": []}
    return rec.table({"until": 10, "warmup": 0.0, "replications": 1, "graph": graph})


GOOD = [(1, "create", 0, "a"), (1, "exit", 0, "a"), (1, "enter", 0, "b"), (2, "destroy", 0, "b")]


def test_good_trace_passes():
    check(table(GOOD))


def test_real_trace_passes():
    check(golden_model().run(until=10).trace)


@pytest.mark.parametrize("rows, msg", [
    ([(2, "create", 0, "a"), (1, "create", 1, "a")], "backwards"),
    ([(1, "enter", 0, "b")], "enter without"),
    ([(1, "create", 0, "a"), (1, "exit", 0, "a")], "immediately followed"),
    ([(1, "create", 0, "a"), (1, "exit", 0, "b")], "not in"),
    ([(1, "create", 0, "b"), (1, "create", 1, "b")], "capacity"),
    ([(1, "create", 0, "a"), (1, "create", 0, "a")], "twice"),
    ([(1, "create", 0, "a"), (1, "attr", 0, "b")], "attr"),
])
def test_violations_are_caught(rows, msg):
    with pytest.raises(InvariantError, match=msg):
        check(table(rows))


def test_seq_gap_is_caught():
    rec = Recorder()
    rec.add(0, 0, 1.0, "create", 0, "a", None, None, None, None)
    rec.add(0, 2, 1.0, "create", 1, "a", None, None, None, None)
    t = rec.table({"until": 10, "warmup": 0.0, "replications": 1,
                   "graph": {"blocks": [{"id": "a", "capacity": None}], "connections": []}})
    with pytest.raises(InvariantError, match="seq"):
        check(t)


@pytest.mark.parametrize("data, e, b, ok", [
    ({"name": "x", "value": 1}, None, None, True),
    ({"name": "y", "value": 1}, None, None, False),
    ({"name": "x"}, None, None, False),
    ({"name": "x", "value": 1}, 0, None, False),
    ({"name": "x", "value": 1}, None, "a", False),
    (None, None, None, False),
])
def test_var_rows(data, e, b, ok):
    rec = Recorder()
    rec.add(0, 0, 0.0, "var", e, b, None, None, None, data)
    graph = {"blocks": [{"id": "a", "capacity": None}], "connections": [], "vars": [{"name": "x", "initial": 0}]}
    tbl = rec.table({"until": 10, "warmup": 0.0, "replications": 1, "graph": graph})
    if ok:
        check(tbl)
    else:
        with pytest.raises(InvariantError, match="var row"):
            check(tbl)
