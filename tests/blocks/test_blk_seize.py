"""Seize on its own: request forms and validation, grant rows, waiting order (FIFO, priority,
bypass), alternatives, atomic multi-pool grants, preempt, remove(), params, reset."""
import pytest

from helpers import at, chain, rows
from vz import Entity, Model, SimError
from vz.blocks import Delay, Release, Seize, Service, Sink, Source
from vz.resources import ResourcePool


def hold_line(spec, n=3, hold=2.5, pools=(("p", 1),), seize_kw=None, ent=Entity, ia=1.0):
    """Source -> Seize(spec(pools)) -> Delay hold -> Release -> Sink."""
    m = Model()
    ps = {pid: m.add(ResourcePool(pid, c)) for pid, c in pools}
    sz = Seize("sz", **spec(ps), **(seize_kw or {}))
    chain(m, Source("src", ia, limit=n, entity=ent), sz, Delay("d", hold), Release("rel"), Sink("k"))
    return m, sz, ps


def grants(r):
    return [(t, e, res, u) for t, k, e, res, u in rows(r, ("seize",), cols=("t", "kind", "entity", "resource", "unit"))]


# validation

def test_request_spec_validation():
    p = ResourcePool("p", 1)
    with pytest.raises(ValueError, match="exactly one of"):
        Seize("s")
    with pytest.raises(ValueError, match="exactly one of"):
        Seize("s", p, alternatives=[p])
    with pytest.raises(ValueError, match="must not be empty"):
        Seize("s", alternatives=[])
    with pytest.raises(TypeError, match="expected a ResourcePool"):
        Seize("s", "p")
    with pytest.raises(TypeError, match="expected a ResourcePool"):
        Seize("s", ["p"])
    with pytest.raises(ValueError, match="must be an int >= 1"):
        Seize("s", {p: 0})
    with pytest.raises(ValueError, match="at least one pool"):
        Seize("s", {})


def test_pool_must_be_added_to_the_model():
    m = Model()
    chain(m, Source("src", 1.0, limit=1), Seize("sz", ResourcePool("ghost", 1)), Release("rel"), Sink("k"))
    with pytest.raises(SimError, match="was not added"):
        m.run(until=5)


# grants

def test_grant_rows_then_exit_lowest_free_unit_first():
    m, sz, ps = hold_line(lambda ps: {"resources": ps["p"]}, pools=(("p", 2),))
    r = m.run(until=20)
    assert rows(r)[3:6] == [(1.0, "enter", 0, "sz", "inp", None), (1.0, "seize", 0, "sz", None, None),
                            (1.0, "exit", 0, "sz", "out", None)]
    assert grants(r) == [(1.0, 0, "p", 0), (2.0, 1, "p", 1), (3.5, 2, "p", 0)]


def test_waiting_entities_stay_in_the_seize_block():
    m, sz, ps = hold_line(lambda ps: {"resources": ps["p"]})
    st = m.run(until=20).stats
    assert st[("block", "sz", "max_contents")].mean == 2
    assert st[("block", "sz", "mean_time")].mean == pytest.approx((0 + 1.5 + 3.0) / 3)


def test_quantity_and_list_forms():
    m, sz, ps = hold_line(lambda ps: {"resources": {ps["p"]: 2}}, n=2, pools=(("p", 3),))
    assert grants(m.run(until=20)) == [(1.0, 0, "p", 0), (1.0, 0, "p", 1), (3.5, 1, "p", 0), (3.5, 1, "p", 1)]
    m, sz, ps = hold_line(lambda ps: {"resources": [ps["a"], ps["b"]]}, n=1, pools=(("a", 1), ("b", 1)))
    assert grants(m.run(until=20)) == [(1.0, 0, "a", 0), (1.0, 0, "b", 0)]


def test_multi_pool_grant_is_atomic():
    # a is free but b is held: the second request takes neither until both are free
    m, sz, ps = hold_line(lambda ps: {"resources": [ps["a"], ps["b"]]}, n=2, pools=(("a", 2), ("b", 1)))
    r = m.run(until=20)
    assert grants(r) == [(1.0, 0, "a", 0), (1.0, 0, "b", 0), (3.5, 1, "a", 0), (3.5, 1, "b", 0)]


def test_alternatives_first_satisfiable_in_order():
    m, sz, ps = hold_line(lambda ps: {"alternatives": [ps["fast"], ps["slow"]]}, n=3, pools=(("fast", 1), ("slow", 1)))
    assert grants(m.run(until=20)) == [(1.0, 0, "fast", 0), (2.0, 1, "slow", 0), (3.5, 2, "fast", 0)]


