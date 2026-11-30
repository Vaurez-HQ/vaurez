"""Service on its own: seize, delay, release, send; waiting inside; priority; preemption with
resume, restart, drop, and not preemptible; repeated preemption; remove() in every stage;
delay forms; multi-pool and alternatives; validation; params; reset."""
import pytest

from helpers import at, chain, rows
from vz import Entity, Model, dist
from vz.blocks import Delay, Service, Sink, Source
from vz.resources import ResourcePool


def line(n=3, delay=2.5, cap=1, **skw):
    m = Model()
    p = m.add(ResourcePool("p", cap))
    svc = Service("svc", p, delay, **skw)
    chain(m, Source("src", 1.0, limit=n), svc, Sink("k"))
    return m, svc


def ends(r, kind="destroy"):
    return {e: t for t, k, e, *_ in rows(r, (kind,))}


def low_high(policy, hi_at=3.0, hi_prio=1, hi_preempt=True, extra_hi=None):
    """Low (t=1, job 10, prio 0) then high (job 5) on a 1-unit pool, both through one Service."""
    m = Model()
    p = m.add(ResourcePool("p", 1))
    svc = m.add(Service("svc", p, lambda e, t: e.job, priority=lambda e: e.prio, preempt=hi_preempt,
                        on_preempted=policy))
    k = m.add(Sink("k"))
    lo = m.add(Source("lo", 1.0, limit=1, entity=lambda: Entity(prio=0, job=10.0)))
    hi = m.add(Source("hi", hi_at, limit=extra_hi or 1, entity=lambda: Entity(prio=hi_prio, job=5.0 if not extra_hi else 2.0)))
    m.connect(lo.out, svc.inp)
    m.connect(hi.out, svc.inp)
    m.connect(svc.out, k.inp)
    return m, svc


# validation

def test_on_preempted_validation():
    with pytest.raises(ValueError, match="on_preempted must be one of"):
        Service("s", ResourcePool("p", 1), 1.0, on_preempted="explode")


# main path

def test_rows_seize_delay_release_exit():
    m, svc = line(n=1)
    r = m.run(until=10)
    assert [x for x in rows(r) if x[3] == "svc"] == [
        (1.0, "enter", 0, "svc", "inp", None), (1.0, "seize", 0, "svc", None, None),
        (3.5, "release", 0, "svc", None, None), (3.5, "exit", 0, "svc", "out", None)]


def test_waiting_entities_are_inside_the_service():
    m, svc = line()
    r = m.run(until=20)
    assert ends(r) == {0: 3.5, 1: 6.0, 2: 8.5}
    st = r.stats
    assert st[("block", "svc", "max_contents")].mean == 3  # at 3.0: one in service, two waiting
    assert st[("block", "svc", "mean_time")].mean == pytest.approx((2.5 + 4.0 + 5.5) / 3)


def test_capacity_one_keeps_waiting_entities_upstream():
    m, svc = line(capacity=1)
    r = m.run(until=20)
    assert (2.0, "block", 1, "src", "out", '{"to": "svc"}') in rows(r)
    assert ends(r) == {0: 3.5, 1: 6.0, 2: 8.5}


def test_delay_forms():
    a, _ = line(delay=dist.uniform(1, 2))
    b, _ = line(delay=lambda e, t, rng: rng.uniform(1, 2))
    assert rows(a.run(until=20)) == rows(b.run(until=20))
    m, _ = line(n=2, delay=lambda e, t: 1.0 + e.id)
    assert ends(m.run(until=20)) == {0: 2.0, 1: 4.0}


