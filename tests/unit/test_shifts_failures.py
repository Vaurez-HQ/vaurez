import pytest

from helpers import events
from vz import Model
from vz.blocks import Service, Sink, Source
from vz.resources import ResourcePool


def served(pool_kw, n=2, job=10.0, until=30):
    m = Model()
    pool = m.add(ResourcePool("pool", **pool_kw))
    src = m.add(Source("src", 1.0, limit=n))
    svc = m.add(Service("svc", pool, job))
    k = m.add(Sink("sink"))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, k.inp)
    return m.run(until=until)


def at(result, kind):
    return [(t, e, u) for (t, k, e, u) in events(result, ("t", "kind", "entity", "unit")) if k == kind]


def capacities(result):
    return [(t, d) for (t, k, d) in events(result, ("t", "kind", "data")) if k == "capacity"]


def test_schedule_adds_capacity():
    r = served({"schedule": [(0, 1), (5, 2)]})
    assert at(r, "seize") == [(1.0, 0, 0), (5.0, 1, 1)]
    assert capacities(r) == [(0.0, '{"capacity": 1}'), (5.0, '{"capacity": 2}')]


def test_busy_unit_finishes_before_going_off_shift():
    r = served({"schedule": [(0, 1), (3, 0)]}, job=5.0)
    assert at(r, "seize") == [(1.0, 0, 0)]
    assert at(r, "release") == [(6.0, 0, 0)]


def test_period_repeats():
    r = served({"schedule": [(0, 1), (5, 0)], "period": 10}, n=0, until=22)
    assert [t for t, _ in capacities(r)] == [0.0, 5.0, 10.0, 15.0, 20.0]


def test_idle_unit_fails_and_repairs():
    r = served({"capacity": 1, "failures": (3.0, 1.0)}, n=0, until=10)
    assert [t for t, _, _ in at(r, "fail")] == [3.0, 7.0]
    assert [t for t, _, _ in at(r, "repair")] == [4.0, 8.0]


def test_busy_unit_fails_at_release():
    r = served({"capacity": 1, "failures": (3.0, 1.0)}, n=1, job=4.0, until=9.5)
    assert [t for t, _, _ in at(r, "fail")] == [5.0, 9.0]
    assert [t for t, _, _ in at(r, "repair")] == [6.0]


def test_failed_unit_is_not_granted():
    # unit fails at 3 for 10; entity arriving at 4 waits until repair at 13
    m = Model()
    pool = m.add(ResourcePool("pool", 1, failures=(3.0, 10.0)))
    src = m.add(Source("src", 4.0, limit=1))
    svc = m.add(Service("svc", pool, 1.0))
    k = m.add(Sink("sink"))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, k.inp)
    assert at(m.run(until=20), "seize") == [(13.0, 0, 0)]


def test_schedule_validation():
    with pytest.raises(ValueError):
        ResourcePool("p", schedule=[(1, 1)])
    with pytest.raises(ValueError):
        ResourcePool("p", schedule=[(0, 1), (5, 2)], period=4)
    with pytest.raises(ValueError):
        ResourcePool("p", schedule=[(0, 0)])
