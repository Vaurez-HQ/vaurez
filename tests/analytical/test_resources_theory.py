"""Resources against theory: closed form inside the 99% CI (see formulas.assert_covers). Fixed seeds; never tune them."""
from collections import defaultdict

from formulas import assert_covers, mmc
from vz import Entity, Model, dist
from vz.blocks import Delay, Release, Seize, SelectOutput, Service, Sink, Source
from vz.core.trace import rows
from vz.resources import ResourcePool
from vz.stats import estimate

RUN = dict(until=4000, warmup=400, replications=20)



def test_mm3_service():
    m = Model(seed=21)
    pool = m.add(ResourcePool("servers", 3))
    src = m.add(Source("src", dist.expo(0.5)))
    svc = m.add(Service("svc", pool, dist.expo(1.0)))
    k = m.add(Sink("sink"))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, k.inp)
    st = m.run(**RUN).stats
    assert_covers(st[("system", "", "mean_in_system")], mmc(2.0, 1.0, 3)["L"], "L")
    assert_covers(st[("pool", "servers", "utilization")], 2 / 3, "utilization")


def test_mm2_seize_delay_release():
    m = Model(seed=21)
    pool = m.add(ResourcePool("servers", 2))
    src = m.add(Source("src", dist.expo(1.0)))
    sz = m.add(Seize("seize", pool))
    d = m.add(Delay("d", dist.expo(1.0)))
    rel = m.add(Release("rel"))
    k = m.add(Sink("sink"))
    for a, b in [(src, sz), (sz, d), (d, rel), (rel, k)]:
        m.connect(a.out, b.inp)
    st = m.run(**RUN).stats
    assert_covers(st[("system", "", "mean_in_system")], mmc(1.0, 1.0, 2)["L"], "L")


def two_class(preempt):
    """M/M/1, classes 1 (high) and 0 (low), lambda 0.3 each, mu 1."""
    m = Model(seed=21)
    pool = m.add(ResourcePool("server", 1))
    hi = m.add(Source("hi", dist.expo(1 / 0.3), entity=lambda: Entity(cls=1)))
    lo = m.add(Source("lo", dist.expo(1 / 0.3), entity=lambda: Entity(cls=0)))
    svc = m.add(Service("svc", pool, dist.expo(1.0), priority=lambda e: e.cls,
                        preempt=preempt, on_preempted="resume" if preempt else None))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: e.cls, n=2))
    k_lo = m.add(Sink("sink_lo"))
    k_hi = m.add(Sink("sink_hi"))
    m.connect(hi.out, svc.inp)
    m.connect(lo.out, svc.inp)
    m.connect(svc.out, sel.inp)
    m.connect(sel.outs[0], k_lo.inp)
    m.connect(sel.outs[1], k_hi.inp)
    return m.run(**RUN)


def sojourn_by_sink(result, warmup=400):
    """Per replication mean time in system for entities created after warmup, keyed by sink."""
    born, per = {}, defaultdict(lambda: defaultdict(list))
    for rep, _, t, kind, e, b, *_ in rows(result.trace):
        if kind == "create":
            born[(rep, e)] = t
        elif kind == "destroy" and born[(rep, e)] >= warmup:
            per[b][rep].append(t - born[(rep, e)])
    return {b: estimate([sum(v) / len(v) for v in reps.values()]) for b, reps in per.items()}


def test_nonpreemptive_priority():
    w = sojourn_by_sink(two_class(preempt=False))
    w0 = 0.6  # sum lambda_i E[S^2] / 2 = 0.6 * 2 / 2
    assert_covers(w["sink_hi"], w0 / 0.7 + 1, "W high")
    assert_covers(w["sink_lo"], w0 / (0.7 * 0.4) + 1, "W low")


def test_preemptive_resume_priority():
    w = sojourn_by_sink(two_class(preempt=True))
    assert_covers(w["sink_hi"], 1 / 0.7, "W high")
    assert_covers(w["sink_lo"], 1 / (0.7 * 0.4), "W low")


def test_failure_availability():
    m = Model(seed=21)
    m.add(ResourcePool("machine", 1, failures=(dist.expo(9.0), dist.expo(1.0))))
    st = m.run(**RUN).stats
    assert_covers(st[("pool", "machine", "mean_failed")], 0.1, "unavailability")
