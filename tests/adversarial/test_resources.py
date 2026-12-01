"""Part D: resource attacks. Ledger: docs/adversarial/findings.md."""
import math

import pytest

from helpers import chain, rows
from vz import Model, SimError
from vz.blocks import Custom, Delay, Release, Seize, Service, Sink, Source
from vz.resources import ResourcePool


def once(t0):
    """Interarrival for a Source with limit=1 that arrives at t0."""
    return lambda e, t: t0 if t == 0 else math.inf


def test_preemption_chain_resumes_in_reverse():
    """C holds, B preempts C, A preempts B; then A finishes, B resumes, then C."""
    m = Model()
    p = m.add(ResourcePool("p", 1))
    for i, (t0, pr) in enumerate([(0.0, 1), (1.0, 2), (2.0, 3)]):
        s = m.add(Source(f"s{i}", once(t0), limit=1))
        sv = m.add(Service(f"sv{i}", p, 10, priority=pr, preempt=True, on_preempted="resume"))
        m.connect(s.out, sv.inp)
        m.connect(sv.out, m.add(Sink(f"k{i}")).inp)
    got = [(t, k, b) for t, k, e, b, *_ in rows(m.run(100), {"seize", "preempt", "release"})]
    assert got == [(0.0, "seize", "sv0"), (1.0, "preempt", "sv0"), (1.0, "release", "sv0"), (1.0, "seize", "sv1"),
                   (2.0, "preempt", "sv1"), (2.0, "release", "sv1"), (2.0, "seize", "sv2"),
                   (12.0, "release", "sv2"), (12.0, "seize", "sv1"), (21.0, "release", "sv1"),
                   (21.0, "seize", "sv0"), (30.0, "release", "sv0")]


def test_seize_holders_are_not_preempted():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    s1, sz, d, rl = (m.add(x) for x in (Source("s1", once(0.0), limit=1), Seize("sz", p), Delay("d", 5), Release("rl")))
    s2, sv = m.add(Source("s2", once(1.0), limit=1)), m.add(Service("sv", p, 1, priority=9, preempt=True))
    for a, b in ((s1.out, sz.inp), (sz.out, d.inp), (d.out, rl.inp), (rl.out, m.add(Sink("k1")).inp),
                 (s2.out, sv.inp), (sv.out, m.add(Sink("k2")).inp)):
        m.connect(a, b)
    seizes = [(t, b) for t, k, e, b, *_ in rows(m.run(20), {"seize"})]
    assert seizes == [(0.0, "sz"), (5.0, "sv")]


def test_schedule_to_zero_while_all_busy_and_requests_wait():
    """Busy units finish their task; nobody new is served until capacity returns at t=20."""
    m = Model()
    p = m.add(ResourcePool("p", schedule=[(0, 2), (5, 0), (20, 2)]))
    chain(m, Source("s", 1, limit=6), Service("sv", p, 7), Sink("k"))
    seizes = [t for t, *_ in rows(m.run(100), {"seize"})]
    assert seizes == [1.0, 2.0, 20.0, 20.0, 27.0, 27.0]


def test_failure_exactly_at_release_fails_before_regrant():
    m = Model()
    p = m.add(ResourcePool("p", 1, failures=(4.0, 1.0)))
    chain(m, Source("s", lambda e, t: 0.0 if t == 0 else 4.0, limit=2), Service("sv", p, 4.0), Sink("k"))
    got = [(t, k) for t, k, *_ in rows(m.run(12), {"seize", "release", "fail", "repair"})]
    assert got[:6] == [(0.0, "seize"), (4.0, "release"), (4.0, "fail"), (5.0, "repair"), (5.0, "seize"),
                       (9.0, "release")]


def test_busy_clock_failure_at_release():
    m = Model()
    p = m.add(ResourcePool("p", 1, failures=(4.0, 1.0), clock="busy"))
    chain(m, Source("s", 1, limit=5), Service("sv", p, 2.0), Sink("k"))
    assert m.run(40).stats[("block", "k", "entries")].mean == 5


def test_alternatives_that_all_share_one_pool():
    m = Model()
    p, q = m.add(ResourcePool("p", 2)), m.add(ResourcePool("q", 1))
    chain(m, Source("s", 0.5, limit=20), Service("sv", alternatives=[{p: 2}, {p: 1, q: 1}, p, [p, p]], delay=1.5),
          Sink("k"))
    assert m.run(100).stats[("block", "k", "entries")].mean == 20


@pytest.mark.xfail(strict=True, reason="D08: asking for more units than the pool ever has waits forever, silently")
def test_quantity_above_pool_size_is_refused():
    m = Model()
    p = m.add(ResourcePool("p", 2))
    chain(m, Source("s", 1, limit=3), Service("sv", {p: 3}, 1), Sink("k"))
    with pytest.raises(SimError, match="sv: "):
        m.run(100)


def test_quantity_reached_only_on_a_later_shift_is_fine():
    m = Model()
    p = m.add(ResourcePool("p", schedule=[(0, 1), (10, 2)]))
    chain(m, Source("s", 1, limit=3), Service("sv", {p: 2}, 1), Sink("k"))
    assert m.run(100).stats[("block", "k", "entries")].mean == 3


@pytest.mark.xfail(strict=True, reason="D09: a hold-and-wait deadlock ends the run silently (decision needed)")
def test_hold_and_wait_deadlock_is_reported():
    m = Model()
    a, b = m.add(ResourcePool("a", 1)), m.add(ResourcePool("b", 1))
    for i, (x, y) in enumerate([(a, b), (b, a)]):
        chain(m, Source(f"s{i}", once(0.0), limit=1), Seize(f"z{i}a", x), Delay(f"d{i}", 1), Seize(f"z{i}b", y),
              Release(f"r{i}"), Sink(f"k{i}"))
    with pytest.raises(SimError, match="deadlock"):
        m.run(100)


def test_releasing_a_unit_twice_is_a_clear_error():
    m = Model()
    p = m.add(ResourcePool("p", 1))

    def proc(b, e, port):
        units = yield b.request(e, p)
        b.release(e, units)
        b.release(e, units)
        yield b.send(e)
    chain(m, Source("s", 1, limit=1), Custom("c", proc), Sink("k"))
    with pytest.raises(SimError, match="c: .* which it does not hold"):
        m.run(10)


def test_requesting_a_pool_of_another_model_is_a_clear_error():
    m = Model()
    p = ResourcePool("p", 1)

    def proc(b, e, port):
        yield b.request(e, p)
        yield b.send(e)
    chain(m, Source("s", 1, limit=1), Custom("c", proc), Sink("k"))
    with pytest.raises(SimError, match="pool 'p' was not added"):
        m.run(10)


def test_a_pool_belongs_to_one_model():
    p = ResourcePool("p", 1)
    Model().add(p)
    with pytest.raises(ValueError, match="already belongs"):
        Model().add(p)
