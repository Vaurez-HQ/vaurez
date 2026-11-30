"""Source, Sink, Delay on their own. Inherited capacity, on_full, accept, hooks, and remove() are
in test_block_base.py."""
import pytest

from helpers import chain, rows
from vz import Entity, Model, SimError, dist, traced
from vz.blocks import Delay, Seize, Sink, Source
from vz.resources import ResourcePool


class Part(Entity):
    color = traced("red")


def run(*blocks, until=20, reps=1, seed=0):
    m = Model(seed=seed)
    chain(m, *blocks)
    return m.run(until=until, replications=reps)


def creates(r, rep=0):
    return [(t, e) for t, k, e, *_ in rows(r, ("create",), rep=rep)]


# Source

def test_source_number_interarrival_and_limit():
    r = run(Source("s", 2.0, limit=3), Sink("k"))
    assert creates(r) == [(2.0, 0), (4.0, 1), (6.0, 2)]


def test_source_without_limit_runs_until_the_end():
    r = run(Source("s", 2.0), Sink("k"), until=9)
    assert [t for t, _ in creates(r)] == [2.0, 4.0, 6.0, 8.0]


def test_source_limit_zero_creates_nothing():
    assert creates(run(Source("s", 1.0, limit=0), Sink("k"))) == []


def test_source_zero_interarrival_creates_all_at_time_zero():
    assert creates(run(Source("s", 0.0, limit=3), Sink("k"))) == [(0.0, 0), (0.0, 1), (0.0, 2)]


def test_source_dist_interarrival_uses_the_model_rng():
    a = run(Source("s", dist.expo(1.0), limit=5), Sink("k"), seed=3)
    b = run(Source("s", dist.expo(1.0), limit=5), Sink("k"), seed=3)
    c = run(Source("s", dist.expo(1.0), limit=5), Sink("k"), seed=4)
    assert creates(a) == creates(b) != creates(c)


def test_source_callable_interarrival_gets_none_and_t_and_optionally_rng():
    seen = []
    run(Source("s", lambda e, t: (seen.append((e, t)), 1.0)[1], limit=2), Sink("k"))
    assert seen == [(None, 0.0), (None, 1.0)]
    seen = []
    run(Source("s", lambda e, t, rng: (seen.append(type(rng).__name__), 1.0)[1], limit=2), Sink("k"))
    assert seen == ["Random", "Random"]


def test_source_bad_interarrival_type_raises():
    with pytest.raises(TypeError, match="expected a number, Dist, or callable"):
        Source("s", "fast")


def test_source_entity_factory_forms():
    r = run(Source("s", 1.0, limit=1, entity=Part), Sink("k"))
    assert rows(r, ("create",)) == [(1.0, "create", 0, "s", None, '{"attrs": {"color": "red"}, "type": "Part"}')]
    r = run(Source("s", 1.0, limit=1, entity=lambda: Part(color="blue")), Sink("k"))
    assert '"blue"' in rows(r, ("create",))[0][5]
    r = run(Source("s", 1.0, limit=1, entity=lambda rng: Part(color=rng.choice(["green"]))), Sink("k"))
    assert '"green"' in rows(r, ("create",))[0][5]


def test_source_factory_must_return_an_entity():
    with pytest.raises(SimError, match="returned dict, not an Entity"):
        run(Source("s", 1.0, limit=1, entity=lambda: {}), Sink("k"))


def test_source_main_path_rows():
    r = run(Source("s", 1.0, limit=1), Sink("k"))
    assert rows(r) == [(1.0, "create", 0, "s", None, '{"attrs": {}, "type": "Entity"}'),
                       (1.0, "exit", 0, "s", "out", None), (1.0, "enter", 0, "k", "inp", None),
                       (1.0, "destroy", 0, "k", None, None)]


def test_source_blocked_pauses_its_clock():
    # Delay 3.0 capacity 1: entity 1 is created at 2, waits until 4; entity 2 is created 1.0 after that
    r = run(Source("s", 1.0, limit=3), Delay("d", 3.0, capacity=1), Sink("k"))
    assert creates(r) == [(1.0, 0), (2.0, 1), (5.0, 2)]


def test_source_entity_fields_set_by_the_model():
    got = []
    run(Source("s", 1.5, limit=1), Sink("k", on_enter=lambda e, b: got.append((e.id, e.created_at, e.held))))
    assert got == [(0, 1.5, [])]


