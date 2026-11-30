import pytest

from vz.core.trace import Recorder
from vz.invariants import InvariantError, check

GRAPH = {"blocks": [{"id": "a", "capacity": None}], "connections": [],
         "pools": [{"id": "p", "size": 1}]}


def table(rows):
    rec = Recorder()
    for i, (t, kind, e, b, res, unit) in enumerate(rows):
        rec.add(0, i, t, kind, e, b, None, res, unit, None)
    return rec.table({"until": 10, "warmup": 0.0, "replications": 1, "graph": GRAPH})


C0 = (1, "create", 0, "a", None, None)
C1 = (1, "create", 1, "a", None, None)
S0 = (1, "seize", 0, "a", "p", 0)


def test_good_resource_trace():
    check(table([C0, S0, (2, "release", 0, "a", "p", 0), (3, "fail", None, None, "p", 0),
                 (4, "repair", None, None, "p", 0)]))


@pytest.mark.parametrize("rows, msg", [
    ([C0, C1, S0, (1, "seize", 1, "a", "p", 0)], "already held"),
    ([C0, C1, S0, (2, "release", 1, "a", "p", 0)], "does not hold"),
    ([C0, S0, (2, "fail", None, None, "p", 0)], "held"),
    ([(2, "repair", None, None, "p", 0)], "not failed"),
    ([C0, (2, "fail", None, None, "p", 0), (2, "seize", 0, "a", "p", 0)], "failed unit"),
    ([C0, (1, "seize", 0, "a", "p", 3)], "no unit"),
    ([C0, S0, (2, "destroy", 0, "a", None, None)], "holding"),
])
def test_resource_violations(rows, msg):
    with pytest.raises(InvariantError, match=msg):
        check(table(rows))
