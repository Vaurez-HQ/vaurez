import pytest

from helpers import events, kinds
from vz import Entity, Model, SimError
from vz.blocks import Delay, Queue, Sink, Source


def line(discipline="fifo", n=3, entity=Entity, **qkw):
    """Source every 1.0 -> Queue -> Delay 10 (one at a time) -> Sink."""
    m = Model(seed=1)
    src = m.add(Source("src", 1.0, limit=n, entity=entity))
    q = m.add(Queue("q", discipline=discipline, **qkw))
    d = m.add(Delay("d", 10.0, capacity=1))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, d.inp)
    m.connect(d.out, k.inp)
    return m


def served_order(result):
    return [e for (k, e) in events(result, ("kind", "entity")) if k == "destroy"]


def test_fifo():
    assert served_order(line("fifo").run(until=100)) == [0, 1, 2]


def test_lifo_withdraws_blocked_head():
    r = line("lifo").run(until=100)
    assert served_order(r) == [0, 2, 1]
    assert ("unblock", 1, '{"to": "d", "withdrawn": true}') in events(r, ("kind", "entity", "data"))


def test_priority():
    prios = iter([1, 1, 5])
    r = line("priority", entity=lambda: Entity(priority=next(prios))).run(until=100)
    assert served_order(r) == [0, 2, 1]


def test_callable_discipline():
    r = line(lambda es, q: max(es, key=lambda e: e.id)).run(until=100)
    assert served_order(r) == [0, 2, 1]


def test_random_discipline_serves_everyone():
    assert sorted(served_order(line("random", n=6).run(until=200))) == list(range(6))


def test_bad_callable_discipline():
    stranger = Entity()
    with pytest.raises(SimError, match="not in the queue"):
        line(lambda es, q: stranger).run(until=100)


def test_unknown_discipline():
    with pytest.raises(ValueError):
        Queue("q", discipline="vip")


def test_capacity_with_drop():
    r = line(n=5, capacity=2, on_full="drop").run(until=50)
    drops = [b for (k, b) in events(r, ("kind", "block")) if k == "drop"]
    assert drops == ["q", "q"]


def test_capacity_with_block_pauses_source():
    r = line(n=5, capacity=2).run(until=50)
    assert "block" in kinds(r) and "drop" not in kinds(r)


def test_on_at_head_lifo_sequence():
    heads = []
    m = line("lifo", n=4, on_at_head=lambda e, q: heads.append((q.now, e.id)))
    m.run(until=25)
    assert heads == [(1.0, 0), (2.0, 1), (3.0, 2), (4.0, 3), (11.0, 2), (21.0, 1)]


def test_timeout_requires_timeout_out_connected():
    m = line(timeout=1.0)
    with pytest.raises(SimError, match="timeout_out is not connected"):
        m.run(until=5)


def test_timeout_into_blocked_target_waits_then_leaves():
    """The renege offer itself blocks; the pump must not re-offer that entity through `out`."""
    m = Model()
    src = m.add(Source("src", 1.0, limit=3))
    q = m.add(Queue("q", timeout=1.5))
    d = m.add(Delay("d", 10.0, capacity=1))
    rd = m.add(Delay("rd", 4.0, capacity=1))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, d.inp)
    m.connect(d.out, k.inp)
    m.connect(q.timeout_out, rd.inp)
    m.connect(rd.out, k.inp)
    ev = events(m.run(until=30), ("t", "kind", "entity", "block", "port"))
    # e1 reneges at 3.5 into rd; e2 times out at 4.5 but rd is busy until 7.5
    assert (3.5, "exit", 1, "q", "timeout_out") in ev
    assert (4.5, "block", 2, "q", "timeout_out") in ev
    assert (7.5, "exit", 2, "q", "timeout_out") in ev
    assert not any(k == "exit" and e == 2 and b == "q" and p == "out" for (_, k, e, b, p) in ev)


def test_priority_callable_and_attribute_name():
    acuity = iter([3, 1, 2, 1])
    make = lambda: Entity(acuity=next(acuity))
    # entity 0 starts at once; then lowest acuity first, FIFO on ties: 1, 3, 2
    r = line("priority", n=4, entity=make, priority=lambda e: -e.acuity).run(until=100)
    assert served_order(r) == [0, 1, 3, 2]
    sev = iter([1, 5, 9, 5])
    r = line("priority", n=4, entity=lambda: Entity(severity=next(sev)), priority="severity").run(until=100)
    assert served_order(r) == [0, 2, 1, 3]


def test_priority_needs_priority_discipline():
    with pytest.raises(ValueError):
        Queue("q", priority="severity")
