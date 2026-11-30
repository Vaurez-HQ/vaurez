"""Queue on its own: disciplines, priority, timeout (reneging), on_at_head, head re-picks,
remove(), params, replication reset. Inherited capacity and on_full are in test_block_base.py."""
import pytest

from helpers import at, chain, rows
from vz import Entity, Model, SimError, dist
from vz.blocks import Delay, Queue, Sink, Source


def qline(n=3, ent=Entity, seed=0, **qkw):
    """Source every 1.0 -> Queue -> Delay 10, capacity 1 -> Sink; timeout_out -> Sink('gone', lost)."""
    m = Model(seed=seed)
    src, q, d, k = chain(m, Source("src", 1.0, limit=n, entity=ent), Queue("q", **qkw), Delay("d", 10.0, capacity=1), Sink("k"))
    if "timeout" in qkw:
        m.connect(q.timeout_out, m.add(Sink("gone", lost=True)).inp)
    return m, q


def served(r):
    return [e for t, k, e, b, *_ in rows(r, ("destroy",)) if b == "k"]


def q_rows(r, e):
    return [x for x in rows(r) if x[2] == e and x[3] == "q"]


# validation and ports

def test_unknown_discipline_and_bad_priority():
    with pytest.raises(ValueError, match="discipline must be one of"):
        Queue("q", discipline="vip")
    with pytest.raises(ValueError, match="needs discipline='priority'"):
        Queue("q", priority="x")
    with pytest.raises(ValueError, match="attribute name or callable"):
        Queue("q", discipline="priority", priority=3)


def test_timeout_out_exists_only_with_a_timeout():
    assert not hasattr(Queue("q"), "timeout_out")
    assert [p.name for p in Queue("q", timeout=1.0).outputs] == ["out", "timeout_out"]


# disciplines

def test_fifo_lifo_and_callable_orders():
    assert served(qline()[0].run(until=50)) == [0, 1, 2]
    assert served(qline(discipline="lifo")[0].run(until=50)) == [0, 2, 1]
    assert served(qline(discipline=lambda es, q: es[-1])[0].run(until=50)) == [0, 2, 1]
    seen = []
    pick = lambda es, q, rng: (seen.append(type(rng).__name__), es[0])[1]
    assert served(qline(discipline=pick)[0].run(until=50)) == [0, 1, 2] and set(seen) == {"Random"}


def test_random_discipline_is_reproducible_by_seed():
    order = lambda seed: served(qline(n=6, discipline="random", seed=seed)[0].run(until=100))
    assert order(1) == order(1)
    assert sorted(order(1)) == list(range(6))


def test_discipline_must_return_a_queued_entity():
    m, q = qline(discipline=lambda es, q: Entity())
    with pytest.raises(SimError, match="not in the queue"):
        m.run(until=50)


def test_priority_attribute_default_name_and_callable():
    prio = iter([0, 0, 5])
    assert served(qline(ent=lambda: Entity(priority=next(prio)), discipline="priority")[0].run(until=50)) == [0, 2, 1]
    sev = iter([0, 0, 5])
    assert served(qline(ent=lambda: Entity(sev=next(sev)), discipline="priority", priority="sev")[0].run(until=50)) == [0, 2, 1]
    assert served(qline(discipline="priority", priority=lambda e, rng: e.id)[0].run(until=50)) == [0, 2, 1]


def test_missing_priority_attribute_counts_as_zero():
    def make(rng, n=iter(range(3))):
        e = Entity()
        if next(n) == 2:
            e.priority = -1  # below the default 0 of the others
        return e
    assert served(qline(ent=make, discipline="priority")[0].run(until=50)) == [0, 1, 2]


# head re-pick

