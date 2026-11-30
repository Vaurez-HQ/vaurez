import pytest

from helpers import events
from vz import Entity, Model
from vz.blocks import Delay, Release, Seize, Service, Sink, Source
from vz.resources import ResourcePool


def ends(result, kind="destroy"):
    return {e: t for (t, k, e) in events(result, ("t", "kind", "entity")) if k == kind}


def test_service_golden():
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    src = m.add(Source("src", 1.0, limit=3))
    svc = m.add(Service("svc", pool, 2.5))
    k = m.add(Sink("sink"))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, k.inp)
    r = m.run(until=10)
    seizes = [t for (t, kind) in events(r, ("t", "kind")) if kind == "seize"]
    assert seizes == [1.0, 3.5, 6.0]
    assert ends(r) == {0: 3.5, 1: 6.0, 2: 8.5}


def low_high(policy, holder="service"):
    """Low (t=1, job 10, prio 0) then high (t=3, job 5, prio 1, preempt) on a 1-unit pool."""
    m = Model()
    pool = m.add(ResourcePool("pool", 1))
    lo = m.add(Source("lo", 1.0, limit=1, entity=lambda: Entity(prio=0, job=10.0)))
    hi = m.add(Source("hi", 3.0, limit=1, entity=lambda: Entity(prio=1, job=5.0)))
    k = m.add(Sink("sink"))
    svc = m.add(Service("svc", pool, lambda e, t: e.job, priority=lambda e: e.prio,
                        preempt=True, on_preempted=policy))
    m.connect(hi.out, svc.inp)
    m.connect(svc.out, k.inp)
    if holder == "service":
        m.connect(lo.out, svc.inp)
    else:  # low holds through Seize, which is never preemptible
        sz = m.add(Seize("sz", pool))
        d = m.add(Delay("d", 10.0))
        rel = m.add(Release("rel"))
        k2 = m.add(Sink("sink2"))
        m.connect(lo.out, sz.inp)
        m.connect(sz.out, d.inp)
        m.connect(d.out, rel.inp)
        m.connect(rel.out, k2.inp)
    return m.run(until=50)


def test_preempt_resume():
    r = low_high("resume")
    assert ends(r) == {1: 8.0, 0: 16.0}
    assert ("preempt", 0, '{"by": 1}') in events(r, ("kind", "entity", "data"))


def test_preempt_restart():
    assert ends(low_high("restart")) == {1: 8.0, 0: 18.0}


def test_preempt_drop():
    r = low_high("drop")
    assert ends(r) == {1: 8.0}
    assert ends(r, "drop") == {0: 3.0}


def test_seize_holders_are_never_preempted():
    assert ends(low_high("resume", holder="seize")) == {0: 11.0, 1: 16.0}


def test_on_preempted_validation():
    with pytest.raises(ValueError):
        Service("s", ResourcePool("p", 1), 1.0, on_preempted="explode")
