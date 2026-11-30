import pytest

from helpers import events
from vz import Model, SimError
from vz.blocks import Delay, Sink, Source


def overflow_model(on_full_of_overflow="block", overflow_cap=10):
    m = Model()
    src = m.add(Source("src", 1.0, limit=3))
    ovf = m.add(Delay("overflow", 1.0, capacity=overflow_cap, on_full=on_full_of_overflow))
    d = m.add(Delay("d", 2.5, capacity=1, on_full=ovf.inp))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    m.connect(ovf.out, k.inp)
    return m


def test_reroute_to_overflow_port():
    r = overflow_model().run(until=10)
    ev = events(r, ("t", "kind", "entity", "block", "data"))
    assert (2.0, "enter", 1, "overflow", '{"rerouted_from": "d"}') in ev
    assert (3.0, "enter", 2, "overflow", '{"rerouted_from": "d"}') in ev
    assert [e for (_, k, e, b, _) in ev if k == "destroy"] == [1, 0, 2]


def test_reroute_cycle_raises():
    m = Model()
    src = m.add(Source("src", 1.0, limit=3))
    a = m.add(Delay("a", 10.0, capacity=1))
    b = m.add(Delay("b", 10.0, capacity=1, on_full=a.inp))
    a.on_full = b.inp
    k = m.add(Sink("sink"))
    m.connect(src.out, a.inp)
    m.connect(a.out, k.inp)
    m.connect(b.out, k.inp)
    # entity 0 fills a, entity 1 is rerouted to b, entity 2 finds both full: a -> b -> a
    with pytest.raises(SimError, match="reroute cycle"):
        m.run(until=10)


def test_accept_predicate_balks_odd_ids():
    m = Model()
    src = m.add(Source("src", 1.0, limit=6))
    d = m.add(Delay("d", 0.5, accept=lambda e, b: e.id % 2 == 0, on_full="drop"))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    ev = events(m.run(until=10), ("kind", "entity"))
    assert [e for k_, e in ev if k_ == "drop"] == [1, 3, 5]
    assert [e for k_, e in ev if k_ == "destroy"] == [0, 2, 4]


def test_on_blocked_fires_once_per_blocked_offer():
    calls = []
    m = Model()
    src = m.add(Source("src", 1.0, limit=3, on_blocked=lambda e, b, t: calls.append((m.now, e.id, b.id, t.id))))
    d = m.add(Delay("d", 2.5, capacity=1))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    m.run(until=10)
    assert calls == [(2.0, 1, "src", "d"), (4.5, 2, "src", "d")]


def test_on_full_callable_may_return_port():
    m = Model()
    src = m.add(Source("src", 1.0, limit=2))
    ovf = m.add(Delay("overflow", 1.0))
    d = m.add(Delay("d", 5.0, capacity=1, on_full=lambda e, b: ovf.inp))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    m.connect(ovf.out, k.inp)
    ev = events(m.run(until=10), ("t", "kind", "entity", "block"))
    assert (2.0, "enter", 1, "overflow") in ev


def test_on_full_rejects_bad_values():
    with pytest.raises(ValueError):
        Delay("d", 1.0, on_full="reroute")