def test_higher_priority_arrival_withdraws_the_blocked_head_offer():
    prio = iter([0, 0, 5])
    r = qline(ent=lambda: Entity(priority=next(prio)), discipline="priority")[0].run(until=50)
    assert [x for x in rows(r, ("block", "unblock")) if x[3] == "q"][:3] == [
        (2.0, "block", 1, "q", "out", '{"to": "d"}'),
        (3.0, "unblock", 1, "q", "out", '{"to": "d", "withdrawn": true}'),
        (3.0, "block", 2, "q", "out", '{"to": "d"}'),
    ]


def test_on_at_head_fires_when_the_pick_changes():
    heads = []
    qline(n=3, discipline="lifo", on_at_head=lambda e, q: heads.append((q.now, e.id)))[0].run(until=50)
    assert heads == [(1.0, 0), (2.0, 1), (3.0, 2), (11.0, 1)]  # 2 accepted at 11, then 1 is the pick


# timeout (reneging)

def test_renege_rows_withdraw_the_blocked_offer_first():
    r = qline(timeout=1.5)[0].run(until=50)
    assert q_rows(r, 1) == [
        (2.0, "enter", 1, "q", "inp", None),
        (2.0, "block", 1, "q", "out", '{"to": "d"}'),
        (3.5, "unblock", 1, "q", "out", '{"to": "d", "withdrawn": true}'),
        (3.5, "exit", 1, "q", "timeout_out", '{"reason": "timeout"}'),
    ]
    assert (3.5, "destroy", 1, "gone", None, '{"lost": true}') in rows(r)
    assert served(r) == [0]


def test_entity_served_before_its_patience_never_reneges():
    r = qline(timeout=20.0)[0].run(until=60)
    assert served(r) == [0, 1, 2]
    assert not rows(r, ("exit",)) or all(x[4] != "timeout_out" for x in rows(r, ("exit",)))


def test_timeout_dist_and_callable_forms():
    r = qline(timeout=lambda e, t: 0.5 if e.id == 2 else 100.0)[0].run(until=50)
    assert [x[0] for x in rows(r) if x[4] == "timeout_out"] == [3.5]
    a = qline(timeout=dist.expo(2.0), seed=4)[0].run(until=50)
    b = qline(timeout=lambda e, t, rng: rng.expovariate(0.5), seed=4)[0].run(until=50)
    assert rows(a) == rows(b)


def test_zero_patience_reneges_at_entry_unless_picked_at_once():
    r = qline(timeout=0.0)[0].run(until=50)
    # entity 0 is picked and accepted at 1.0 before its zero timer fires; the others wait, so they leave
    assert served(r) == [0]
    assert [(x[0], x[2]) for x in rows(r) if x[4] == "timeout_out"] == [(2.0, 1), (3.0, 2)]


# remove()

def test_remove_a_waiting_entity_cancels_its_patience():
    m, q = qline(timeout=1.5)
    at(m, 2.5, lambda: q.remove(next(e for e in q.contents if e.id == 1)))
    r = m.run(until=50)
    assert (2.5, "drop", 1, "q", None, '{"reason": "removed"}') in rows(r)
    assert not [x for x in rows(r) if x[2] == 1 and x[4] == "timeout_out"]


def test_removed_and_requeued_entity_gets_a_fresh_patience():
    m, q = qline(timeout=1.5)
    at(m, 2.5, lambda: q.remove(next(e for e in q.contents if e.id == 1), to=q.inp))
    r = m.run(until=50)
    assert (2.5, "enter", 1, "q", "inp", None) in rows(r)
    assert [x[0] for x in rows(r) if x[2] == 1 and x[4] == "timeout_out"] == [4.0]  # not 3.5


def test_remove_the_blocked_head_lets_the_next_be_offered():
    m, q = qline()
    at(m, 3.5, lambda: q.remove(next(e for e in q.contents if e.id == 1)))
    r = m.run(until=50)
    assert (3.5, "unblock", 1, "q", "out", '{"to": "d", "withdrawn": true}') in rows(r)
    assert (3.5, "block", 2, "q", "out", '{"to": "d"}') in rows(r)
    assert served(r) == [0, 2]


# stats, params, reset

