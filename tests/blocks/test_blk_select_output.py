"""SelectOutput on its own: probs, choose, policies (round_robin, shortest_queue, first_free),
validation, blocking on a full target, remove(), params, replication reset."""
import math

import pytest

from helpers import at, rows
from vz import Entity, Model, SimError
from vz.blocks import Delay, SelectOutput, Sink, Source


def fan(sel, n=6, targets=None, ia=1.0, seed=0):
    """Source -> sel -> one block per output (default Sink k0..); returns model and targets."""
    m = Model(seed=seed)
    src = m.add(Source("src", ia, limit=n))
    m.add(sel)
    m.connect(src.out, sel.inp)
    targets = targets or [Sink(f"k{i}") for i in range(len(sel.outs))]
    for i, t in enumerate(targets):
        m.add(t)
        m.connect(sel.outs[i], t.inp)
        if hasattr(t, "out"):
            m.connect(t.out, m.add(Sink(f"after{i}")).inp)
    return m


def routes(r, prefix="k"):
    return [(e, b) for t, k, e, b, *_ in rows(r, ("enter",)) if b.startswith(prefix)]


# validation

@pytest.mark.parametrize("kw", [{}, {"probs": [1.0], "choose": lambda e, b: 0, "n": 1},
                                {"probs": [1.0], "policy": "round_robin", "n": 1}])
def test_exactly_one_rule(kw):
    with pytest.raises(ValueError, match="exactly one of"):
        SelectOutput("s", **kw)


@pytest.mark.parametrize("probs", [[0.5, 0.6], [1.2, -0.2], [0.5]])
def test_probs_must_be_nonnegative_and_sum_to_one(probs):
    with pytest.raises(ValueError, match="sum to 1"):
        SelectOutput("s", probs=probs)


def test_choose_and_policy_need_n():
    with pytest.raises(ValueError, match="need n"):
        SelectOutput("s", choose=lambda e, b: 0)
    with pytest.raises(ValueError, match="need n"):
        SelectOutput("s", policy="round_robin", n=0)
    with pytest.raises(ValueError, match="policy must be one of"):
        SelectOutput("s", policy="cheapest", n=2)


def test_ports_out0_to_outn():
    assert [p.name for p in SelectOutput("s", probs=[0.2, 0.3, 0.5]).outs] == ["out0", "out1", "out2"]
    assert len(SelectOutput("s", policy="first_free", n=4).outs) == 4


# probs

def test_probs_frequencies_match_at_99_percent():
    n = 4000
    r = fan(SelectOutput("s", probs=[0.2, 0.0, 0.8]), n=n, seed=11).run(until=n + 1)
    counts = [sum(1 for _, b in routes(r) if b == f"k{i}") for i in range(3)]
    assert counts[1] == 0 and sum(counts) == n
    half = 2.576 * math.sqrt(n * 0.2 * 0.8)
    assert abs(counts[0] - 0.2 * n) < half


def test_probs_routing_is_zero_time_and_reproducible():
    a = fan(SelectOutput("s", probs=[0.5, 0.5]), seed=3).run(until=10)
    b = fan(SelectOutput("s", probs=[0.5, 0.5]), seed=3).run(until=10)
    assert rows(a) == rows(b)
    assert all(t == e + 1 for (t, k, e, blk, *_) in rows(a, ("enter",)) if blk.startswith("k"))


# choose

def test_choose_gets_entity_block_and_optionally_rng():
    seen = []
    r = fan(SelectOutput("s", choose=lambda e, b, rng: (seen.append((b.id, type(rng).__name__)), e.id % 2)[1], n=2)).run(until=10)
    assert routes(r) == [(0, "k0"), (1, "k1"), (2, "k0"), (3, "k1"), (4, "k0"), (5, "k1")]
    assert set(seen) == {("s", "Random")}


@pytest.mark.parametrize("bad", [2, -1, "0", 1.0, None])
def test_choose_must_return_a_valid_index(bad):
    with pytest.raises(SimError, match="choose returned"):
        fan(SelectOutput("s", choose=lambda e, b: bad, n=2)).run(until=10)


# policies

def test_round_robin_cycles():
    r = fan(SelectOutput("s", policy="round_robin", n=3), n=7).run(until=10)
    assert [b for _, b in routes(r)] == ["k0", "k1", "k2", "k0", "k1", "k2", "k0"]


def test_shortest_queue_counts_contents_and_lowest_index_wins_ties():
    targets = [Delay("d0", 10.0), Delay("d1", 2.5)]
    r = fan(SelectOutput("s", policy="shortest_queue", n=2), n=4, targets=targets).run(until=30)
    # t=1: both empty -> d0; t=2: d0 has 1 -> d1; t=3: tie 1 and 1 -> d0; t=4: d0 has 2, d1 has 1 -> d1
    assert [b for _, b in routes(r, "d")] == ["d0", "d1", "d0", "d1"]