def test_source_params():
    r = run(Source("s", 2.0, limit=3, entity=Part), Sink("k"))
    s = r.meta["graph"]["blocks"][0]
    assert (s["interarrival"], s["limit"], s["entity"].endswith("Part")) == (2.0, 3, True)


# Sink

def test_sink_destroys_and_counts():
    r = run(Source("s", 1.0, limit=2), Sink("k"))
    assert rows(r, ("destroy",)) == [(1.0, "destroy", 0, "k", None, None), (2.0, "destroy", 1, "k", None, None)]
    st = r.stats
    assert st[("system", "", "destroyed")].mean == 2 and st[("block", "k", "entries")].mean == 2


def test_sink_lost_counts_as_drop():
    r = run(Source("s", 1.0, limit=2), Sink("k", lost=True))
    assert rows(r, ("destroy",))[0][5] == '{"lost": true}'
    st = r.stats
    assert (st[("system", "", "dropped")].mean, st[("system", "", "destroyed")].mean) == (2, 0)
    assert r.meta["graph"]["blocks"][1]["lost"] is True


def test_sink_refuses_an_entity_holding_units():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("s", 1.0, limit=1), Seize("get", p), Sink("k"))
    with pytest.raises(SimError, match="still holding"):
        m.run(until=5)


def test_sink_refuses_a_batch_with_members():
    from vz.blocks import Batch
    with pytest.raises(SimError, match="unbatch first"):
        run(Source("s", 1.0, limit=2), Batch("b", 2), Sink("k"))


# Delay

def test_delay_number_holds_each_entity_in_parallel():
    r = run(Source("s", 1.0, limit=3), Delay("d", 5.0), Sink("k"))
    assert [t for t, *_ in rows(r, ("destroy",))] == [6.0, 7.0, 8.0]


def test_delay_zero_passes_at_the_same_time():
    r = run(Source("s", 1.0, limit=1), Delay("d", 0.0), Sink("k"))
    assert [(t, k, b) for t, k, e, b, *_ in rows(r)][1:] == [
        (1.0, "exit", "s"), (1.0, "enter", "d"), (1.0, "exit", "d"), (1.0, "enter", "k"), (1.0, "destroy", "k")]


def test_delay_callable_gets_the_entity_and_time():
    r = run(Source("s", 1.0, limit=2, entity=lambda: Part(color="x")),
            Delay("d", lambda e, t: 10.0 if e.id == 0 else t), Sink("k"))
    assert [(t, e) for t, k, e, *_ in rows(r, ("destroy",))] == [(4.0, 1), (11.0, 0)]


def test_delay_dist_and_rng_callable_are_reproducible():
    mk = lambda: (Source("s", 1.0, limit=4), Delay("d", lambda e, t, rng: rng.uniform(0, 3)), Sink("k"))
    a, b = run(*mk(), seed=1), run(*mk(), seed=1)
    assert rows(a) == rows(b)
    assert rows(run(Source("s", 1.0, limit=4), Delay("d", dist.uniform(0, 3)), Sink("k"), seed=1)) == rows(a)


def test_delay_mean_time_and_contents_stats():
    st = run(Source("s", 1.0, limit=2), Delay("d", 4.0), Sink("k"), until=10).stats
    assert st[("block", "d", "mean_time")].mean == 4.0
    assert st[("block", "d", "mean_contents")].mean == pytest.approx(0.8)
    assert st[("block", "d", "max_contents")].mean == 2


def test_delay_params():
    r = run(Source("s", 1.0, limit=1), Delay("d", 4.0, capacity=2), Sink("k"))
    d = r.meta["graph"]["blocks"][1]
    assert (d["delay"], d["capacity"]) == (4.0, 2)


# replication reset (all three)

def test_replications_start_clean():
    r = run(Source("s", 1.0, limit=3), Delay("d", 2.5, capacity=1), Sink("k"), reps=2)
    strip = lambda rep: [x for x in rows(r, rep=rep)]
    assert strip(0) == strip(1)



# mutation-testing kills (phase 1.5.4)

def test_entity_repr_and_traced_fields_are_separate():
    class Two(Entity):
        a = traced(1)
        b = traced(2)
    t = Two(a=10)
    assert (t.a, t.b) == (10, 2) and repr(Part()) == "Part#None"


def test_delay_leaves_no_state_behind():
    m = Model()
    d = Delay("d", 1.0)
    chain(m, Source("src", 1.0, limit=3), d, Sink("k"))
    m.run(until=10)
    assert d._procs == {}