def test_queue_stats():
    st = qline()[0].run(until=50).stats
    assert st[("block", "q", "mean_time")].mean == pytest.approx((0 + 9 + 18) / 3)
    assert st[("block", "q", "max_contents")].mean == 2


def test_params_and_replication_reset():
    m, q = qline(discipline="priority", priority="sev", timeout=2.0)
    r = m.run(until=50, replications=2)
    p = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "q")
    assert (p["discipline"], p["priority"], p["timeout"]) == ("priority", "sev", 2.0)
    assert rows(r, rep=0) == rows(r, rep=1)



# mutation-testing kills (phase 1.5.4)

def test_the_pump_keeps_serving_after_the_head_reneges():
    r = qline(timeout=lambda e, t: 1.5 if e.id == 1 else 100.0)[0].run(until=50)
    assert served(r) == [0, 2]


def test_an_entity_leaving_through_a_blocked_timeout_out_is_not_offered_through_out():
    m = Model()
    src, q = m.add(Source("src", 1.0, limit=3)), m.add(Queue("q", timeout=1.5))
    chain(m, q, Delay("d", 10.0, capacity=1), Sink("k"))
    m.connect(src.out, q.inp)
    rd = m.add(Delay("rd", 4.0, capacity=1))
    m.connect(q.timeout_out, rd.inp)
    m.connect(rd.out, m.add(Sink("gone")).inp)
    r = m.run(until=30)
    assert (7.5, "exit", 2, "q", "timeout_out", '{"reason": "timeout"}') in rows(r)  # reason kept after the wait
    assert not any(x[2] == 2 and x[1] == "exit" and x[3] == "q" and x[4] == "out" for x in rows(r))


def test_priority_default_for_a_missing_attribute_is_zero_not_more():
    def make(rng, n=iter(range(3))):
        e = Entity()
        if next(n) == 1:
            e.priority = 0.5
        return e
    assert served(qline(ent=make, discipline="priority")[0].run(until=50)) == [0, 1, 2]
    def make2(rng, n=iter(range(3))):
        e = Entity()
        if next(n) == 2:
            e.priority = 0.5  # beats entity 1 (no attribute = 0)
        return e
    assert served(qline(ent=make2, discipline="priority")[0].run(until=50)) == [0, 2, 1]


def test_callables_get_the_queue_and_the_rng():
    seen = []
    qline(discipline="priority", priority=lambda e, rng: (seen.append(rng is not None), e.id)[1])[0].run(until=50)
    qline(discipline=lambda es, q: (seen.append(q.id == "q"), es[0])[1])[0].run(until=50)
    assert seen and all(seen)


def test_no_state_is_left_behind():
    m, q = qline(timeout=1.5)
    at(m, 2.5, lambda: q.remove(next(e for e in q.contents if e.id == 1)))
    m.run(until=50)
    assert (q._visit, q._leaving) == ({}, set())


def test_next_entity_is_offered_while_a_reneging_head_waits_on_timeout_out():
    """Head entity 2 reneges at 4.5 but its timeout_out target is busy until 7.5. The server frees
    at 6.0 and entity 3 must enter it then, not when entity 2 finally leaves."""
    m = Model()
    q = m.add(Queue("q", timeout=lambda e, t: 100.0 if e.id == 3 else 1.5))
    chain(m, Source("src", 1.0, limit=4), q, Delay("d", 5.0, capacity=1), Sink("k"))
    rd = m.add(Delay("rd", 4.0, capacity=1))
    m.connect(q.timeout_out, rd.inp)
    m.connect(rd.out, m.add(Sink("gone")).inp)
    r = m.run(until=30)
    assert (4.5, "block", 2, "q", "timeout_out", '{"to": "rd"}') in rows(r)
    assert (6.0, "enter", 3, "d", "inp", None) in rows(r)
    assert not any(x[2] == 2 and x[1] == "exit" and x[3] == "q" and x[4] == "out" for x in rows(r))