# order among waiting requests

def test_fifo_among_equal_priority_and_priority_number_or_callable():
    m, sz, ps = hold_line(lambda ps: {"resources": ps["p"]}, n=4, ia=0.5, hold=10.0)
    assert [e for _, e, *_ in grants(m.run(until=60))] == [0, 1, 2, 3]
    prio = iter([0, 0, 0, 5])
    m, sz, ps = hold_line(lambda ps: {"resources": ps["p"]}, n=4, ia=0.5, hold=10.0,
                          seize_kw={"priority": lambda e: e.prio}, ent=lambda: Entity(prio=next(prio)))
    assert [e for _, e, *_ in grants(m.run(until=60))] == [0, 3, 1, 2]


def test_a_small_request_bypasses_a_blocked_big_one():
    m = Model()
    p = m.add(ResourcePool("p", 2))
    big = Seize("big", {p: 2})
    small = Seize("small", p)
    chain(m, Source("s0", 1.0, limit=1), Seize("first", p), Delay("d0", 10.0), Release("r0"), Sink("k0"))
    chain(m, Source("s1", 2.0, limit=1), big, Delay("d1", 1.0), Release("r1"), Sink("k1"))
    chain(m, Source("s2", 3.0, limit=1), small, Delay("d2", 1.0), Release("r2"), Sink("k2"))
    r = m.run(until=30)
    g = grants(r)
    assert (3.0, 2, "p", 1) in g  # small takes the free unit while big waits for two
    assert [x[0] for x in g if x[1] == 1] == [11.0, 11.0]


# preemption

def test_seize_with_preempt_takes_a_unit_from_a_preemptible_service():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("lo", 1.0, limit=1), Service("svc", p, 10.0, on_preempted="resume"), Sink("k0"))
    chain(m, Source("hi", 3.0, limit=1), Seize("urgent", p, priority=1, preempt=True), Delay("d", 2.0),
          Release("rel"), Sink("k1"))
    r = m.run(until=30)
    assert (3.0, "preempt", 0, "svc", None, '{"by": 1}') in rows(r)
    assert {e: t for t, k, e, *_ in rows(r, ("destroy",))} == {1: 5.0, 0: 13.0}


def test_seize_holders_are_never_preempted():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("lo", 1.0, limit=1), Seize("first", p), Delay("d0", 10.0), Release("r0"), Sink("k0"))
    chain(m, Source("hi", 3.0, limit=1), Seize("urgent", p, priority=9, preempt=True), Release("r1"), Sink("k1"))
    r = m.run(until=30)
    assert not rows(r, ("preempt",))
    assert grants(r)[1][:2] == (11.0, 1)


# remove()

def test_remove_a_waiting_entity_cancels_its_request():
    m, sz, ps = hold_line(lambda ps: {"resources": ps["p"]}, n=3, hold=10.0)
    at(m, 5.0, lambda: sz.remove(next(e for e in sz.contents if e.id == 1)))
    r = m.run(until=40)
    assert (5.0, "drop", 1, "sz", None, '{"reason": "removed"}') in rows(r)
    assert [e for _, e, *_ in grants(r)] == [0, 2]


def test_remove_of_a_holder_blocked_on_exit_without_a_target_raises():
    m = Model()
    p = m.add(ResourcePool("p", 2))
    sz = Seize("sz", p)
    chain(m, Source("src", 1.0, limit=2), sz, Delay("d", 10.0, capacity=1), Release("rel"), Sink("k"))
    at(m, 3.0, lambda: sz.remove(sz.contents[0]))  # entity 1 holds a unit and is blocked on d
    with pytest.raises(SimError, match="while it holds"):
        m.run(until=30)


# params and reset

def test_params_and_replication_reset():
    m, sz, ps = hold_line(lambda ps: {"alternatives": [{ps["a"]: 2}, ps["b"]]}, pools=(("a", 2), ("b", 1)),
                          seize_kw={"priority": 3, "preempt": True})
    r = m.run(until=20, replications=2)
    s = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "sz")
    assert (s["options"], s["priority"], s["preempt"]) == ([{"a": 2}, {"b": 1}], 3, True)
    assert rows(r, rep=0) == rows(r, rep=1)


