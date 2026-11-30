"""Hold and Wait on their own: gate state and rows, open/close/toggle, conditions at start and at
model.signal(), draining, zero-time passage, free/free_all, timeouts (stale timers), the
condition evaluation order, remove(), stats, params, reset."""
import pytest

from helpers import at, chain, rows
from vz import Model, dist
from vz.blocks import Delay, Hold, Queue, Sink, Source, Wait


def gate_rows(r):
    return [(t, d) for t, k, e, b, p, d in rows(r, ("gate",))]


def hline(hold, n=3, until=30, reps=1):
    m = Model()
    chain(m, Source("src", 1.0, limit=n), Queue("q"), hold, Sink("k"))
    return m


def passed(r, b="h"):
    return [(t, e) for t, k, e, blk, *_ in rows(r, ("exit",)) if blk == b]


# Hold

def test_hold_on_full_is_fixed():
    with pytest.raises(ValueError, match="on_full is fixed"):
        Hold("h", on_full="drop")


def test_open_hold_passes_in_zero_time_and_records_its_state_at_start():
    r = hline(Hold("h")).run(until=10)
    assert gate_rows(r) == [(0.0, '{"open": true}')]
    assert passed(r) == [(1.0, 0), (2.0, 1), (3.0, 2)]


def test_closed_hold_blocks_upstream_and_opening_drains_everything():
    h = Hold("h", open=False)
    m = hline(h)
    at(m, 5.0, h.open)
    r = m.run(until=10)
    assert gate_rows(r) == [(0.0, '{"open": false}'), (5.0, '{"open": true}')]
    assert passed(r) == [(5.0, 0), (5.0, 1), (5.0, 2)]


def test_close_and_toggle_and_no_row_when_state_is_unchanged():
    h = Hold("h")
    m = hline(h, n=4)
    at(m, 1.5, h.close)
    at(m, 1.6, h.close)  # no change, no row
    at(m, 2.5, h.toggle)
    at(m, 3.5, h.toggle)
    r = m.run(until=10)
    assert gate_rows(r) == [(0.0, '{"open": true}'), (1.5, '{"open": false}'), (2.5, '{"open": true}'),
                            (3.5, '{"open": false}')]
    assert passed(r) == [(1.0, 0), (2.5, 1), (3.0, 2)]


def test_condition_sets_the_start_state_and_is_rechecked_at_signal():
    flag = {"open": False}
    h = Hold("h", condition=lambda b, rng: flag["open"])
    m = hline(h)
    at(m, 4.0, lambda: (flag.update(open=True), m.signal()))
    r = m.run(until=10)
    assert gate_rows(r) == [(0.0, '{"open": false}'), (4.0, '{"open": true}')]
    assert passed(r)[0] == (4.0, 0)


def test_condition_is_never_polled():
    flag = {"open": False}
    m = hline(Hold("h", condition=lambda b: flag["open"]))
    at(m, 4.0, lambda: flag.update(open=True))  # no signal
    assert passed(m.run(until=10)) == []


def test_fraction_open_stat_and_capacity():
    h = Hold("h")
    m = hline(h)
    at(m, 5.0, h.close)
    st = m.run(until=10).stats
    assert st[("block", "h", "fraction_open")].mean == pytest.approx(0.5)
    m = Model()
    chain(m, Source("src", 1.0, limit=3), Hold("h", capacity=1), Delay("d", 10.0, capacity=1), Sink("k"))
    r = m.run(until=30)
    assert (2.0, "block", 1, "h", "out", '{"to": "d"}') in rows(r)
    assert (3.0, "block", 2, "src", "out", '{"to": "h"}') in rows(r)


def test_remove_an_entity_inside_a_hold():
    m = Model()
    h = Hold("h")
    chain(m, Source("src", 1.0, limit=2), h, Delay("d", 10.0, capacity=1), Sink("k"))
    at(m, 3.0, lambda: h.remove(h.contents[0]))
    r = m.run(until=30)
    assert rows(r, ("drop",)) == [(3.0, "drop", 1, "h", None, '{"reason": "removed"}')]


def test_hold_params_and_reset():
    h = Hold("h", open=False)
    m = hline(h)
    at(m, 2.0, h.open)
    r = m.run(until=10, replications=2)
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "h")["gate"] == {"open": False, "condition": None}
    assert gate_rows(r) == [(0.0, '{"open": false}'), (2.0, '{"open": true}')]
    assert rows(r, rep=0) == rows(r, rep=1)


# Wait

def wline(w, n=3, downstream=None):
    m = Model()
    chain(m, Source("src", 1.0, limit=n), w, *(downstream or []), Sink("k"))
    if hasattr(w, "timeout_out"):
        m.connect(w.timeout_out, m.add(Sink("gone", lost=True)).inp)
    return m


