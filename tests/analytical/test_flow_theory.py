"""Flow blocks against theory: impatience (reneging), balking, batch arrivals. Closed form inside
the 99% CI (formulas.assert_covers). Fixed seeds; each was also checked on two other seeds."""
import pytest

from formulas import assert_covers, mm1_impatience, mmck
from vz import Model, dist
from vz.blocks import Batch, Delay, Queue, Sink, Source, Unbatch
from vz.stats import estimate, per_rep

RUN = dict(until=4000, warmup=400, replications=20)


def impatient(lam, mu, theta, seed=11):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1 / lam)))
    q = m.add(Queue("q", timeout=dist.expo(1 / theta)))
    s = m.add(Delay("s", dist.expo(1 / mu), capacity=1))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, m.add(Sink("sink")).inp)
    m.connect(q.timeout_out, m.add(Sink("reneged")).inp)
    return m


def test_mm1_impatience(seed=11):  # also checked on seeds 12, 13
    r = impatient(0.8, 1.0, 0.5, seed).run(**RUN)
    th = mm1_impatience(0.8, 1.0, 0.5)
    abandon = estimate([x[("block", "reneged", "entries")] / x[("system", "", "created")] for x in per_rep(r.trace)])
    assert_covers(abandon, th["P_abandon"], "P_abandon")
    assert_covers(r.stats[("system", "", "mean_in_system")], th["L"], "L")


def balking(lam, mu, K, seed=11):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1 / lam)))
    q = m.add(Queue("q", accept=lambda e, b: len(b.contents) < K - 1, on_full="drop"))
    s = m.add(Delay("s", dist.expo(1 / mu), capacity=1))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, m.add(Sink("sink")).inp)
    return m


def test_mm1k_via_accept_balking(seed=11):
    st = balking(0.9, 1.0, 5, seed).run(**RUN).stats
    th = mmck(0.9, 1.0, 1, 5)
    assert_covers(st[("system", "", "loss_fraction")], th["P_block"], "P_block")
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")


def batch_arrivals(seed=11):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1.0)))
    b = m.add(Batch("b", 4))
    s = m.add(Delay("s", 3.5, capacity=1))
    u = m.add(Unbatch("u"))
    for x, y in [(src, b), (b, s), (s, u), (u, m.add(Sink("sink")))]:
        m.connect(x.out, y.inp)
    return m


def test_batch_arrivals_throughput_and_conservation(seed=11):
    st = batch_arrivals(seed).run(**RUN).stats  # conservation is checked on the trace by conftest
    assert_covers(st[("system", "", "throughput")], 1.0, "throughput")
    assert st[("system", "", "mean_in_batches")].mean > 0
