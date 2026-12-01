"""model.var: traced model-level numbers (F28)."""
import pytest

from helpers import at, chain, rows
from vz import Model, SimError
from vz.blocks import Custom, Sink, Source


def var_rows(r, rep=0):
    return [(t, d) for t, k, e, b, p, d in rows(r, ("var",), rep=rep)]


def test_var_records_its_initial_value_and_every_change():
    m = Model()
    stock = m.var("stock", 5)
    m.add(Custom("c", None, inputs=0, outputs=0))
    at(m, 2.0, lambda: stock.add(-2))
    at(m, 3.0, lambda: setattr(stock, "value", 10.5))
    r = m.run(until=5)
    assert var_rows(r) == [(0.0, '{"name": "stock", "value": 5}'), (2.0, '{"name": "stock", "value": 3}'),
                           (3.0, '{"name": "stock", "value": 10.5}')]
    assert stock.value == 10.5
    assert r.meta["graph"]["vars"] == [{"name": "stock", "initial": 5}]


def test_vars_reset_every_replication():
    m = Model()
    n = m.var("n", 0)
    m.add(Custom("c", None, inputs=0, outputs=0))
    at(m, 1.0, lambda: n.add(1))
    r = m.run(until=5, replications=2)
    assert var_rows(r, 0) == var_rows(r, 1) == [(0.0, '{"name": "n", "value": 0}'), (1.0, '{"name": "n", "value": 1}')]


def test_var_validation():
    m = Model()
    m.var("x", 1)
    with pytest.raises(ValueError, match="duplicate var"):
        m.var("x", 2)
    with pytest.raises(ValueError, match="non-empty string"):
        m.var("", 0)
    with pytest.raises(TypeError, match="must be a number"):
        m.var("y", "a lot")
    v = m.var("z", 0)
    with pytest.raises(SimError, match="during a run"):
        v.add(1)
    m.add(Custom("c", None, inputs=0, outputs=0))
    at(m, 1.0, lambda: v.add("x"))
    with pytest.raises(TypeError, match="must be a number"):
        m.run(until=2)


def test_var_stats_time_average_min_max_final():
    m = Model()
    v = m.var("level", 2)
    m.add(Custom("c", None, inputs=0, outputs=0))
    at(m, 4.0, lambda: v.add(4))  # 6 from 4
    at(m, 8.0, lambda: v.add(-5))  # 1 from 8
    st = m.run(until=10, warmup=2).stats
    get = lambda k: st[("var", "level", k)].mean
    assert get("mean") == pytest.approx((2 * 2 + 6 * 4 + 1 * 2) / 8)
    assert (get("min"), get("max"), get("final")) == (1, 6, 1)
    st = m.run(until=10, warmup=5).stats  # the value at the warmup counts for min and max
    assert (st[("var", "level", "min")].mean, st[("var", "level", "max")].mean) == (1, 6)