def test_wait_ports():
    assert [p.name for p in Wait("w").outputs] == ["out"]
    assert [p.name for p in Wait("w", timeout=1.0).outputs] == ["out", "timeout_out"]


def test_entities_wait_until_freed_one_or_all():
    w = Wait("w")
    m = wline(w)
    at(m, 2.5, lambda: w.free(w.contents[1]))
    at(m, 6.0, w.free_all)
    r = m.run(until=10)
    assert passed(r, "w") == [(2.5, 1), (6.0, 0), (6.0, 2)]


def test_free_twice_and_free_of_a_freed_entity_are_no_ops():
    w = Wait("w")
    m = wline(w, n=2, downstream=[Delay("d", 10.0, capacity=1)])
    at(m, 2.5, w.free_all)  # 0 enters d, 1 is freed but blocked on d
    at(m, 3.0, w.free_all)
    at(m, 3.0, lambda: w.free(w.contents[0]))
    r = m.run(until=30)
    assert [(t, e) for t, k, e, b, *_ in rows(r, ("block",))] == [(2.5, 1)]
    assert passed(r, "w") == [(2.5, 0), (12.5, 1)]


def test_condition_checked_on_arrival_and_at_signal():
    gate = {"n": 0}
    w = Wait("w", condition=lambda e, b, rng: e.id < gate["n"])
    m = wline(w, n=3)
    at(m, 5.0, lambda: (gate.update(n=2), m.signal()))
    r = m.run(until=10)
    assert passed(r, "w") == [(5.0, 0), (5.0, 1)]
    gate["n"] = 99
    w2 = Wait("w", condition=lambda e, b: e.id < gate["n"])
    assert passed(wline(w2).run(until=10), "w") == [(1.0, 0), (2.0, 1), (3.0, 2)]


def test_condition_evaluation_order_is_contents_order_and_sees_earlier_frees():
    stock = {"n": 0}

    def take(e, b):
        if stock["n"] > 0:
            stock["n"] -= 1
            return True
        return False

    w = Wait("w", condition=take)
    m = wline(w, n=3)
    at(m, 5.0, lambda: (stock.update(n=2), m.signal()))
    assert passed(m.run(until=10), "w") == [(5.0, 0), (5.0, 1)]


def test_timeout_leaves_through_timeout_out_and_is_stale_once_freed():
    w = Wait("w", timeout=2.0)
    m = wline(w, n=2)
    at(m, 2.5, lambda: w.free(next(e for e in w.contents if e.id == 1)))
    r = m.run(until=10)
    # entity 1 freed at 2.5 before its 4.0 timeout; entity 0 times out at 3.0
    assert [(t, e, p) for t, k, e, b, p, d in rows(r, ("exit",)) if b == "w"] == [
        (2.5, 1, "out"), (3.0, 0, "timeout_out")]
    assert (3.0, "exit", 0, "w", "timeout_out", '{"reason": "timeout"}') in rows(r)


def test_timeout_forms():
    a = wline(Wait("w", timeout=dist.expo(1.0)), n=4)
    b = wline(Wait("w", timeout=lambda e, t, rng: rng.expovariate(1.0)), n=4)
    assert rows(a.run(until=20)) == rows(b.run(until=20))


def test_remove_a_waiting_entity_cancels_its_timeout():
    w = Wait("w", timeout=2.0)
    m = wline(w, n=1)
    at(m, 2.0, lambda: w.remove(w.contents[0]))
    r = m.run(until=10)
    assert rows(r, ("drop", "exit"))[-2:] == [(2.0, "exit", 0, "w", None, None),
                                              (2.0, "drop", 0, "w", None, '{"reason": "removed"}')]


def test_wait_params_and_reset():
    w = Wait("w", timeout=3.0)
    m = wline(w)
    at(m, 2.5, w.free_all)
    r = m.run(until=10, replications=2)
    p = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "w")
    assert (p["timeout"], p["condition"]) == (3.0, None)
    assert rows(r, rep=0) == rows(r, rep=1)


def test_signal_ignores_gates_without_conditions():
    h, w = Hold("h", open=False), Wait("w")
    m = Model()
    chain(m, Source("src", 1.0, limit=1), w, h, Sink("k"))
    at(m, 2.0, m.signal)
    r = m.run(until=5)
    assert gate_rows(r) == [(0.0, '{"open": false}')] and passed(r, "w") == []



# mutation-testing kills (phase 1.5.4)