def test_multi_pool_and_alternatives():
    m = Model()
    a, b = m.add(ResourcePool("a", 1)), m.add(ResourcePool("b", 1))
    chain(m, Source("src", 1.0, limit=2), Service("svc", [a, b], 2.5), Sink("k"))
    r = m.run(until=20)
    assert [(t, res) for t, k, e, res in rows(r, ("seize",), cols=("t", "kind", "entity", "resource"))] == [
        (1.0, "a"), (1.0, "b"), (3.5, "a"), (3.5, "b")]
    m = Model()
    a, b = m.add(ResourcePool("a", 1)), m.add(ResourcePool("b", 1))
    chain(m, Source("src", 1.0, limit=2), Service("svc", alternatives=[a, b], delay=2.5), Sink("k"))
    assert ends(m.run(until=20)) == {0: 3.5, 1: 4.5}


def test_priority_orders_the_waiting_entities():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    prio = iter([0, 0, 5])
    chain(m, Source("src", 0.5, limit=3, entity=lambda: Entity(prio=next(prio))),
          Service("svc", p, 10.0, priority=lambda e: e.prio), Sink("k"))
    assert ends(m.run(until=50)) == {0: 10.5, 2: 20.5, 1: 30.5}


# preemption

def test_preempt_resume_restart_drop_and_not_preemptible():
    r = low_high("resume")[0].run(until=50)
    assert ends(r) == {1: 8.0, 0: 16.0}
    assert (3.0, "preempt", 0, "svc", None, '{"by": 1}') in rows(r)
    at3 = [x[1:3] for x in rows(r) if x[0] == 3.0]
    assert at3.index(("preempt", 0)) + 1 == at3.index(("release", 0))  # preempt, then its release
    assert ends(low_high("restart")[0].run(until=50)) == {1: 8.0, 0: 18.0}
    r = low_high("drop")[0].run(until=50)
    assert ends(r) == {1: 8.0} and ends(r, "drop") == {0: 3.0}
    assert (3.0, "exit", 0, "svc", "out", None) in rows(r)
    assert (3.0, "drop", 0, "svc", None, '{"reason": "preempted"}') in rows(r)
    assert ends(low_high(None)[0].run(until=50)) == {0: 11.0, 1: 16.0}


def test_no_preemption_without_preempt_or_with_equal_priority():
    assert ends(low_high("resume", hi_preempt=False)[0].run(until=50)) == {0: 11.0, 1: 16.0}
    assert ends(low_high("resume", hi_prio=0)[0].run(until=50)) == {0: 11.0, 1: 16.0}


def test_resume_after_two_preemptions_keeps_the_remaining_time():
    # high jobs of 2 arrive at 3 and 6. Low runs 1..3 (8 left), waits 3..5, runs 5..6 (7 left),
    # waits 6..8, then runs 8..15
    r = low_high("resume", extra_hi=2)[0].run(until=50)
    assert ends(r) == {1: 5.0, 2: 8.0, 0: 15.0}
    assert len(rows(r, ("preempt",))) == 2


def test_restart_samples_a_fresh_duration():
    calls = []
    m = Model()
    p = m.add(ResourcePool("p", 1))
    svc = m.add(Service("svc", p, lambda e, t: (calls.append(e.id), e.job)[1], priority=lambda e: e.prio,
                        preempt=True, on_preempted="restart"))
    chain(m, Source("lo", 1.0, limit=1, entity=lambda: Entity(prio=0, job=10.0)), svc, Sink("k"))
    hi = m.add(Source("hi", 3.0, limit=1, entity=lambda: Entity(prio=1, job=5.0)))
    m.connect(hi.out, svc.inp)
    m.run(until=50)
    assert calls == [0, 1, 0]


# remove()

