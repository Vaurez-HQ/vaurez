"""Part D: zero and extreme values. Ledger: docs/adversarial/findings.md."""
import math
import subprocess
import sys
import textwrap

import pytest

from helpers import chain
from vz import Model, SimError, dist
from vz.blocks import Batch, Delay, Hold, Queue, SelectOutput, Service, Sink, Source, Split, Unbatch
from vz.resources import ResourcePool


def line(*blocks):
    m = Model()
    chain(m, *blocks)
    return m


def finishes(code, seconds=5):
    """Run `code` in a fresh interpreter; True if it ends in time, with its output."""
    try:
        p = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], capture_output=True, text=True,
                           timeout=seconds)
        return True, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return False, ""


@pytest.mark.xfail(strict=True, reason="D03: a zero-time cycle loops forever at one t with no diagnostic")
def test_zero_time_cycle_is_detected():
    done, out = finishes("""
        from vz import Model
        from vz.blocks import Delay, SelectOutput, Sink, Source
        m = Model()
        s, d = m.add(Source("s", 1, limit=1)), m.add(Delay("d", 0))
        so, k = m.add(SelectOutput("so", choose=lambda e, b: 0, n=2)), m.add(Sink("k"))
        m.connect(s.out, d.inp); m.connect(d.out, so.inp); m.connect(so.outs[0], d.inp); m.connect(so.outs[1], k.inp)
        m.run(10)
    """)
    assert done and "SimError" in out


@pytest.mark.xfail(strict=True, reason="D03: an unlimited zero interarrival never advances time")
def test_zero_interarrival_without_limit_is_detected():
    done, out = finishes("""
        from vz import Model
        from vz.blocks import Sink, Source
        m = Model()
        s, k = m.add(Source("s", 0)), m.add(Sink("k"))
        m.connect(s.out, k.inp)
        m.run(10)
    """)
    assert done and "SimError" in out


def test_zero_interarrival_with_limit_runs():
    r = line(Source("s", 0, limit=10_000), Delay("d", 0), Sink("k")).run(5)
    assert r.stats[("block", "k", "entries")].mean == 10_000
    assert set(r.trace.column("t").to_pylist()) == {0.0}


def test_capacity_one_everywhere():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("s", dist.expo(1), limit=200, capacity=1), Queue("q", capacity=1),
          Service("sv", p, dist.expo(1.2), capacity=1), Delay("d", dist.expo(1), capacity=1),
          Hold("h", capacity=1), Sink("k", capacity=1))
    r = m.run(1000)
    assert r.stats[("block", "k", "entries")].mean == 200


def test_huge_split_and_batch():
    m = Model()
    s, sp = m.add(Source("s", 1, limit=1)), m.add(Split("sp", 50_000))
    m.connect(s.out, sp.inp)
    m.connect(sp.out, m.add(Sink("k")).inp)
    m.connect(sp.clones_out, m.add(Sink("kc")).inp)
    assert m.run(5).stats[("block", "kc", "entries")].mean == 50_000
    r = line(Source("s", 0, limit=50_000), Batch("b", 50_000), Unbatch("u"), Sink("k")).run(5)
    assert r.stats[("block", "k", "entries")].mean == 50_000


def test_batch_that_never_fills_keeps_members():
    r = line(Source("s", 1, limit=10), Batch("b", 10**9), Sink("k")).run(50)
    assert r.stats[("block", "b", "entries")].mean == 10
    assert r.stats[("block", "k", "entries")].mean == 0


def test_limit_zero_creates_nothing():
    r = line(Source("s", 1, limit=0), Sink("k")).run(10)
    assert r.stats[("block", "k", "entries")].mean == 0


@pytest.mark.xfail(strict=True, reason="D17: a negative limit is accepted and creates nothing")
def test_negative_limit_is_refused():
    with pytest.raises(ValueError):
        Source("s", 1, limit=-3)


@pytest.mark.xfail(strict=True, reason="D17: capacity=True is accepted as 1")
def test_bool_capacity_is_refused():
    with pytest.raises(ValueError):
        Delay("d", 1, capacity=True)


@pytest.mark.xfail(strict=True, reason="D17: a float replication count fails with a raw TypeError")
def test_float_replications_is_a_clear_error():
    with pytest.raises(ValueError, match="replications"):
        line(Source("s", 1, limit=3), Sink("k")).run(10, replications=2.5)


@pytest.mark.parametrize("until", [1e-300, 1e308, math.inf])
def test_tiny_huge_and_infinite_horizon(until):
    r = line(Source("s", 1, limit=5), Delay("d", 1e300), Sink("k")).run(until)
    assert r.stats[("block", "s", "entries")].mean == (0 if until < 1 else 5)


@pytest.mark.parametrize("until", [0, -1, math.nan])
def test_bad_horizon_is_refused(until):
    with pytest.raises(ValueError, match="warmup < until"):
        line(Source("s", 1), Sink("k")).run(until)


def test_warmup_just_below_until():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("s", dist.expo(1)), Service("sv", p, dist.expo(0.8)), Sink("k"))
    st = m.run(1000, warmup=math.nextafter(1000, 0), replications=3).stats
    assert st[("system", "", "created")].mean == 0
    assert math.isfinite(st[("system", "", "mean_in_system")].mean)
    assert st[("system", "", "mean_time_in_system")].n == 0  # no data, not a crash


def test_infinite_delay_in_a_service():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("s", 1, limit=3), Service("sv", p, math.inf), Sink("k"))
    r = m.run(20)
    assert r.stats[("block", "sv", "entries")].mean == 3