def test_shortest_queue_counts_waiting_offers_at_the_target():
    targets = [Delay("d0", 10.0, capacity=1), Delay("d1", 10.0, capacity=1)]
    r = fan(SelectOutput("s", policy="shortest_queue", n=2), n=4, targets=targets).run(until=50)
    # 0 -> d0, 1 -> d1; 2: d0 has 1 contents, d1 has 1 -> d0 and blocks (waiting); 3: d0 = 1 + 1 waiting -> d1
    assert [(e, b) for t, k, e, b, *_ in rows(r, ("block",))] == [(2, "s"), (3, "s")]
    blocked_to = [x[5] for x in rows(r, ("block",))]
    assert blocked_to == ['{"to": "d0"}', '{"to": "d1"}']


def test_first_free_picks_the_first_accepting_target_else_out0():
    targets = [Delay("d0", 10.0, capacity=1), Delay("d1", 10.0, capacity=1)]
    r = fan(SelectOutput("s", policy="first_free", n=2), n=3, targets=targets).run(until=50)
    assert [b for _, b in routes(r, "d")][:2] == ["d0", "d1"]
    assert rows(r, ("block",))[0][2:4] == (2, "s") and rows(r, ("block",))[0][5] == '{"to": "d0"}'


def test_first_free_respects_accept():
    targets = [Delay("d0", 1.0, accept=lambda e, b: e.id != 0), Delay("d1", 1.0)]
    r = fan(SelectOutput("s", policy="first_free", n=2), n=2, targets=targets).run(until=50)
    assert routes(r, "d") == [(0, "d1"), (1, "d0")]


# blocking and remove

def test_entity_waits_in_the_selector_while_its_target_is_full():
    targets = [Delay("d0", 10.0, capacity=1)]
    r = fan(SelectOutput("s", probs=[1.0]), n=2, targets=targets).run(until=50)
    st = r.stats
    assert st[("block", "s", "mean_time")].mean == pytest.approx(9.0 / 2)
    assert (11.0, "unblock", 1, "s", "out0", '{"to": "d0"}') in rows(r)


def test_remove_an_entity_blocked_in_the_selector():
    sel = SelectOutput("s", probs=[1.0])
    m = fan(sel, n=2, targets=[Delay("d0", 10.0, capacity=1)])
    at(m, 5.0, lambda: sel.remove(sel.contents[0]))
    r = m.run(until=50)
    assert rows(r, ("unblock", "drop")) == [(5.0, "unblock", 1, "s", "out0", '{"to": "d0", "withdrawn": true}'),
                                            (5.0, "drop", 1, "s", None, '{"reason": "removed"}')]


# params and reset

def test_params_and_replication_reset():
    sel = SelectOutput("s", policy="round_robin", n=2)
    r = fan(sel, n=5).run(until=10, replications=2)
    p = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "s")
    assert (p["policy"], p["n"], p["probs"], p["choose"]) == ("round_robin", 2, None, None)
    assert rows(r, rep=0) == rows(r, rep=1)  # the round-robin counter restarts


def test_probs_rounding_falls_back_to_the_last_output():
    sel = SelectOutput("s", probs=[0.5, 0.4999999999])  # sums to 1 within 1e-9

    class Top:  # an rng whose draw lands above the float sum
        def random(self):
            return 0.99999999995

    m = fan(sel, n=1)
    at(m, 0.5, lambda: setattr(m, "rng", Top()))
    assert routes(m.run(until=5)) == [(0, "k1")]


def test_withdraw_finds_a_later_offer_at_the_same_port():
    sel = SelectOutput("s", probs=[1.0])
    m = fan(sel, n=3, targets=[Delay("d0", 10.0, capacity=1)])
    at(m, 5.0, lambda: sel.remove(next(e for e in sel.contents if e.id == 2)))  # 1 and 2 blocked, remove 2
    r = m.run(until=30)
    assert (5.0, "unblock", 2, "s", "out0", '{"to": "d0", "withdrawn": true}') in rows(r)
    assert (11.0, "enter", 1, "d0", "inp", None) in rows(r)



# mutation-testing kills (phase 1.5.4)

def test_three_way_probs_use_cumulative_bounds():
    n = 3000
    r = fan(SelectOutput("s", probs=[0.3, 0.3, 0.4]), n=n, seed=5).run(until=n + 1)
    counts = [sum(1 for _, b in routes(r) if b == f"k{i}") for i in range(3)]
    for c, p in zip(counts, (0.3, 0.3, 0.4)):
        assert abs(c - p * n) < 2.576 * math.sqrt(n * p * (1 - p))


def test_choose_error_message_names_the_valid_range():
    with pytest.raises(SimError, match=r"choose returned 5, expected 0\.\.2$"):
        fan(SelectOutput("s", choose=lambda e, b: 5, n=3)).run(until=10)