def test_remove_waiting_in_service_and_blocked_after():
    m, svc = line(n=3, delay=5.0)
    at(m, 2.5, lambda: svc.remove(next(e for e in svc.contents if e.id == 1)))  # waiting
    r = m.run(until=30)
    assert (2.5, "drop", 1, "svc", None, '{"reason": "removed"}') in rows(r)
    assert ends(r) == {0: 6.0, 2: 11.0}

    m, svc = line(n=1, delay=5.0)
    at(m, 2.0, lambda: svc.remove(svc.contents[0]))  # in service
    r = m.run(until=30)
    assert rows(r)[-3:] == [(2.0, "release", 0, "svc", None, None), (2.0, "exit", 0, "svc", None, None),
                            (2.0, "drop", 0, "svc", None, '{"reason": "removed"}')]
    assert r.stats[("pool", "p", "utilization")].mean == pytest.approx(1.0 / 30)

    m = Model()
    p = m.add(ResourcePool("p", 2))
    svc = Service("svc", p, 1.0)
    chain(m, Source("src", 1.0, limit=2), svc, Delay("d", 10.0, capacity=1), Sink("k"))
    at(m, 5.0, lambda: svc.remove(svc.contents[0]))  # done at 3.0, units released, blocked on d
    r = m.run(until=30)
    assert rows(r, ("unblock", "drop")) == [(5.0, "unblock", 1, "svc", "out", '{"to": "d", "withdrawn": true}'),
                                            (5.0, "drop", 1, "svc", None, '{"reason": "removed"}')]


def test_remove_a_preempted_entity_waiting_to_resume():
    m, svc = low_high("resume")
    at(m, 4.0, lambda: svc.remove(next(e for e in svc.contents if e.id == 0)))
    r = m.run(until=50)
    assert ends(r) == {1: 8.0} and ends(r, "drop") == {0: 4.0}


# params and reset

def test_params_and_replication_reset():
    m, svc = line(priority=2, preempt=True, on_preempted="restart")
    r = m.run(until=20, replications=2)
    s = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "svc")
    assert (s["options"], s["delay"], s["priority"], s["preempt"], s["on_preempted"]) == (
        [{"p": 1}], 2.5, 2, True, "restart")
    assert rows(r, rep=0) == rows(r, rep=1)


# mutation-testing kills (phase 1.5.4)

def test_defaults_zero_delay_and_no_preemption():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("src", 1.0, limit=1), Service("svc", p), Sink("k"))
    assert ends(m.run(until=5)) == {0: 1.0}
    m = Model()
    p = m.add(ResourcePool("p", 1))
    svc = m.add(Service("svc", p, lambda e, t: e.job, priority=lambda e: e.prio, on_preempted="resume"))
    m.connect(svc.out, m.add(Sink("k")).inp)
    for name, at_t, prio, job in (("lo", 1.0, 0, 10.0), ("hi", 3.0, 1, 5.0)):
        s = m.add(Source(name, at_t, limit=1, entity=lambda prio=prio, job=job: Entity(prio=prio, job=job)))
        m.connect(s.out, svc.inp)
    assert not rows(m.run(until=30), ("preempt",))  # preempt defaults to False


# timeout (patience while waiting for a unit, F13)

def tline(n=3, delay=5.0, timeout=3.0, block=Service, **kw):
    m = Model()
    p = m.add(ResourcePool("p", 1))
    b = block("svc", p, delay, timeout=timeout, **kw) if block is Service else block("svc", p, timeout=timeout, **kw)
    chain(m, Source("src", 1.0, limit=n), b, Sink("k"))
    m.connect(b.timeout_out, m.add(Sink("gone", lost=True)).inp)
    return m, b


def test_timeout_port_only_when_set():
    p = ResourcePool("p", 1)
    assert [x.name for x in Service("s", p).outputs] == ["out"]
    assert [x.name for x in Service("s", p, timeout=1.0).outputs] == ["out", "timeout_out"]


def test_waiting_entity_times_out_and_a_grant_at_the_same_t_wins():
    m, svc = tline()
    r = m.run(until=30)
    # 0 holds the unit 1..6; 1 waits from 2 and leaves at 5; 2 would leave at 6 but 0 releases at 6
    assert [x for x in rows(r) if x[2] == 1 and x[0] == 5.0] == [
        (5.0, "exit", 1, "svc", "timeout_out", '{"reason": "timeout"}'),
        (5.0, "enter", 1, "gone", "inp", None),
        (5.0, "destroy", 1, "gone", None, '{"lost": true}')]
    assert ends(r) == {0: 6.0, 1: 5.0, 2: 11.0}
    assert not [x for x in rows(r) if x[2] == 1 and x[1] in ("seize", "release")]