def test_preempt_with_a_free_pool_and_a_fallback_alternative():
    m = Model()
    a, b, c = m.add(ResourcePool("a", 1)), m.add(ResourcePool("b", 1)), m.add(ResourcePool("c", 1))
    chain(m, Source("lo", 1.0, limit=1), Service("svc", b, 10.0, on_preempted="resume"), Sink("k0"))
    chain(m, Source("lo2", 1.0, limit=1), Seize("hold_c", c), Delay("dc", 10.0), Release("rc"), Sink("k2"))
    # option 1 needs c, held by a Seize (not preemptible); option 2 = a (free) + b (preemptible)
    chain(m, Source("hi", 3.0, limit=1), Seize("urgent", alternatives=[c, [a, b]], priority=1, preempt=True),
          Release("rel"), Sink("k1"))
    r = m.run(until=30)
    assert (3.0, "preempt", 0, "svc", None, '{"by": 2}') in rows(r)
    assert [(res, e) for t, k, e, res in rows(r, ("seize",), cols=("t", "kind", "entity", "resource")) if t == 3.0] == [
        ("a", 2), ("b", 2), ("b", 0)]  # urgent releases at once, so the preempted one resumes



# mutation-testing kills (phase 1.5.4)

def test_validation_messages_are_exact():
    p = ResourcePool("p", 1)
    with pytest.raises(ValueError, match="^give exactly one of resources or alternatives$"):
        Seize("s")
    with pytest.raises(ValueError, match="^alternatives must not be empty$"):
        Seize("s", alternatives=[])
    with pytest.raises(ValueError, match="^a resource request needs at least one pool$"):
        Seize("s", {})


def test_a_pool_listed_twice_needs_two_units():
    m, sz, ps = hold_line(lambda ps: {"resources": [ps["p"], ps["p"]]}, n=1, pools=(("p", 2),))
    assert grants(m.run(until=20)) == [(1.0, 0, "p", 0), (1.0, 0, "p", 1)]


def test_one_change_grants_every_request_it_can():
    m, sz, ps = hold_line(lambda ps: {"resources": ps["p"]}, n=2, ia=0.5, pools=(("p", 1),))
    m = Model()
    p = m.add(ResourcePool("p", schedule=[(0, 0), (5, 2)]))
    chain(m, Source("src", 1.0, limit=2), Seize("sz", p), Delay("d", 1.0), Release("rel"), Sink("k"))
    assert [t for t, *_ in grants(m.run(until=20))] == [5.0, 5.0]


def test_preemption_picks_the_lowest_priority_then_the_latest_seized_then_the_highest_unit():
    def run(prios, ats):
        m = Model()
        p = m.add(ResourcePool("p", 2))
        svc = m.add(Service("svc", p, 100.0, priority=lambda e: e.prio, on_preempted="resume"))
        m.connect(svc.out, m.add(Sink("k")).inp)
        for i, (pr, t) in enumerate(zip(prios, ats)):
            s = m.add(Source(f"s{i}", t, limit=1, entity=lambda pr=pr: Entity(prio=pr)))
            m.connect(s.out, svc.inp)
        chain(m, Source("hi", 5.0, limit=1), Seize("urgent", p, priority=9, preempt=True), Release("rel"), Sink("k2"))
        return [e for t, k, e, *_ in rows(m.run(until=10), ("preempt",))]
    assert run([1, 0], [1.0, 2.0]) == [1]  # lowest priority
    assert run([0, 0], [1.0, 2.0]) == [1]  # same priority: the latest seized
    assert run([0, 0], [1.0, 1.0]) == [1]  # same time too: the highest unit index (entity 1 has unit 1)



def test_default_priority_is_zero_for_seize_and_custom_requests():
    from vz.blocks import Custom

    def ask(block, e, port):
        yield block.request(e, block.model.pools["p"])
        block.release(e)
        yield block.send(e)

    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("first", 1.0, limit=1), Seize("hold", p), Delay("d", 5.0), Release("r"), Sink("k0"))
    chain(m, Source("a", 2.0, limit=1), Custom("c", ask), Sink("k1"))                    # default 0
    chain(m, Source("b", 3.0, limit=1), Seize("half", p, priority=0.5), Release("r2"), Sink("k2"))
    chain(m, Source("z", 4.0, limit=1), Seize("plain", p), Release("r3"), Sink("k3"))  # default 0, after a
    r = m.run(until=30)
    assert [e for t, k, e, *_ in rows(r, ("seize",))] == [0, 2, 1, 3]
    assert ResourcePool("q").capacity == 1


