"""What every block inherits from Block: validation, capacity, on_full (block, drop, reroute,
callable), accept, hooks, remove(), drain order, and params(). Delay stands in as the concrete
block; per-block files test their own overrides."""
import math

import pytest

from helpers import at, chain, rows
from vz import Model, SimError
from vz.blocks import Delay, Sink, Source


def line(n=3, until=20, **dkw):
    """Source every 1.0 (n entities) -> Delay 2.5, capacity 1 -> Sink."""
    m = Model()
    src, d, k = chain(m, Source("src", 1.0, limit=n), Delay("d", 2.5, capacity=1, **dkw), Sink("k"))
    return m, src, d, k


# validation

@pytest.mark.parametrize("bad", ["", None, 3])
def test_id_must_be_a_non_empty_string(bad):
    with pytest.raises(ValueError, match="non-empty string"):
        Delay(bad, 1.0)


@pytest.mark.parametrize("cap", [0, 0.5, -1, math.nan])
def test_capacity_must_be_at_least_one(cap):
    with pytest.raises(ValueError, match="capacity must be >= 1"):
        Delay("d", 1.0, capacity=cap)


def test_on_full_must_be_a_policy():
    with pytest.raises(ValueError, match="on_full must be one of"):
        Delay("d", 1.0, on_full="reject")


# capacity and on_full

def test_full_block_blocks_upstream_until_space_frees():
    m, *_ = line()
    r = m.run(until=20)
    assert rows(r, ("block", "unblock")) == [
        (2.0, "block", 1, "src", "out", '{"to": "d"}'),
        (3.5, "unblock", 1, "src", "out", '{"to": "d"}'),
        (4.5, "block", 2, "src", "out", '{"to": "d"}'),
        (6.0, "unblock", 2, "src", "out", '{"to": "d"}'),
    ]
    assert [t for t, k, *_ in rows(r, ("destroy",))] == [3.5, 6.0, 8.5]


def test_on_full_drop_loses_the_entity_at_the_full_block():
    m, *_ = line(on_full="drop")
    r = m.run(until=20)
    assert rows(r, ("drop",)) == [(2.0, "drop", 1, "d", "inp", '{"from": "src"}'),
                                  (3.0, "drop", 2, "d", "inp", '{"from": "src"}')]
    assert rows(r, ("exit",))[:2] == [(1.0, "exit", 0, "src", "out", None), (2.0, "exit", 1, "src", "out", None)]
    st = r.stats
    assert st[("block", "d", "drops")].mean == 2 and st[("system", "", "dropped")].mean == 2


def test_on_full_inport_reroutes_with_a_marker():
    m = Model()
    over = m.add(Sink("over"))
    chain(m, Source("src", 1.0, limit=3), Delay("d", 2.5, capacity=1, on_full=over.inp), Sink("k"))
    r = m.run(until=20)
    assert rows(r, ("enter",), cols=("t", "kind", "entity", "block", "data")) == [
        (1.0, "enter", 0, "d", None),
        (2.0, "enter", 1, "over", '{"rerouted_from": "d"}'),
        (3.0, "enter", 2, "over", '{"rerouted_from": "d"}'),
        (3.5, "enter", 0, "k", None),
    ]


def test_on_full_callable_with_rng_picks_per_entity():
    m = Model()
    over = m.add(Sink("over"))
    seen = []

    def policy(e, b, rng):
        seen.append((e.id, b.id, type(rng).__name__))
        return over.inp if e.id == 1 else "drop"

    chain(m, Source("src", 1.0, limit=3), Delay("d", 2.5, capacity=1, on_full=policy), Sink("k"))
    r = m.run(until=20)
    assert seen == [(1, "d", "Random"), (2, "d", "Random")]
    assert (2.0, "enter", 1, "over", "inp", '{"rerouted_from": "d"}') in rows(r)
    assert (3.0, "drop", 2, "d", "inp", '{"from": "src"}') in rows(r)


def test_on_full_callable_returning_garbage_raises():
    m, *_ = line(on_full=lambda e, b: 42)
    with pytest.raises(SimError, match="on_full returned 42"):
        m.run(until=20)


def test_reroute_cycle_raises():
    m = Model()
    a = Delay("a", 10.0, capacity=1)
    b = Delay("b", 10.0, capacity=1)
    a.on_full, b.on_full = b.inp, a.inp
    src = m.add(Source("src", 1.0, limit=3))
    m.add(a), m.add(b)
    m.connect(src.out, a.inp)
    m.connect(a.out, b.inp)
    m.connect(b.out, m.add(Sink("k")).inp)
    with pytest.raises(SimError, match="reroute cycle"):
        m.run(until=20)


# accept

def test_accept_refusal_goes_through_on_full():
    m = Model()
    chain(m, Source("src", 1.0, limit=3), Delay("d", 2.5, accept=lambda e, b: e.id != 1, on_full="drop"), Sink("k"))
    r = m.run(until=20)
    assert rows(r, ("drop",)) == [(2.0, "drop", 1, "d", "inp", '{"from": "src"}')]
    assert [e for _, _, e, *_ in rows(r, ("destroy",))] == [0, 2]


def test_accept_refusal_with_block_waits_until_space_frees_and_accept_holds():
    flag = {"ok": False}
    m, src, d, k = line(n=2, accept=lambda e, b: flag["ok"] or e.id == 0)
    at(m, 7.0, lambda: (flag.update(ok=True), d._space_freed()))
    r = m.run(until=20)
    # entity 1 offered at 2.0, refused; the re-check at 3.5 (space freed) still refuses; at 7 it enters
    assert (2.0, "block", 1, "src", "out", '{"to": "d"}') in rows(r)
    assert (7.0, "enter", 1, "d", "inp", None) in rows(r)


