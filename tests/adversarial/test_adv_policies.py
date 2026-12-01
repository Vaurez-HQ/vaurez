"""Part D: pathological user policies. Ledger: docs/adversarial/findings.md."""
import math

import pytest

from helpers import at, chain
from vz import Model, SimError
from vz.blocks import Delay, Hold, Queue, SelectOutput, Service, Sink, Source
from vz.resources import ResourcePool


def line(*blocks, seed=0):
    m = Model(seed=seed)
    chain(m, *blocks)
    return m


def test_discipline_returning_a_stranger_is_a_clear_error():
    m = line(Source("s", 1, limit=5), Queue("q", discipline=lambda es, q: 3), Delay("d", 3, capacity=1), Sink("k"))
    with pytest.raises(SimError, match="q: discipline returned 3"):
        m.run(50)


def test_discipline_mutating_its_list_is_harmless():
    def pick(es, q):
        e = es[0]
        es.clear()  # a copy: the queue is untouched
        return e
    r = line(Source("s", 1, limit=6), Queue("q", discipline=pick), Delay("d", 3, capacity=1), Sink("k")).run(50)
    assert r.stats[("block", "k", "entries")].mean == 6


@pytest.mark.xfail(strict=True, reason="D20: contents is a public mutable list; mutating it desyncs live state silently")
def test_discipline_mutating_queue_contents_is_refused():
    def pick(es, q):
        if len(q.contents) > 2:
            q.contents.pop()
        return es[0]
    m = line(Source("s", 1, limit=6), Queue("q", discipline=pick), Delay("d", 3, capacity=1), Sink("k"))
    with pytest.raises((SimError, AttributeError, TypeError)):
        m.run(50)


@pytest.mark.xfail(strict=True, reason="D06: a user callable's exception carries no block id or time")
def test_raising_callable_names_block_and_time():
    m = line(Source("s", 1, limit=5), Queue("q", discipline=lambda es, q: 1 / 0), Delay("d", 3, capacity=1), Sink("k"))
    with pytest.raises(ZeroDivisionError) as ei:
        m.run(50)
    assert any("q" in n and "t=" in n for n in getattr(ei.value, "__notes__", []))


def test_choose_returning_a_float_is_a_clear_error():
    m = Model()
    s, so = m.add(Source("s", 1, limit=3)), m.add(SelectOutput("so", choose=lambda e, b: 1.0, n=2))
    m.connect(s.out, so.inp)
    m.connect(so.outs[0], m.add(Sink("k0")).inp)
    m.connect(so.outs[1], m.add(Sink("k1")).inp)
    with pytest.raises(SimError, match="so: choose returned 1.0"):
        m.run(10)


@pytest.mark.xfail(strict=True, reason="D17: choose returning True is taken as output 1")
def test_choose_returning_a_bool_is_refused():
    m = Model()
    s, so = m.add(Source("s", 1, limit=3)), m.add(SelectOutput("so", choose=lambda e, b: True, n=2))
    m.connect(s.out, so.inp)
    m.connect(so.outs[0], m.add(Sink("k0")).inp)
    m.connect(so.outs[1], m.add(Sink("k1")).inp)
    with pytest.raises(SimError):
        m.run(10)


def test_reroute_cycle_of_three_is_detected():
    m = Model()
    s = m.add(Source("s", 1, limit=5))
    a, b, c = (m.add(Delay(x, 100, capacity=1)) for x in "abc")
    a.on_full, b.on_full, c.on_full = b.inp, c.inp, a.inp
    m.connect(s.out, a.inp)
    for x in (a, b, c):
        m.connect(x.out, m.add(Sink(f"k{x.id}")).inp)
    with pytest.raises(SimError, match="reroute cycle"):
        m.run(200)


def test_on_full_returning_garbage_is_a_clear_error():
    m = line(Source("s", 1, limit=3), Delay("d", 5, capacity=1, on_full=lambda e, b: "explode"), Sink("k"))
    with pytest.raises(SimError, match="on_full returned 'explode'"):
        m.run(20)


def test_accept_that_flips_per_call_keeps_invariants():
    n = [0]

    def acc(e, b):
        n[0] += 1
        return n[0] % 2 == 0
    m = Model()
    s, so = m.add(Source("s", 0.5, limit=20)), m.add(SelectOutput("so", policy="first_free", n=2))
    d0, d1 = m.add(Delay("d0", 3, capacity=1, accept=acc)), m.add(Delay("d1", 3, capacity=1))
    m.connect(s.out, so.inp)
    m.connect(so.outs[0], d0.inp)
    m.connect(so.outs[1], d1.inp)
    m.connect(d0.out, m.add(Sink("k0")).inp)
    m.connect(d1.out, m.add(Sink("k1")).inp)
    m.run(200)  # invariants via conftest


@pytest.mark.xfail(strict=True, reason="D04: a refused offer is re-checked only when the block frees space")
def test_refused_offer_is_rechecked_at_signal():
    ok = {"v": False}
    m = line(Source("s", 1, limit=3), Delay("d", 1, accept=lambda e, b: ok["v"]), Sink("k"))

    def flip():
        ok["v"] = True
        m.signal()
    at(m, 10, flip)
    r = m.run(50)
    assert r.stats[("block", "k", "entries")].mean == 3


@pytest.mark.xfail(strict=True, reason="D07: a non-number priority fails deep in the dispatcher sort")
def test_non_number_priority_is_a_clear_error():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("s", 1, limit=5), Service("sv", p, 3, priority=lambda e: "high"), Sink("k"))
    with pytest.raises(SimError, match="sv: priority"):
        m.run(50)


def test_where_returning_none_never_matches():
    """Defined: where's result is read as a bool, so None means no unit fits and nothing is served."""
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("s", 1, limit=5), Service("sv", p, 3, where=lambda u, e: None), Sink("k"))
    assert m.run(50).stats[("block", "k", "entries")].mean == 0


def test_hold_condition_that_raises_surfaces_at_setup():
    m = line(Source("s", 1, limit=5), Hold("h", condition=lambda b: 1 / 0), Sink("k"))
    with pytest.raises(ZeroDivisionError):
        m.run(10)


@pytest.mark.parametrize("value", [math.nan, -1.0, None, "2"])
def test_bad_sampled_delay_is_a_clear_error(value):
    m = line(Source("s", 1, limit=3), Delay("d", lambda e, t: value), Sink("k"))
    with pytest.raises(SimError, match="d: "):
        m.run(20)


def test_nan_interarrival_is_a_clear_error():
    m = line(Source("s", lambda e, t: math.nan, limit=3), Sink("k"))
    with pytest.raises(SimError, match="s: "):
        m.run(20)


def test_infinite_delay_holds_forever():
    """Defined: an infinite delay is allowed; the entity never leaves."""
    r = line(Source("s", 1, limit=3), Delay("d", math.inf), Sink("k")).run(20)
    assert r.stats[("block", "d", "entries")].mean == 3
    assert r.stats[("block", "k", "entries")].mean == 0


def test_invariants_reject_nan_time():
    import pyarrow as pa

    from vz.invariants import InvariantError, check
    t = line(Source("s", 1, limit=1), Sink("k")).run(5).trace
    times = t.column("t").to_pylist()
    times[-1] = math.nan
    with pytest.raises(InvariantError, match="NaN"):
        check(t.set_column(t.schema.get_field_index("t"), t.schema.field("t"), pa.array(times)))