def test_a_preemptor_keeps_the_unit_it_freed_over_a_higher_waiting_request():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("lo", 1.0, limit=1), Service("svc", p, 10.0, on_preempted="resume"), Sink("k0"))
    chain(m, Source("vip", 2.0, limit=1), Seize("vip_q", p, priority=5), Release("r1"), Sink("k1"))  # waits, no preempt
    chain(m, Source("hi", 3.0, limit=1), Seize("urgent", p, priority=3, preempt=True), Delay("d", 1.0),
          Release("r2"), Sink("k2"))
    r = m.run(until=30)
    assert [(t, e) for t, k, e, *_ in rows(r, ("seize",))][:3] == [(1.0, 0), (3.0, 2), (4.0, 1)]


# timeout (F13)

def test_seize_timeout_leaves_through_timeout_out_and_a_grant_cancels_it():
    m, sz, ps = hold_line(lambda ps: {"resources": ps["p"]}, n=3, hold=5.0, seize_kw={"timeout": 3.0})
    m.connect(sz.timeout_out, m.add(Sink("gone", lost=True)).inp)
    r = m.run(until=30)
    assert [x.name for x in sz.outputs] == ["out", "timeout_out"]
    assert (5.0, "exit", 1, "sz", "timeout_out", '{"reason": "timeout"}') in rows(r)
    assert grants(r) == [(1.0, 0, "p", 0), (6.0, 2, "p", 0)]  # 2 would leave at 6: the grant wins
    assert sz._patient == {}
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "sz")["timeout"] == 3.0


# where (F19)

def skilled(m, n=3):
    return m.add(ResourcePool("p", n, unit_attrs=lambda i: {"skill": "ab"[i % 2]}))


def test_where_grants_only_matching_units_and_waits_while_only_others_are_free():
    m = Model()
    p = skilled(m)  # units 0:a 1:b 2:a
    sz = Seize("sz", p, where=lambda u, e: u.skill == e.need)
    chain(m, Source("src", 1.0, limit=3, entity=lambda: Entity(need="b")), sz, Delay("d", 2.5), Release("rel"), Sink("k"))
    r = m.run(until=20)
    assert grants(r) == [(1.0, 0, "p", 1), (3.5, 1, "p", 1), (6.0, 2, "p", 1)]
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "sz")["where"] is not None


def test_where_may_take_the_rng_and_is_checked_per_pool():
    seen = []
    m = Model()
    p, q = skilled(m), m.add(ResourcePool("q", 1))
    sz = Seize("sz", [p, q], where=lambda u, e, rng: (seen.append(u.pool.id), u.pool is q or u.index == 2)[1])
    chain(m, Source("src", 1.0, limit=1), sz, Release("rel"), Sink("k"))
    r = m.run(until=5)
    assert grants(r) == [(1.0, 0, "p", 2), (1.0, 0, "q", 0)]
    assert set(seen) == {"p", "q"}


def test_where_limits_preemption_victims():
    from vz.blocks import Service
    m = Model()
    p = m.add(ResourcePool("p", 2, unit_attrs=lambda i: {"skill": "ab"[i]}))
    svc = m.add(Service("svc", p, 10.0, on_preempted="resume"))
    chain(m, Source("lo", 1.0, limit=2), svc, Sink("k0"))
    hi = Seize("hi", p, priority=5, preempt=True, where=lambda u, e: u.skill == "b")
    chain(m, Source("hs", 3.0, limit=1), hi, Release("rel"), Sink("k1"))
    r = m.run(until=40)
    assert [(t, u) for t, k, u in rows(r, ("preempt",), cols=("t", "kind", "unit"))] == [(3.0, 1)]


def test_where_list_prefers_units_option_by_option():
    with pytest.raises(ValueError, match="one callable per alternative"):
        Seize("s", alternatives=[ResourcePool("p", 1)], where=[None, None])
    with pytest.raises(ValueError, match="one callable per alternative"):
        Seize("s", ResourcePool("p", 1), where="skill")
    with pytest.raises(ValueError, match="one callable per alternative"):
        Seize("s", ResourcePool("p", 1), where=["skill"])
    m = Model()
    p = m.add(ResourcePool("p", 3, unit_attrs=lambda i: {"backup": i == 0}))
    sz = Seize("sz", alternatives=[p, p], where=[lambda u, e: not u.backup, lambda u, e: u.backup])
    chain(m, Source("src", 1.0, limit=4), sz, Delay("d", 10.0), Release("rel"), Sink("k"))
    r = m.run(until=20)
    # dedicated units 1 and 2 first, then the backup unit 0, then wait
    assert grants(r) == [(1.0, 0, "p", 1), (2.0, 1, "p", 2), (3.0, 2, "p", 0), (11.0, 3, "p", 1)]