# hooks

def test_hooks_get_entity_and_block_in_order():
    calls = []
    m = Model()
    chain(m, Source("src", 1.0, limit=2, on_blocked=lambda e, b, to: calls.append(("blocked", e.id, b.id, to.id))),
          Delay("d", 2.5, capacity=1, on_enter=lambda e, b: calls.append(("enter", e.id, b.id, b.now)),
                on_exit=lambda e, b: calls.append(("exit", e.id, b.id, b.now))),
          Sink("k"))
    m.run(until=20)
    assert calls == [("enter", 0, "d", 1.0), ("blocked", 1, "src", "d"), ("exit", 0, "d", 3.5),
                     ("enter", 1, "d", 3.5), ("exit", 1, "d", 6.0)]


def test_on_exit_runs_for_drops_and_removals():
    calls = []
    m, src, d, k = line(n=1, on_exit=lambda e, b: calls.append((e.id, b.now)))
    at(m, 2.0, lambda: d.remove(d.contents[0]))
    m.run(until=20)
    assert calls == [(0, 2.0)]


# remove()

def test_remove_mid_delay_loses_the_entity_and_cancels_its_timer():
    m, src, d, k = line(n=1)
    at(m, 2.0, lambda: d.remove(d.contents[0]))
    r = m.run(until=20)
    assert rows(r, ("exit", "drop", "destroy"))[1:] == [
        (2.0, "exit", 0, "d", None, None), (2.0, "drop", 0, "d", None, '{"reason": "removed"}')]
    assert r.stats[("block", "k", "entries")].mean == 0


def test_remove_to_an_inport_moves_the_entity():
    m, src, d, k = line(n=1)
    side = m.add(Sink("side"))
    at(m, 2.0, lambda: d.remove(d.contents[0], to=side.inp))
    r = m.run(until=20)
    assert rows(r, ("exit", "enter"))[-2:] == [(2.0, "exit", 0, "d", None, None), (2.0, "enter", 0, "side", "inp", None)]


def test_remove_to_a_refusing_blocking_target_raises():
    m, src, d, k = line(n=1)
    full = m.add(Sink("full", accept=lambda e, b: False))
    at(m, 2.0, lambda: d.remove(d.contents[0], to=full.inp))
    with pytest.raises(SimError, match="on_full is 'block'"):
        m.run(until=20)


def test_remove_of_an_entity_not_in_the_block_raises():
    m, src, d, k = line(n=2)
    other = m.add(Delay("other", 1.0))
    m.connect(other.out, m.add(Sink("k2")).inp)
    at(m, 1.5, lambda: other.remove(d.contents[0]))
    with pytest.raises(SimError, match="not in this block"):
        m.run(until=20)


def test_remove_frees_space_for_a_blocked_upstream_offer():
    m, src, d, k = line(n=2)
    at(m, 2.2, lambda: d.remove(d.contents[0]))
    r = m.run(until=20)
    assert (2.2, "unblock", 1, "src", "out", '{"to": "d"}') in rows(r)
    assert (2.2, "enter", 1, "d", "inp", None) in rows(r)
    assert (4.7, "destroy", 1, "k", None, None) in rows(r)


def test_remove_of_an_entity_blocked_on_its_way_out_withdraws_its_offer():
    # entity 0 holds d2 from 2.0 to 12.0; entity 1 finishes d at 3.0 and blocks on its way out
    m = Model()
    src, d, d2, k = chain(m, Source("src", 1.0, limit=2), Delay("d", 1.0), Delay("d2", 10.0, capacity=1), Sink("k"))
    at(m, 4.0, lambda: d.remove(d.contents[0]))
    r = m.run(until=20)
    assert rows(r, ("unblock", "drop")) == [
        (4.0, "unblock", 1, "d", "out", '{"to": "d2", "withdrawn": true}'),
        (4.0, "drop", 1, "d", None, '{"reason": "removed"}')]


# drain order

def test_blocked_offers_drain_oldest_first_across_upstreams():
    m = Model()
    a = m.add(Source("a", 1.0, limit=2))
    b = m.add(Source("b", 1.5, limit=1))
    d = m.add(Delay("d", 5.0, capacity=1))
    m.connect(a.out, d.inp)
    m.connect(b.out, d.inp)
    m.connect(d.out, m.add(Sink("k")).inp)
    r = m.run(until=30)
    # a#0 enters at 1; b#1 blocks at 1.5; a#2 blocks at 2; b's offer is older, so it goes first
    assert [e for t, k, e, blk, *_ in rows(r, ("enter",)) if blk == "d"] == [0, 1, 2]


# params

def test_params_in_trace_header():
    m, *_ = line(accept=None)
    r = m.run(until=5)
    d = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "d")
    assert (d["capacity"], d["on_full"], d["accept"], d["type"]) == (1, "block", None, "Delay")
    m = Model()
    chain(m, Source("src", 1.0, limit=1), Delay("d", 1.0), Sink("k"))
    d = next(b for b in m.run(until=5).meta["graph"]["blocks"] if b["id"] == "d")
    assert d["capacity"] is None


def test_port_and_traced_reprs():
    from vz import Entity, traced
    d = Delay("d", 1.0)
    assert (repr(d.inp), repr(d.out)) == ("d.inp", "d.out")

    class P(Entity):
        color = traced("red")
    assert isinstance(P.color, traced) and P().color == "red"
