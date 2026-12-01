"""Release on its own: release all, a pool, or a list of pools; nothing held; hand-over to a
waiting request at the same instant; row order; blocking after release; params, reset."""
import pytest

from helpers import chain, rows
from vz import Model, SimError
from vz.blocks import Delay, Release, Seize, Sink, Source
from vz.resources import ResourcePool


def two_pools(release_spec, n=1):
    m = Model()
    a, b = m.add(ResourcePool("a", 1)), m.add(ResourcePool("b", 1))
    rel = Release("rel", release_spec(a, b))
    chain(m, Source("src", 1.0, limit=n), Seize("sz", [a, b]), Delay("d", 2.0), rel, Delay("d2", 3.0),
          Release("rest"), Sink("k"))
    return m


def released(r):
    return [(t, blk, res) for t, k, e, blk, res in rows(r, ("release",), cols=("t", "kind", "entity", "block", "resource"))]


def test_release_all_by_default():
    assert released(two_pools(lambda a, b: None).run(until=20)) == [(3.0, "rel", "a"), (3.0, "rel", "b")]


def test_release_one_pool_or_a_list():
    assert released(two_pools(lambda a, b: a).run(until=20)) == [(3.0, "rel", "a"), (6.0, "rest", "b")]
    assert released(two_pools(lambda a, b: [b]).run(until=20)) == [(3.0, "rel", "b"), (6.0, "rest", "a")]
    assert released(two_pools(lambda a, b: (a, b)).run(until=20)) == [(3.0, "rel", "a"), (3.0, "rel", "b")]


def test_release_with_nothing_held_passes_through():
    m = Model()
    chain(m, Source("src", 1.0, limit=1), Release("rel"), Sink("k"))
    r = m.run(until=5)
    assert not rows(r, ("release",))
    assert (1.0, "exit", 0, "rel", "out", None) in rows(r)


def test_release_rows_come_before_exit_and_hand_over_at_the_same_instant():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("src", 1.0, limit=2), Seize("sz", p), Delay("d", 2.0), Release("rel"), Sink("k"))
    r = m.run(until=20)
    at3 = [(k, e, b) for t, k, e, b, *_ in rows(r) if t == 3.0]
    assert at3.index(("release", 0, "rel")) < at3.index(("seize", 1, "sz")) < at3.index(("exit", 0, "rel"))


def test_units_are_free_while_the_entity_is_blocked_after_release():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("src", 1.0, limit=2), Seize("sz", p), Release("rel"), Delay("d", 10.0, capacity=1), Sink("k"))
    r = m.run(until=30)
    seizes = [t for t, *_ in rows(r, ("seize",))]
    assert seizes == [1.0, 2.0]  # entity 0 released the unit at 1.0, so entity 1 gets it at once
    assert (2.0, "block", 1, "rel", "out", '{"to": "d"}') in rows(r)


def test_release_of_a_unit_not_held_raises():
    from vz.blocks import Custom
    m = Model()
    p = m.add(ResourcePool("p", 1))

    def bad(block, e, port):
        block.release(e, [p.units[0]])
        yield block.send(e)

    chain(m, Source("src", 1.0, limit=1), Custom("c", bad), Sink("k"))
    with pytest.raises(SimError, match="which it does not hold"):
        m.run(until=5)


def test_params_and_replication_reset():
    r = two_pools(lambda a, b: [a]).run(until=20, replications=2)
    rel = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "rel")
    rest = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "rest")
    assert (rel["resources"], rest["resources"]) == (["a"], None)
    assert rows(r, rep=0) == rows(r, rep=1)
