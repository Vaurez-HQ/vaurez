import pytest

from helpers import at, events
from vz import Model, SimError
from vz.blocks import Delay, Queue, Release, Seize, Service, Sink, Source
from vz.resources import ResourcePool


def chain(m, *blocks):
    for a, b in zip(blocks, blocks[1:]):
        m.connect(a.out, b.inp)


def ev(r, who=None):
    rows = events(r, ("t", "kind", "entity", "block", "port", "data"))
    return [x for x in rows if who is None or x[2] == who]


def test_remove_from_delay_mid_timer():
    m = Model()
    src = m.add(Source("src", 1.0, limit=1))
    d = m.add(Delay("d", 5.0))
    chain(m, src, d, m.add(Sink("sink")))
    at(m, 3.0, lambda: d.remove(d.contents[0]))
    assert ev(m.run(until=10), 0)[-2:] == [
        (3.0, "exit", 0, "d", None, None),
        (3.0, "drop", 0, "d", None, '{"reason": "removed"}'),
    ]


def test_remove_blocked_entity_from_source_resumes_arrivals():
    m = Model()
    src = m.add(Source("src", 1.0, limit=3))
    d = m.add(Delay("d", 10.0, capacity=1))
    chain(m, src, d, m.add(Sink("sink")))
    at(m, 2.5, lambda: src.remove(src.contents[0]))
    r = ev(m.run(until=5))
    assert r[4:] == [
        (2.0, "block", 1, "src", "out", '{"to": "d"}'),
        (2.5, "unblock", 1, "src", "out", '{"to": "d", "withdrawn": true}'),
        (2.5, "exit", 1, "src", None, None),
        (2.5, "drop", 1, "src", None, '{"reason": "removed"}'),
        (3.5, "create", 2, "src", None, '{"attrs": {}, "type": "Entity"}'),
        (3.5, "block", 2, "src", "out", '{"to": "d"}'),
    ]


def test_remove_picked_head_from_queue_offers_next():
    m = Model()
    src = m.add(Source("src", 1.0, limit=3))
    q = m.add(Queue("q"))
    d = m.add(Delay("d", 10.0, capacity=1))
    chain(m, src, q, d, m.add(Sink("sink")))
    at(m, 4.0, lambda: q.remove(q.contents[0]))
    r = [x for x in ev(m.run(until=5)) if x[0] == 4.0]
    assert r == [
        (4.0, "unblock", 1, "q", "out", '{"to": "d", "withdrawn": true}'),
        (4.0, "exit", 1, "q", None, None),
        (4.0, "drop", 1, "q", None, '{"reason": "removed"}'),
        (4.0, "block", 2, "q", "out", '{"to": "d"}'),
    ]


def test_remove_from_service_releases_units():
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    src = m.add(Source("src", 1.0, limit=2))
    s = m.add(Service("svc", pool, 5.0))
    chain(m, src, s, m.add(Sink("sink")))
    at(m, 2.5, lambda: s.remove(s.contents[0]))
    r = [x[:4] for x in ev(m.run(until=10)) if x[0] == 2.5]
    assert r == [(2.5, "release", 0, "svc"), (2.5, "seize", 1, "svc"), (2.5, "exit", 0, "svc"), (2.5, "drop", 0, "svc")]


def test_remove_from_seize_while_waiting_cancels_request():
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    src = m.add(Source("src", 1.0, limit=2))
    sz = m.add(Seize("seize", pool))
    chain(m, src, sz, m.add(Delay("d", 3.0)), m.add(Release("rel")), m.add(Sink("sink")))
    at(m, 2.5, lambda: sz.remove(sz.contents[0]))
    r = m.run(until=10)
    assert [x[:3] for x in ev(r) if x[1] in ("seize", "drop")] == [(1.0, "seize", 0), (2.5, "drop", 1)]
    assert m._dispatch.pending == []


def test_move_to_other_port_is_jockeying():
    m = Model()
    src = m.add(Source("src", 1.0, limit=1))
    a = m.add(Delay("a", 5.0))
    b = m.add(Delay("b", 1.0))
    k = m.add(Sink("sink"))
    chain(m, src, a, k)
    m.connect(b.out, k.inp)
    at(m, 2.0, lambda: a.remove(a.contents[0], to=b.inp))
    assert ev(m.run(until=10), 0)[3:] == [
        (2.0, "exit", 0, "a", None, None),
        (2.0, "enter", 0, "b", "inp", None),
        (3.0, "exit", 0, "b", "out", None),
        (3.0, "enter", 0, "sink", "inp", None),
        (3.0, "destroy", 0, "sink", None, None),
    ]


def test_move_to_full_blocking_target_raises():
    m = Model()
    src = m.add(Source("src", 1.0, limit=2))
    a = m.add(Delay("a", 5.0))
    b = m.add(Delay("b", 1.0))
    k = m.add(Sink("sink"))
    chain(m, src, a, k)
    m.connect(b.out, k.inp)
    b.accept = lambda e, blk: False
    at(m, 2.5, lambda: a.remove(a.contents[0], to=b.inp))
    with pytest.raises(SimError, match="block"):
        m.run(until=10)


def test_lost_while_holding_units_raises():
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    src = m.add(Source("src", 1.0, limit=1))
    d = m.add(Delay("d", 5.0))
    chain(m, src, m.add(Seize("seize", pool)), d, m.add(Release("rel")), m.add(Sink("sink")))
    at(m, 2.0, lambda: d.remove(d.contents[0]))
    with pytest.raises(SimError, match="holds"):
        m.run(until=10)


def test_remove_entity_not_in_block_raises():
    m = Model()
    src = m.add(Source("src", 1.0, limit=1))
    d = m.add(Delay("d", 5.0))
    chain(m, src, d, m.add(Sink("sink")))
    at(m, 2.0, lambda: src.remove(d.contents[0]))
    with pytest.raises(SimError, match="not in"):
        m.run(until=10)
