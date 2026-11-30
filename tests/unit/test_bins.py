"""mean_wait per Service and Seize, and time-of-day bins (F21)."""
import statistics

import pytest

from helpers import chain, rows
from vz import Model
from vz.blocks import Release, Seize, Service, Sink, Source
from vz.resources import ResourcePool
from vz.stats import summarize


def test_mean_wait_per_service_and_seize_visit():
    m = Model()
    p, q = m.add(ResourcePool("p", 1)), m.add(ResourcePool("q", 1))
    chain(m, Source("src", 1.0, limit=3), Service("svc", p, 2.0), Seize("sz", q), Release("rel"), Sink("k"))
    st = m.run(until=20).stats
    # svc: 0 at 1 (wait 0), 1 at 2 (waits to 3), 2 at 3 (waits to 5)
    assert st[("block", "svc", "mean_wait")].mean == pytest.approx((0 + 1 + 2) / 3)
    assert st[("block", "sz", "mean_wait")].mean == 0
    assert ("block", "k", "mean_wait") not in st


def test_bins_match_a_hand_computation():
    import runpy
    from pathlib import Path
    model = runpy.run_path(str(Path(__file__).parents[2] / "examples/dogfood/call_center.py"))["model"]
    r = model.run(until=3 * 1440, warmup=1440, replications=2)
    st = summarize(r.trace, period=1440, bin=60, sl=1 / 3)
    per = {}
    for rep in range(2):
        born, ans, lost = {}, {}, set()
        for t, k, e, b, p, d in rows(r, rep=rep):
            if k == "create" and d and "clone_of" not in d:
                born[e] = t
            elif k == "seize" and e not in ans:
                ans[e] = t
            elif k == "destroy" and d == '{"lost": true}':
                lost.add(e)
        for e, t0 in born.items():
            if t0 >= 1440:
                per.setdefault((rep, int(t0 % 1440 // 60) * 60), []).append(
                    (ans[e] - t0 if e in ans else None, e in lost))
    for h in (0, 600, 720, 1380):
        n, sl, lf, w = [], [], [], []
        for rep in range(2):
            xs = per[(rep, h)]
            n.append(len(xs))
            sl.append(sum(x is not None and x <= 1 / 3 for x, _ in xs) / len(xs))
            lf.append(sum(l for _, l in xs) / len(xs))
            w.append(statistics.fmean(x for x, _ in xs if x is not None))
        key = lambda mt: st[("bin", f"{h:g}", mt)].mean
        assert key("arrivals") == pytest.approx(statistics.fmean(n))
        assert key("service_level") == pytest.approx(statistics.fmean(sl))
        assert key("loss_fraction") == pytest.approx(statistics.fmean(lf))
        assert key("mean_wait") == pytest.approx(statistics.fmean(w))


def test_bins_validation_and_no_sl_column():
    m = Model()
    chain(m, Source("src", 1.0, limit=3), Sink("k"))
    r = m.run(until=10)
    with pytest.raises(ValueError, match="period and bin"):
        summarize(r.trace, period=10)
    with pytest.raises(ValueError, match="divide"):
        summarize(r.trace, period=10, bin=3)
    st = summarize(r.trace, period=10, bin=5)
    assert st[("bin", "0", "arrivals")].mean == 3 and ("bin", "0", "service_level") not in st
    assert ("bin", "5", "arrivals") in st and st[("bin", "5", "arrivals")].mean == 0
