import math

import pytest

from helpers import golden_model
from vz.stats import Estimate, estimate, levels, t_quantile


def test_t_quantile():
    assert t_quantile(0.975, 19) == pytest.approx(2.093, abs=1e-3)
    assert t_quantile(0.975, 3) == pytest.approx(3.182, abs=0.03)


def test_estimate():
    e = estimate([1.0, 2.0, 3.0, 4.0])
    assert e.mean == 2.5 and e.n == 4
    assert e.half == pytest.approx(3.182 * 1.2910 / 2, rel=0.02)
    assert e.covers(2.5) and not e.covers(10)
    assert math.isnan(estimate([5.0]).half)


def test_golden_stats():
    st = golden_model().run(until=10).stats
    v = lambda *k: st[k].mean
    assert v("block", "d", "mean_contents") == pytest.approx(0.75)
    assert v("block", "src", "mean_contents") == pytest.approx(0.3)
    assert v("block", "d", "mean_time") == pytest.approx(2.5)
    assert v("block", "src", "mean_time") == pytest.approx(1.0)
    assert v("block", "d", "max_contents") == 1
    assert v("block", "sink", "entries") == 3
    assert v("system", "", "mean_time_in_system") == pytest.approx(3.5)
    assert v("system", "", "throughput") == pytest.approx(0.3)
    assert v("system", "", "created") == 3 and v("system", "", "dropped") == 0
    # Little's law holds exactly here: L = 1.05 = 0.3 * 3.5
    assert v("system", "", "mean_in_system") == pytest.approx(0.3 * 3.5)


def test_warmup():
    st = golden_model().run(until=10, warmup=5).stats
    assert st[("block", "d", "mean_contents")].mean == pytest.approx(0.7)
    assert st[("block", "d", "mean_time")].mean == pytest.approx(2.5)
    assert st[("system", "", "throughput")].mean == pytest.approx(0.4)
    assert math.isnan(st[("system", "", "mean_time_in_system")].mean)


def test_drops_and_loss():
    st = golden_model(on_full="drop").run(until=10).stats
    assert st[("block", "d", "drops")].mean == 2
    assert st[("system", "", "loss_fraction")].mean == pytest.approx(2 / 3)


def test_replications_give_ci():
    st = golden_model().run(until=10, replications=3).stats
    e = st[("system", "", "throughput")]
    assert isinstance(e, Estimate) and e.n == 3 and e.half == 0.0


def test_levels():
    assert levels(golden_model().run(until=10).trace, "d") == [
        (0.0, 0), (1.0, 1), (3.5, 0), (3.5, 1), (6.0, 0), (6.0, 1), (8.5, 0)]


def test_pool_stats():
    from vz import Model
    from vz.blocks import Delay, Release, Seize, Sink, Source
    from vz.resources import ResourcePool
    m = Model()
    pool = m.add(ResourcePool("pool", 2))
    src = m.add(Source("src", 1.0, limit=3))
    sz = m.add(Seize("seize", pool))
    d = m.add(Delay("d", 2.5))
    rel = m.add(Release("release"))
    k = m.add(Sink("sink"))
    for a, b in [(src, sz), (sz, d), (d, rel), (rel, k)]:
        m.connect(a.out, b.inp)
    st = m.run(until=10).stats
    # three seizes of 2.5 each: busy area 7.5 over 10; capacity area 20
    assert st[("pool", "pool", "mean_busy")].mean == pytest.approx(0.75)
    assert st[("pool", "pool", "mean_capacity")].mean == pytest.approx(2.0)
    assert st[("pool", "pool", "utilization")].mean == pytest.approx(0.375)
    assert st[("pool", "pool", "seizes")].mean == 3
    assert st[("pool", "pool", "failures")].mean == 0


def test_estimate_with_nan_is_nan():
    e = estimate([1.0, math.nan, 2.0])
    assert math.isnan(e.mean) and math.isnan(e.half) and e.n == 3


def test_welch_known_samples():
    from vz.stats import t_quantile, welch
    w = welch([1, 2, 3, 4, 5], [2, 4, 6])
    se = (2.5 / 5 + 4 / 3) ** 0.5
    df = (2.5 / 5 + 4 / 3) ** 2 / ((2.5 / 5) ** 2 / 4 + (4 / 3) ** 2 / 2)
    assert w.mean == pytest.approx(-1.0)
    assert w.df == pytest.approx(df) and df == pytest.approx(3.533, abs=1e-3)
    assert w.half == pytest.approx(t_quantile(0.975, df) * se)
    assert w.half99 == pytest.approx(t_quantile(0.995, df) * se)
    assert w.covers(0) and not welch([10, 11, 12], [0, 1, 2]).covers(0)


def test_mean_blocked_is_time_average_of_blocked_offers():
    st = golden_model().run(until=10).stats
    # src is blocked 2.0 to 3.5 and 4.5 to 6.0: its arrival clock is paused 3.0 of 10
    assert st[("block", "src", "mean_blocked")].mean == pytest.approx(0.3)
    assert st[("block", "d", "mean_blocked")].mean == 0


def test_lost_sink_counts_as_loss():
    from vz import Model
    from vz.blocks import Sink, Source
    m = Model()
    src = m.add(Source("src", 1.0, limit=4))
    sel_lost = m.add(Sink("gave_up", lost=True))
    m.connect(src.out, sel_lost.inp)
    st = m.run(until=10).stats
    assert st[("system", "", "dropped")].mean == 4
    assert st[("system", "", "destroyed")].mean == 0
    assert st[("system", "", "loss_fraction")].mean == 1
    assert st[("block", "gave_up", "drops")].mean == 4
    assert st[("block", "gave_up", "entries")].mean == 4


def test_system_metrics_count_root_entities_only():
    from vz import Model
    from vz.blocks import Delay, Sink, Source, Split
    m = Model()
    src = m.add(Source("src", 1.0, limit=1))
    sp = m.add(Split("split", 1))
    work = m.add(Delay("work", 5.0))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, work.inp)
    m.connect(work.out, m.add(Sink("done")).inp)
    m.connect(sp.clones_out, m.add(Sink("discard")).inp)  # a clone thrown away at once
    st = m.run(until=10).stats
    v = lambda k: st[("system", "", k)].mean
    assert (v("created"), v("clones_created"), v("batches_created")) == (1, 1, 0)
    assert v("destroyed") == 1
    assert v("mean_time_in_system") == pytest.approx(5.0)
    assert v("throughput") == pytest.approx(0.1)


def test_mean_in_system_counts_batched_members():
    from vz import Model
    from vz.blocks import Batch, Delay, Sink, Source, Unbatch
    m = Model()
    src = m.add(Source("src", 1.0, limit=2))
    b = m.add(Batch("b", 2))
    d = m.add(Delay("d", 3.0))
    u = m.add(Unbatch("u"))
    m.connect(src.out, b.inp)
    m.connect(b.out, d.inp)
    m.connect(d.out, u.inp)
    m.connect(u.out, m.add(Sink("k")).inp)
    st = m.run(until=10).stats
    # roots alive: #0 from 1 to 5, #1 from 2 to 5
    assert st[("system", "", "mean_in_system")].mean == pytest.approx(0.7)
    assert st[("system", "", "batches_created")].mean == 1
    assert st[("system", "", "created")].mean == 2