def test_timeout_covers_only_the_first_grant():
    mm = Model()
    p = mm.add(ResourcePool("p", 1))
    svc = mm.add(Service("svc", p, lambda e, t: e.job, priority=lambda e: e.prio, preempt=True,
                         on_preempted="resume", timeout=1.0))
    mm.connect(svc.timeout_out, mm.add(Sink("gone")).inp)
    mm.connect(svc.out, mm.add(Sink("k")).inp)
    for sid, t, prio, job in [("lo", 1.0, 0, 10.0), ("hi", 3.0, 1, 5.0)]:
        s = mm.add(Source(sid, t, limit=1, entity=lambda prio=prio, job=job: Entity(prio=prio, job=job)))
        mm.connect(s.out, svc.inp)
    r = mm.run(until=50)
    assert ends(r) == {1: 8.0, 0: 16.0}  # 0 waits 3..8 after its preemption without timing out


def test_timeout_callable_gets_the_entity_and_removal_cancels_it():
    m, svc = tline(n=3, timeout=lambda e, t: 2.0 + e.id)
    r = m.run(until=30)
    assert ends(r) == {0: 6.0, 1: 5.0, 2: 11.0}
    m, svc = tline(n=2)
    at(m, 3.0, lambda: svc.remove(next(e for e in svc.contents if e.id == 1)))
    r = m.run(until=30)
    assert all(x[3] != "gone" for x in rows(r, ("enter",)))
    assert svc._patient == {}


def test_timeout_with_a_blocked_timeout_out_can_be_removed():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    svc = Service("svc", p, 10.0, timeout=1.0)
    chain(m, Source("src", 1.0, limit=3), svc, Sink("k"))
    m.connect(svc.timeout_out, m.add(Delay("d", 20.0, capacity=1)).inp)
    m.connect(m.blocks["d"].out, m.add(Sink("gone")).inp)
    at(m, 5.0, lambda: svc.remove(next(e for e in svc.contents if e.id == 2)))
    r = m.run(until=12)
    assert (4.0, "block", 2, "svc", "timeout_out", '{"to": "d"}') in rows(r)
    assert (5.0, "drop", 2, "svc", None, '{"reason": "removed"}') in rows(r)


def test_timeout_params_and_reset():
    m, svc = tline(n=3)
    r = m.run(until=30, replications=2)
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "svc")["timeout"] == 3.0
    assert rows(r, rep=0) == rows(r, rep=1)


# release="after_send" (F02)

def blocked_line(release, n=2, d_full="block"):
    m = Model()
    p = m.add(ResourcePool("p", 1))
    svc = Service("svc", p, 1.0, release=release)
    chain(m, Source("src", 1.0, limit=n), svc, Delay("d", 10.0, capacity=1, on_full=d_full), Sink("k"))
    return m, svc


def test_release_validation_and_params():
    with pytest.raises(ValueError, match="release must be one of"):
        Service("s", ResourcePool("p", 1), release="later")
    m, svc = blocked_line("after_send")
    r = m.run(until=20)
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "svc")["release"] == "after_send"


def test_after_send_keeps_the_unit_until_downstream_accepts():
    m, svc = blocked_line("after_send")
    r = m.run(until=20)
    # 0 served 1..2 and enters d; 1 served 2..3, blocked on d until 12, holding the unit
    assert [x for x in rows(r) if x[2] == 1 and x[1] != "create"] == [
        (2.0, "exit", 1, "src", "out", None), (2.0, "enter", 1, "svc", "inp", None),
        (2.0, "seize", 1, "svc", None, None), (3.0, "block", 1, "svc", "out", '{"to": "d"}'),
        (12.0, "unblock", 1, "svc", "out", '{"to": "d"}'), (12.0, "release", 1, "svc", None, None),
        (12.0, "exit", 1, "svc", "out", None), (12.0, "enter", 1, "d", "inp", None)]
    assert r.stats[("pool", "p", "mean_busy")].mean == pytest.approx(11.0 / 20)
    m, svc = blocked_line("before_send")
    r = m.run(until=20)
    assert (3.0, "release", 1, "svc", None, None) in rows(r)
    assert r.stats[("pool", "p", "mean_busy")].mean == pytest.approx(2.0 / 20)


