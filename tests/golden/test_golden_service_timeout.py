from helpers import at, events, rows
from vz import Model
from vz.blocks import Release, Seize, Service, Sink, Source, Wait
from vz.resources import ResourcePool

# Hand-computed: 0 holds the unit 1..6. 1 waits from 2 with patience 3 and leaves at 5.
# 2 waits from 3 and its patience ends at 6, the instant 0 releases: the grant wins.
EXPECTED = [
    (0, 0.0, "capacity", None, None, None, "p", None, '{"capacity": 1}'),
    (1, 1.0, "create", 0, "src", None, None, None, '{"attrs": {}, "type": "Entity"}'),
    (2, 1.0, "exit", 0, "src", "out", None, None, None),
    (3, 1.0, "enter", 0, "svc", "inp", None, None, None),
    (4, 1.0, "seize", 0, "svc", None, "p", 0, None),
    (5, 2.0, "create", 1, "src", None, None, None, '{"attrs": {}, "type": "Entity"}'),
    (6, 2.0, "exit", 1, "src", "out", None, None, None),
    (7, 2.0, "enter", 1, "svc", "inp", None, None, None),
    (8, 3.0, "create", 2, "src", None, None, None, '{"attrs": {}, "type": "Entity"}'),
    (9, 3.0, "exit", 2, "src", "out", None, None, None),
    (10, 3.0, "enter", 2, "svc", "inp", None, None, None),
    (11, 5.0, "exit", 1, "svc", "timeout_out", None, None, '{"reason": "timeout"}'),
    (12, 5.0, "enter", 1, "gone", "inp", None, None, None),
    (13, 5.0, "destroy", 1, "gone", None, None, None, '{"lost": true}'),
    (14, 6.0, "release", 0, "svc", None, "p", 0, None),
    (15, 6.0, "seize", 2, "svc", None, "p", 0, None),
    (16, 6.0, "exit", 0, "svc", "out", None, None, None),
    (17, 6.0, "enter", 0, "sink", "inp", None, None, None),
    (18, 6.0, "destroy", 0, "sink", None, None, None, None),
    (19, 11.0, "release", 2, "svc", None, "p", 0, None),
    (20, 11.0, "exit", 2, "svc", "out", None, None, None),
    (21, 11.0, "enter", 2, "sink", "inp", None, None, None),
    (22, 11.0, "destroy", 2, "sink", None, None, None, None),
]


def test_service_timeout_golden_trace():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    src = m.add(Source("src", 1.0, limit=3))
    svc = m.add(Service("svc", p, 5.0, timeout=3.0))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, m.add(Sink("sink")).inp)
    m.connect(svc.timeout_out, m.add(Sink("gone", lost=True)).inp)
    cols = ("seq", "t", "kind", "entity", "block", "port", "resource", "unit", "data")
    assert events(m.run(until=12), cols) == EXPECTED


def test_the_grant_wins_even_when_the_patience_timer_was_scheduled_first():
    # The waiter's timer (set at t=1) is due at 6 before the release (set at 3, due at 6) in event order.
    m = Model()
    p = m.add(ResourcePool("p", 1))
    holder, waiter = m.add(Source("holder", 0.5, limit=1)), m.add(Source("waiter", 1.0, limit=1))
    hold, w = m.add(Seize("hold", p)), m.add(Wait("w"))
    svc = m.add(Service("svc", p, 1.0, timeout=5.0))
    rel = m.add(Release("rel"))
    m.connect(holder.out, hold.inp)
    m.connect(hold.out, w.inp)
    m.connect(w.out, rel.inp)
    m.connect(rel.out, m.add(Sink("k0")).inp)
    m.connect(waiter.out, svc.inp)
    m.connect(svc.out, m.add(Sink("k1")).inp)
    m.connect(svc.timeout_out, m.add(Sink("gone")).inp)
    at(m, 3.0, lambda: m.env.process(_free_later(m, w)))
    r = m.run(until=20)
    assert (6.0, "seize", 1, "svc", None, None) in rows(r)
    assert not [x for x in rows(r) if x[3] == "gone"]


def _free_later(m, w):
    yield m.env.timeout(3.0)
    w.free_all()
