import pytest

from helpers import events
from vz import Model
from vz.blocks import Delay, Service, Sink, Source
from vz.resources import ResourcePool

# Hand-computed: 0 is served 1..2. At 2, 1 arrives first, then 0's units are released as d
# accepts it (release before exit), so 1 is granted at once and served 2..3. It is then blocked
# on d and keeps the unit until d frees up at 12: release, exit, enter back to back.
EXPECTED = [
    (0, 0.0, "capacity", None, None, None, "p", None, '{"capacity": 1}'),
    (1, 1.0, "create", 0, "src", None, None, None, '{"attrs": {}, "type": "Entity"}'),
    (2, 1.0, "exit", 0, "src", "out", None, None, None),
    (3, 1.0, "enter", 0, "svc", "inp", None, None, None),
    (4, 1.0, "seize", 0, "svc", None, "p", 0, None),
    (5, 2.0, "create", 1, "src", None, None, None, '{"attrs": {}, "type": "Entity"}'),
    (6, 2.0, "exit", 1, "src", "out", None, None, None),
    (7, 2.0, "enter", 1, "svc", "inp", None, None, None),
    (8, 2.0, "release", 0, "svc", None, "p", 0, None),
    (9, 2.0, "seize", 1, "svc", None, "p", 0, None),
    (10, 2.0, "exit", 0, "svc", "out", None, None, None),
    (11, 2.0, "enter", 0, "d", "inp", None, None, None),
    (12, 3.0, "block", 1, "svc", "out", None, None, '{"to": "d"}'),
    (13, 12.0, "exit", 0, "d", "out", None, None, None),
    (14, 12.0, "enter", 0, "sink", "inp", None, None, None),
    (15, 12.0, "destroy", 0, "sink", None, None, None, None),
    (16, 12.0, "unblock", 1, "svc", "out", None, None, '{"to": "d"}'),
    (17, 12.0, "release", 1, "svc", None, "p", 0, None),
    (18, 12.0, "exit", 1, "svc", "out", None, None, None),
    (19, 12.0, "enter", 1, "d", "inp", None, None, None),
    (20, 22.0, "exit", 1, "d", "out", None, None, None),
    (21, 22.0, "enter", 1, "sink", "inp", None, None, None),
    (22, 22.0, "destroy", 1, "sink", None, None, None, None),
]


def test_after_send_golden_trace():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    src = m.add(Source("src", 1.0, limit=2))
    svc = m.add(Service("svc", p, 1.0, release="after_send"))
    d = m.add(Delay("d", 10.0, capacity=1))
    k = m.add(Sink("sink"))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, d.inp)
    m.connect(d.out, k.inp)
    r = m.run(until=30)
    assert events(r, ("seq", "t", "kind", "entity", "block", "port", "resource", "unit", "data")) == EXPECTED
    assert r.stats[("pool", "p", "mean_busy")].mean == pytest.approx(11.0 / 30)  # 1..12, blocked time included
