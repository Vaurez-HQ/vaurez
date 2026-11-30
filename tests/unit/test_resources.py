import pytest

from helpers import events
from vz import Model, SimError
from vz.blocks import Delay, Release, Seize, SelectOutput, Sink, Source
from vz.resources import ResourcePool


def res_events(result, kinds=("seize", "release")):
    return [(t, k, e, b, r, u) for (t, k, e, b, r, u) in
            events(result, ("t", "kind", "entity", "block", "resource", "unit")) if k in kinds]


def chain(m, *blocks):
    for a, b in zip(blocks, blocks[1:]):
        m.connect(a.out, b.inp)


def test_seize_release_golden():
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    src = m.add(Source("src", 1.0, limit=3))
    sz = m.add(Seize("seize", pool))
    d = m.add(Delay("d", 2.5))
    rel = m.add(Release("release"))
    k = m.add(Sink("sink"))
    chain(m, src, sz, d, rel, k)
    assert res_events(m.run(until=10)) == [
        (1.0, "seize", 0, "seize", "pool", 0),
        (3.5, "release", 0, "release", "pool", 0),
        (3.5, "seize", 1, "seize", "pool", 0),
        (6.0, "release", 1, "release", "pool", 0),
        (6.0, "seize", 2, "seize", "pool", 0),
        (8.5, "release", 2, "release", "pool", 0),
    ]


def test_capacity_recorded_at_start():
    m = Model()
    m.add(ResourcePool("pool", 2))
    r = m.run(until=1)
    assert events(r, ("t", "kind", "resource", "data")) == [(0.0, "capacity", "pool", '{"capacity": 2}')]


def holder_and_requester(m, request_spec=None, alternatives=None, hold_pool=None):
    """X (t=0.5) holds `hold_pool` for 5; Y (t=1) requests `request_spec` or `alternatives`."""
    sx = m.add(Source("srcX", 0.5, limit=1))
    hx = m.add(Seize("holdX", hold_pool))
    dx = m.add(Delay("dx", 5.0))
    rx = m.add(Release("relX"))
    kx = m.add(Sink("sinkX"))
    chain(m, sx, hx, dx, rx, kx)
    sy = m.add(Source("srcY", 1.0, limit=1))
    hy = m.add(Seize("holdY", request_spec, alternatives=alternatives))
    ry = m.add(Release("relY"))
    ky = m.add(Sink("sinkY"))
    chain(m, sy, hy, ry, ky)


def test_multi_type_request_is_atomic():
    m = Model()
    a = m.add(ResourcePool("a", 1))
    b = m.add(ResourcePool("b", 2))
    holder_and_requester(m, {a: 1, b: 2}, hold_pool=b)
    seizes_y = [(t, r) for (t, k, e, blk, r, u) in res_events(m.run(until=10), ("seize",)) if blk == "holdY"]
    assert seizes_y == [(5.5, "a"), (5.5, "b"), (5.5, "b")]


def test_alternatives_pick_first_satisfiable():
    m = Model()
    a = m.add(ResourcePool("a", 1))
    b = m.add(ResourcePool("b", 1))
    holder_and_requester(m, alternatives=[a, b], hold_pool=a)
    seizes_y = [(t, r) for (t, k, e, blk, r, u) in res_events(m.run(until=10), ("seize",)) if blk == "holdY"]
    assert seizes_y == [(1.0, "b")]


def test_priority_callable_orders_waiting_requests():
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    src = m.add(Source("src", 1.0, limit=3))
    sz = m.add(Seize("seize", pool, priority=lambda e: e.id))
    d = m.add(Delay("d", 10.0))
    rel = m.add(Release("release"))
    k = m.add(Sink("sink"))
    chain(m, src, sz, d, rel, k)
    order = [e for (t, kind, e, *_) in res_events(m.run(until=50), ("seize",))]
    assert order == [0, 2, 1]


def test_small_request_bypasses_blocked_big_one():
    m = Model()
    pool = m.add(ResourcePool("pool", 2))
    src = m.add(Source("src", 1.0, limit=3))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: 1 if e.id == 1 else 0, n=2))
    one = m.add(Seize("one", pool))
    two = m.add(Seize("two", {pool: 2}))
    d = m.add(Delay("d", 10.0))
    rel = m.add(Release("release"))
    k = m.add(Sink("sink"))
    m.connect(src.out, sel.inp)
    m.connect(sel.outs[0], one.inp)
    m.connect(sel.outs[1], two.inp)
    m.connect(one.out, d.inp)
    m.connect(two.out, d.inp)
    chain(m, d, rel, k)
    seizes = {e: t for (t, kind, e, *_) in res_events(m.run(until=50), ("seize",))}
    assert seizes[2] == 3.0 and seizes[1] == 13.0


def test_release_subset():
    m = Model()
    a = m.add(ResourcePool("a", 1))
    b = m.add(ResourcePool("b", 1))
    src = m.add(Source("src", 1.0, limit=1))
    sz = m.add(Seize("seize", [a, b]))
    ra = m.add(Release("ra", a))
    d = m.add(Delay("d", 1.0))
    rb = m.add(Release("rb"))
    k = m.add(Sink("sink"))
    chain(m, src, sz, ra, d, rb, k)
    rels = [(t, blk, r) for (t, kind, e, blk, r, u) in res_events(m.run(until=10), ("release",))]
    assert rels == [(1.0, "ra", "a"), (2.0, "rb", "b")]


def test_sink_with_held_units_is_a_leak():
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    src = m.add(Source("src", 1.0, limit=1))
    sz = m.add(Seize("seize", pool))
    k = m.add(Sink("sink"))
    chain(m, src, sz, k)
    with pytest.raises(SimError, match="still holding"):
        m.run(until=5)


def test_pool_must_be_added():
    m = Model()
    stray = ResourcePool("stray", 1)
    src = m.add(Source("src", 1.0))
    sz = m.add(Seize("seize", stray))
    rel = m.add(Release("rel"))
    k = m.add(Sink("sink"))
    chain(m, src, sz, rel, k)
    with pytest.raises(SimError, match="not added"):
        m.run(until=5)


def test_request_spec_validation():
    pool = ResourcePool("p", 1)
    with pytest.raises(ValueError):
        Seize("s")
    with pytest.raises(ValueError):
        Seize("s", pool, alternatives=[pool])
    with pytest.raises(ValueError):
        Seize("s", {pool: 0})
    with pytest.raises(TypeError):
        Seize("s", "pool")
    with pytest.raises(ValueError):
        ResourcePool("p", 0)


def test_ids_unique_across_blocks_and_pools():
    m = Model()
    m.add(ResourcePool("x", 1))
    with pytest.raises(ValueError):
        m.add(Sink("x"))
