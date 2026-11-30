import pytest

from helpers import events
from vz import Model, SimError
from vz.blocks import SelectOutput, Sink, Source


def router(n_entities=10, **kw):
    m = Model(seed=5)
    src = m.add(Source("src", 1.0, limit=n_entities))
    sel = m.add(SelectOutput("sel", **kw))
    a = m.add(Sink("a"))
    b = m.add(Sink("b"))
    m.connect(src.out, sel.inp)
    m.connect(sel.outs[0], a.inp)
    m.connect(sel.outs[1], b.inp)
    return m


def destroyed_at(result):
    return {e: b for (k, e, b) in events(result, ("kind", "entity", "block")) if k == "destroy"}


def test_choose_callable():
    r = router(choose=lambda e, blk: e.id % 2, n=2).run(until=100)
    d = destroyed_at(r)
    assert all(b == ("a" if e % 2 == 0 else "b") for e, b in d.items()) and len(d) == 10


def test_probabilities():
    r = router(n_entities=20_000, probs=[0.3, 0.7]).run(until=30_000)
    d = destroyed_at(r)
    share_a = sum(1 for b in d.values() if b == "a") / len(d)
    assert share_a == pytest.approx(0.3, abs=0.015)


def test_argument_validation():
    with pytest.raises(ValueError):
        SelectOutput("s", probs=[0.5, 0.6])
    with pytest.raises(ValueError):
        SelectOutput("s", probs=[0.5, 0.5], choose=lambda e, b: 0)
    with pytest.raises(ValueError):
        SelectOutput("s", choose=lambda e, b: 0)


def test_choose_out_of_range():
    with pytest.raises(SimError, match="choose returned 5"):
        router(choose=lambda e, blk: 5, n=2).run(until=10)


def test_round_robin_three_sinks():
    m = Model()
    src = m.add(Source("src", 1.0, limit=6))
    sel = m.add(SelectOutput("sel", policy="round_robin", n=3))
    m.connect(src.out, sel.inp)
    for i in range(3):
        m.connect(sel.outs[i], m.add(Sink(f"k{i}")).inp)
    r = m.run(until=10)
    assert [int(b[1]) for (k, b) in events(r, ("kind", "block")) if k == "destroy"] == [0, 1, 2, 0, 1, 2]
    # reset per replication
    r2 = m.run(until=10, replications=2)
    assert [int(b[1]) for (k, b) in events(r2, ("kind", "block"), rep=1) if k == "destroy"] == [0, 1, 2, 0, 1, 2]


def test_shortest_queue_balances_two_servers():
    from vz.blocks import Delay
    m = Model()
    src = m.add(Source("src", 1.0, limit=10))
    sel = m.add(SelectOutput("sel", policy="shortest_queue", n=2))
    m.connect(src.out, sel.inp)
    k = m.add(Sink("sink"))
    for i in range(2):
        d = m.add(Delay(f"d{i}", 1.5, capacity=1))
        m.connect(sel.outs[i], d.inp)
        m.connect(d.out, k.inp)
    st = m.run(until=30).stats
    n0, n1 = st[("block", "d0", "entries")].mean, st[("block", "d1", "entries")].mean
    assert n0 + n1 == 10 and abs(n0 - n1) <= 1


def test_first_free_overflows_only_while_out0_full():
    from vz.blocks import Delay
    m = Model()
    src = m.add(Source("src", 1.0, limit=4))
    sel = m.add(SelectOutput("sel", policy="first_free", n=2))
    d = m.add(Delay("d", 2.5, capacity=1))
    a, b = m.add(Sink("a")), m.add(Sink("b"))
    m.connect(src.out, sel.inp)
    m.connect(sel.outs[0], d.inp)
    m.connect(d.out, a.inp)
    m.connect(sel.outs[1], b.inp)
    d_ = destroyed_at(m.run(until=10))
    assert sorted(e for e, blk in d_.items() if blk == "a") == [0, 3]
    assert sorted(e for e, blk in d_.items() if blk == "b") == [1, 2]


def test_exactly_one_of_probs_choose_policy():
    with pytest.raises(ValueError):
        SelectOutput("s", probs=[1.0], policy="round_robin")
    with pytest.raises(ValueError):
        SelectOutput("s", choose=lambda e, b: 0, n=1, policy="round_robin")
    with pytest.raises(ValueError):
        SelectOutput("s")
    with pytest.raises(ValueError):
        SelectOutput("s", policy="nope", n=2)