def test_after_send_grants_the_freed_unit_to_the_next_waiting_entity():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("src", 1.0, limit=3), Service("svc", p, 1.0, release="after_send"),
          Delay("d", 10.0, capacity=1), Sink("k"))
    r = m.run(until=30)
    assert [(t, e) for t, k, e, *_ in rows(r, ("seize",))] == [(1.0, 0), (2.0, 1), (12.0, 2)]


def test_after_send_releases_before_a_drop_or_a_removal():
    m, svc = blocked_line("after_send", d_full="drop")
    r = m.run(until=20)
    assert [x for x in rows(r, ("release", "exit", "drop")) if x[0] == 3.0 and x[3] != "src"] == [
        (3.0, "release", 1, "svc", None, None), (3.0, "exit", 1, "svc", "out", None),
        (3.0, "drop", 1, "d", "inp", '{"from": "svc"}')]
    m, svc = blocked_line("after_send")
    at(m, 5.0, lambda: svc.remove(svc.contents[0]))
    r = m.run(until=20)
    assert [x[1] for x in rows(r) if x[0] == 5.0] == ["unblock", "release", "exit", "drop"]
    assert svc._held == {}


def test_a_blocked_holder_is_not_preempted():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    svc = m.add(Service("svc", p, lambda e, t: e.job, priority=lambda e: e.prio, preempt=True,
                        on_preempted="resume", release="after_send"))
    d = m.add(Delay("d", 10.0, capacity=1))
    chain(m, Source("lo", 1.0, limit=2, entity=lambda: Entity(prio=0, job=1.0)), svc, d, Sink("k"))
    m.connect(m.add(Source("hi", 4.0, limit=1, entity=lambda: Entity(prio=1, job=1.0))).out, svc.inp)
    r = m.run(until=40)
    assert not rows(r, ("preempt",))
    assert (12.0, "seize", 2, "svc", None, None) in rows(r)  # hi waits for the blocked holder


def test_release_a_list_keeps_only_those_pools_until_downstream_accepts():
    with pytest.raises(ValueError, match="non-empty list of pools"):
        Service("s", ResourcePool("p", 1), release=[])
    with pytest.raises(ValueError, match="non-empty list of pools"):
        Service("s", ResourcePool("p", 1), release=["p"])
    m = Model()
    mach, crew = m.add(ResourcePool("mach", 1)), m.add(ResourcePool("crew", 1))
    chain(m, Source("src", 1.0, limit=2), Service("svc", [mach, crew], 1.0, release=[mach]),
          Delay("d", 10.0, capacity=1), Sink("k"))
    r = m.run(until=20)
    rel = [(t, e, res) for t, k, e, res in rows(r, ("release",), cols=("t", "kind", "entity", "resource"))]
    assert rel == [(2.0, 0, "crew"), (2.0, 0, "mach"), (3.0, 1, "crew"), (12.0, 1, "mach")]
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "svc")["release"] == ["mach"]


def test_service_where_picks_units_by_attribute():
    m = Model()
    p = m.add(ResourcePool("p", 2, unit_attrs=lambda i: {"lang": ["en", "es"][i]}))
    svc = Service("svc", p, 2.0, where=lambda u, e: u.lang == e.lang)
    chain(m, Source("src", 1.0, limit=2, entity=lambda: Entity(lang="es")), svc, Sink("k"))
    r = m.run(until=20)
    assert [(t, u) for t, k, u in rows(r, ("seize",), cols=("t", "kind", "unit"))] == [(1.0, 1), (3.0, 1)]
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "svc")["where"] is not None
