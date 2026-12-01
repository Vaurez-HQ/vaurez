"""Preemption counts and Service station states (F16, F03)."""
import pytest

from helpers import chain
from vz import Entity, Model
from vz.blocks import Service, Sink, Source
from vz.resources import ResourcePool


def shares(st, b):
    return {s: st[("block", b, f"share_{s}")].mean for s in ("busy", "blocked", "down", "waiting", "starved")}


def test_two_station_line_golden_states():
    m = Model()
    p1, p2 = m.add(ResourcePool("p1", 1)), m.add(ResourcePool("p2", 1))
    chain(m, Source("src", 1.0, limit=3), Service("s1", p1, 2.0), Service("s2", p2, 3.0, capacity=1), Sink("k"))
    st = m.run(until=20).stats
    # s1: starved 0..1, busy 1..7 (jobs 1..3, 3..5, 5..7; 1 is blocked 5..6 while 2 works),
    # blocked 7..9 (2 waits for s2), starved 9..20. s2: starved 0..3, busy 3..12, starved 12..20.
    assert shares(st, "s1") == pytest.approx({"busy": 0.3, "blocked": 0.1, "down": 0, "waiting": 0, "starved": 0.6})
    assert shares(st, "s2") == pytest.approx({"busy": 0.45, "blocked": 0, "down": 0, "waiting": 0, "starved": 0.55})


def test_down_and_waiting_states():
    m = Model()
    p = m.add(ResourcePool("p", 1, failures=(2.0, 3.0)))
    chain(m, Source("src", 100.0, limit=1), Service("s", p, 1.0), Sink("k"))
    st = m.run(until=10).stats  # fails at 2, repaired 5, fails 7, repaired 10
    assert shares(st, "s") == pytest.approx({"busy": 0, "blocked": 0, "down": 0.6, "waiting": 0, "starved": 0.4})
    m = Model()
    crew = m.add(ResourcePool("crew", 1))
    chain(m, Source("a", 1.0, limit=1), Service("hog", crew, 5.0), Sink("k0"))
    chain(m, Source("b", 2.0, limit=1), Service("s", crew, 1.0), Sink("k1"))
    st = m.run(until=10).stats  # s waits for the crew 2..6, works 6..7
    assert shares(st, "s") == pytest.approx({"busy": 0.1, "blocked": 0, "down": 0, "waiting": 0.4, "starved": 0.5})


def test_preemptions_count_events_not_unit_rows():
    m = Model()
    p = m.add(ResourcePool("p", 2))
    svc = m.add(Service("svc", {p: 2}, lambda e, t: e.job, priority=lambda e: e.prio, preempt=True,
                        on_preempted="resume"))
    chain(m, Source("lo", 1.0, limit=1, entity=lambda: Entity(prio=0, job=10.0)), svc, Sink("k"))
    m.connect(m.add(Source("hi", 3.0, limit=1, entity=lambda: Entity(prio=1, job=1.0))).out, svc.inp)
    r = m.run(until=30)
    assert sum(1 for x in r.trace.column("kind").to_pylist() if x == "preempt") == 2
    assert r.stats[("block", "svc", "preemptions")].mean == 1