def test_conditions_get_the_block_and_the_rng():
    seen = []
    h = Hold("h", condition=lambda b, rng: (seen.append((b.id, rng is b.model.rng)), True)[1])
    w = Wait("w", condition=lambda e, b, rng: (seen.append((b.id, rng is b.model.rng)), True)[1])
    m = Model()
    chain(m, Source("src", 1.0, limit=1), w, h, Sink("k"))
    at(m, 2.0, m.signal)
    m.run(until=5)
    assert set(seen) == {("h", True), ("w", True)}
    assert len([s for s in seen if s[0] == "h"]) == 2  # at setup and at the signal


def test_wait_timeout_callable_gets_the_entity_and_no_state_is_left():
    w = Wait("w", timeout=lambda e, t: 1.0 + e.id)
    m = wline(w, n=2)
    r = m.run(until=10)
    assert [(t, e) for t, k, e, b, p, d in rows(r, ("exit",)) if b == "w"] == [(2.0, 0), (4.0, 1)]
    w = Wait("w", timeout=5.0)
    m = wline(w, n=1)
    at(m, 2.0, lambda: w.remove(w.contents[0]))
    m.run(until=10)
    assert w._visit == {}



def test_wait_condition_at_signal_gets_the_block_and_rng_and_a_freed_blocked_entity_can_be_removed():
    seen = []
    flag = {"go": False}
    w = Wait("w", condition=lambda e, b, rng: (seen.append((b.id, rng is b.model.rng)), flag["go"])[1])
    m = wline(w, n=2, downstream=[Delay("d", 10.0, capacity=1)])
    at(m, 3.0, lambda: (flag.update(go=True), m.signal()))
    at(m, 4.0, lambda: w.remove(next(e for e in w.contents if e.id == 1)))  # freed at 3, blocked on d
    r = m.run(until=30)
    assert seen[-1] == ("w", True) and len(seen) == 4  # 2 arrivals + 2 at the signal
    assert (4.0, "drop", 1, "w", None, '{"reason": "removed"}') in rows(r)


# signal_on and on_free (F22, F29)

def test_signal_on_rechecks_at_release_capacity_change_and_repair():
    from vz.blocks import Service
    from vz.resources import ResourcePool

    def run(pool, job=4.0, until=30):
        m = Model()
        m.add(pool)
        w = Wait("w", condition=lambda e, b: any(u.available for u in pool.units), signal_on=[pool])
        chain(m, Source("hog", 0.5, limit=1), Service("svc", pool, job), Sink("k0"))
        chain(m, Source("src", 1.0, limit=1), w, Sink("k1"))
        return passed(m.run(until=until), "w")

    assert run(ResourcePool("p", 1)) == [(4.5, 1)]  # the hog releases at 4.5
    assert run(ResourcePool("p", schedule=[(0, 1), (2, 2)])) == [(2.0, 1)]  # a second unit comes on shift
    # failure due at 5 while held: the unit fails at its release at 10.5 and is repaired at 13.5
    assert run(ResourcePool("p", 1, failures=(lambda u, t: 5.0 if t == 0 else 99.0, 3.0)), job=10.0) == [(13.5, 1)]


def test_signal_on_is_opt_in_and_validated():
    from vz.blocks import Service
    from vz.resources import ResourcePool
    with pytest.raises(ValueError, match="signal_on must be a list of pools"):
        Wait("w", signal_on=["p"])
    m = Model()
    p = m.add(ResourcePool("p", 1))
    w = Wait("w", condition=lambda e, b: any(u.available for u in p.units))
    chain(m, Source("hog", 0.5, limit=1), Service("svc", p, 4.0), Sink("k0"))
    chain(m, Source("src", 1.0, limit=1), w, Sink("k1"))
    r = m.run(until=30)
    assert passed(r, "w") == []
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "w")["signal_on"] is None


def test_signal_on_params_list_pool_ids():
    from vz.resources import ResourcePool
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("src", 1.0, limit=1), Wait("w", signal_on=[p]), Sink("k"))
    assert next(b for b in m.run(until=2).meta["graph"]["blocks"] if b["id"] == "w")["signal_on"] == ["p"]


def test_on_free_runs_when_freed_in_order_and_not_on_timeout():
    stock = {"n": 0}
    log = []

    def take(e, b):
        stock["n"] -= 1
        log.append((b.now, e.id))

    w = Wait("w", condition=lambda e, b: stock["n"] > 0, on_free=take, timeout=10.0)
    m = wline(w, n=4)
    at(m, 5.0, lambda: (stock.update(n=2), m.signal()))  # one pass: 0 frees, takes 1; 1 sees 1 left
    at(m, 6.0, lambda: w.free(next(e for e in w.contents if e.id == 2)))
    r = m.run(until=20)
    assert log == [(5.0, 0), (5.0, 1), (6.0, 2)]
    assert (14.0, "exit", 3, "w", "timeout_out", '{"reason": "timeout"}') in rows(r)
    assert stock["n"] == -1
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "w")["on_free"] is not None
