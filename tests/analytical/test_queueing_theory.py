"""Simulation must agree with queueing theory: closed form inside the 95% CI.
Fixed seeds. If one fails, rerun with two other seeds before concluding; never tune the seed."""
import math

import pytest

from formulas import md1, mmc, mmck
from vz import Model, dist
from vz.blocks import Delay, Queue, SelectOutput, Sink, Source

RUN = dict(until=4000, warmup=400, replications=20)


def station(lam, service, c, qcap=math.inf, on_full="block", seed=11):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1 / lam)))
    q = m.add(Queue("q", capacity=qcap, on_full=on_full))
    s = m.add(Delay("s", service, capacity=c))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, k.inp)
    return m


def assert_covers(est, theory, what):
    assert est.covers(theory), f"{what}: theory {theory:.4f} outside CI [{est.lo:.4f}, {est.hi:.4f}]"


def test_mm1():
    st = station(0.5, dist.expo(1.0), 1).run(**RUN).stats
    th = mmc(0.5, 1.0, 1)
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")
    assert_covers(st[("block", "q", "mean_contents")], th["Lq"], "Lq")
    assert_covers(st[("block", "q", "mean_time")], th["Wq"], "Wq")
    assert_covers(st[("system", "", "mean_time_in_system")], th["W"], "W")


def test_mmc():
    st = station(2.0, dist.expo(1.0), 3).run(**RUN).stats
    th = mmc(2.0, 1.0, 3)
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")
    assert_covers(st[("block", "q", "mean_contents")], th["Lq"], "Lq")


def test_mmck_loss_system():
    st = station(1.5, dist.expo(1.0), 2, qcap=3, on_full="drop").run(**RUN).stats
    th = mmck(1.5, 1.0, 2, 5)
    assert_covers(st[("system", "", "loss_fraction")], th["P_block"], "P_block")
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")


def test_md1_pollaczek_khinchine():
    st = station(0.5, 1.0, 1).run(**RUN).stats
    th = md1(0.5, 1.0)
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")
    assert_covers(st[("block", "q", "mean_contents")], th["Lq"], "Lq")


def test_jackson_feedback():
    m = Model(seed=11)
    src = m.add(Source("src", dist.expo(2.0)))
    q = m.add(Queue("q"))
    s = m.add(Delay("s", dist.expo(1.0), capacity=1))
    sel = m.add(SelectOutput("sel", probs=[0.2, 0.8]))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, sel.inp)
    m.connect(sel.outs[0], q.inp)
    m.connect(sel.outs[1], k.inp)
    st = m.run(**RUN).stats
    lam_eff = 0.5 / 0.8
    L = lam_eff / (1 - lam_eff)
    assert_covers(st[("system", "", "mean_in_system")], L, "L")
    assert_covers(st[("system", "", "mean_time_in_system")], L / 0.5, "W")


def test_littles_law():
    st = station(2.0, dist.expo(1.0), 3).run(**RUN).stats
    L = st[("system", "", "mean_in_system")].mean
    lam = st[("system", "", "throughput")].mean
    W = st[("system", "", "mean_time_in_system")].mean
    assert L == pytest.approx(lam * W, rel=0.03)
