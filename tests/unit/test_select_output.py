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
