"""Analytical validation cases: models whose long-run behavior has a closed form.

`vz validate` and `tests/analytical/test_cases.py` both run these, so they cannot disagree.
"""
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from vz import Entity, Model, dist
from vz.blocks import Batch, Delay, Move, Queue, Release, Seize, SelectOutput, Service, Sink, Source, Unbatch
from vz.core.trace import meta, rows
from vz.resources import ResourcePool
from vz.space import Space
from vz.stats import Estimate, estimate, per_rep
from vz.validation.formulas import (md1, mm1_impatience, mmc, mmck, priority_nonpreemptive,
                                    priority_preemptive_resume)

RUN = dict(until=4000, warmup=400, replications=20)


@dataclass(frozen=True)
class Check:
    name: str
    metric: Callable  # result -> Estimate
    theory: float
    tol: float | None = None  # relative tolerance instead of the CI (laws that hold up to edge effects)


@dataclass(frozen=True)
class Case:
    name: str
    description: str
    build: Callable  # seed -> Model
    checks: list
    run: dict = field(default_factory=lambda: dict(RUN))
    seed: int = 11  # default seed for the test suite


def run_case(case, seed, scale=1) -> list:
    """Run `case` once and evaluate every check. `scale` > 1 (deep) multiplies replications by 4
    and until and warmup by 2."""
    cfg = dict(case.run)
    if scale > 1:
        cfg = dict(until=cfg["until"] * 2, warmup=cfg["warmup"] * 2, replications=cfg["replications"] * 4)
    result = case.build(seed).run(**cfg)
    return [(c, c.metric(result)) for c in case.checks]


def find(name) -> Case:
    for c in CASES:
        if c.name == name:
            return c
    raise KeyError(f"no validation case {name!r}; try `vz validate --list`")


def stat(scope, id, metric):
    return lambda r: r.stats[(scope, id, metric)]


SYS = lambda metric: stat("system", "", metric)


def sojourn_by_sink(result, warmup) -> dict:
    """Per replication mean time in system for entities created after warmup, keyed by sink."""
    born, per = {}, defaultdict(lambda: defaultdict(list))
    for rep, _, t, kind, e, b, *_, data in rows(result.trace):
        if kind == "create":
            born[(rep, e)] = t
        elif kind == "destroy" and data is None and born[(rep, e)] >= warmup:
            per[b][rep].append(t - born[(rep, e)])
    return {b: estimate([sum(v) / len(v) for v in reps.values()]) for b, reps in per.items()}


def sojourn(sink):
    return lambda r: sojourn_by_sink(r, meta(r.trace)["warmup"])[sink]


def per_rep_ratio(num, den):
    return lambda r: estimate([x[num] / x[den] for x in per_rep(r.trace)])


def littles_ratio(r) -> Estimate:
    """Per replication L / (lambda W); Little's law says 1 up to edge effects."""
    return estimate([x[("system", "", "mean_in_system")]
                     / (x[("system", "", "throughput")] * x[("system", "", "mean_time_in_system")])
                     for x in per_rep(r.trace)])


# ---- models ----

def station(lam, service, c, qcap=math.inf, on_full="block"):
    def build(seed):
        m = Model(seed=seed)
        src = m.add(Source("src", dist.expo(1 / lam)))
        q = m.add(Queue("q", capacity=qcap, on_full=on_full))
        s = m.add(Delay("s", service, capacity=c))
        k = m.add(Sink("sink"))
        m.connect(src.out, q.inp)
        m.connect(q.out, s.inp)
        m.connect(s.out, k.inp)
        return m
    return build


def jackson(seed):
    m = Model(seed=seed)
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
    return m


def mm3_service(seed):
    m = Model(seed=seed)
    pool = m.add(ResourcePool("servers", 3))
    src = m.add(Source("src", dist.expo(0.5)))
    svc = m.add(Service("svc", pool, dist.expo(1.0)))
    k = m.add(Sink("sink"))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, k.inp)
    return m


def mm2_seize(seed):
    m = Model(seed=seed)
    pool = m.add(ResourcePool("servers", 2))
    src = m.add(Source("src", dist.expo(1.0)))
    sz = m.add(Seize("seize", pool))
    d = m.add(Delay("d", dist.expo(1.0)))
    rel = m.add(Release("rel"))
    k = m.add(Sink("sink"))
    for a, b in [(src, sz), (sz, d), (d, rel), (rel, k)]:
        m.connect(a.out, b.inp)
    return m


def two_class(preempt):
    """M/M/1, classes 1 (high) and 0 (low), lambda 0.3 each, mu 1."""
    def build(seed):
        m = Model(seed=seed)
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
        return m
    return build


def failing_machine(seed):
    m = Model(seed=seed)
    m.add(ResourcePool("machine", 1, failures=(dist.expo(9.0), dist.expo(1.0))))
    return m


def busy_clock_machine(seed):
    m = Model(seed=seed)
    machine = m.add(ResourcePool("machine", 1, failures=(dist.expo(20.0), dist.expo(1.0)), clock="busy"))
    src = m.add(Source("src", dist.expo(2.0)))
    svc = m.add(Service("svc", machine, dist.expo(1.0)))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, m.add(Sink("sink")).inp)
    return m


def failures_per_busy_time(r):
    span = meta(r.trace)["until"] - meta(r.trace)["warmup"]
    return estimate([x[("pool", "machine", "failures")] / (x[("pool", "machine", "mean_busy")] * span)
                     for x in per_rep(r.trace)])


def impatient(lam, mu, theta):
    def build(seed):
        m = Model(seed=seed)
        src = m.add(Source("src", dist.expo(1 / lam)))
        q = m.add(Queue("q", timeout=dist.expo(1 / theta)))
        s = m.add(Delay("s", dist.expo(1 / mu), capacity=1))
        m.connect(src.out, q.inp)
        m.connect(q.out, s.inp)
        m.connect(s.out, m.add(Sink("sink")).inp)
        m.connect(q.timeout_out, m.add(Sink("reneged")).inp)
        return m
    return build


def impatient_service(lam, mu, theta):
    def build(seed):
        m = Model(seed=seed)
        src = m.add(Source("src", dist.expo(1 / lam)))
        svc = m.add(Service("svc", m.add(ResourcePool("server", 1)), dist.expo(1 / mu), timeout=dist.expo(1 / theta)))
        m.connect(src.out, svc.inp)
        m.connect(svc.out, m.add(Sink("sink")).inp)
        m.connect(svc.timeout_out, m.add(Sink("reneged")).inp)
        return m
    return build


def balking(lam, mu, K):
    def build(seed):
        m = Model(seed=seed)
        src = m.add(Source("src", dist.expo(1 / lam)))
        q = m.add(Queue("q", accept=lambda e, b: len(b.contents) < K - 1, on_full="drop"))
        s = m.add(Delay("s", dist.expo(1 / mu), capacity=1))
        m.connect(src.out, q.inp)
        m.connect(q.out, s.inp)
        m.connect(s.out, m.add(Sink("sink")).inp)
        return m
    return build


def batch_arrivals(seed):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1.0)))
    b = m.add(Batch("b", 4))
    s = m.add(Delay("s", 3.5, capacity=1))
    u = m.add(Unbatch("u"))
    for x, y in [(src, b), (b, s), (s, u), (u, m.add(Sink("sink")))]:
        m.connect(x.out, y.inp)
    return m


def walk_mm1(seed):
    """M/M/1 (lambda 0.5, mu 1) with a walk of 3 at speed 1.5 before the queue and of 4 at speed 2 after
    the server. A fixed delay keeps arrivals Poisson, so the walks add exactly 2 + 2 to the time in system."""
    m = Model(seed=seed)
    sp = m.space = Space()
    sp.point("door", 0, 0), sp.point("desk", 3, 0), sp.point("exit", 3, 4)
    sp.path("door", "desk"), sp.path("desk", "exit")
    blocks = [m.add(b) for b in (Source("src", dist.expo(2.0), place="door"), Move("there", speed=1.5),
                                 Queue("q", place="desk"), Delay("s", dist.expo(1.0), capacity=1),
                                 Move("away", to="exit", speed=2), Sink("sink"))]
    for a, b in zip(blocks, blocks[1:]):
        m.connect(a.out, b.inp)
    return m


def corridor(seed):
    """A corridor that holds 3: a walk of 6 at speed 4 (1.5 each), arrivals at rate 2 turned away when
    it is full. An M/G/3/3 loss system, whose loss does not depend on the shape of the service time."""
    m = Model(seed=seed)
    sp = m.space = Space()
    sp.point("near", 0, 0), sp.point("far", 6, 0)
    sp.path("near", "far")
    blocks = [m.add(b) for b in (Source("src", dist.expo(0.5), place="near"),
                                 Move("corridor", to="far", speed=4, capacity=3, on_full="drop"), Sink("sink"))]
    for a, b in zip(blocks, blocks[1:]):
        m.connect(a.out, b.inp)
    return m


_mm1, _mmc, _mmck, _md1 = mmc(0.5, 1.0, 1), mmc(2.0, 1.0, 3), mmck(1.5, 1.0, 2, 5), md1(0.5, 1.0)
_jackson_L = (0.5 / 0.8) / (1 - 0.5 / 0.8)
_np, _pr = priority_nonpreemptive([0.3, 0.3], 1.0), priority_preemptive_resume([0.3, 0.3], 1.0)
_imp, _balk = mm1_impatience(0.8, 1.0, 0.5), mmck(0.9, 1.0, 1, 5)

_corridor = mmck(2.0, 1 / 1.5, 3, 3)

CASES = [
    Case("mm1", "M/M/1, lambda 0.5, mu 1: Queue then a 1-capacity Delay", station(0.5, dist.expo(1.0), 1), [
        Check("L", SYS("mean_in_system"), _mm1["L"]),
        Check("Lq", stat("block", "q", "mean_contents"), _mm1["Lq"]),
        Check("Wq", stat("block", "q", "mean_time"), _mm1["Wq"]),
        Check("W", SYS("mean_time_in_system"), _mm1["W"]),
    ]),
    Case("mmc", "M/M/3, lambda 2, mu 1 (Erlang C), plus Little's law", station(2.0, dist.expo(1.0), 3), [
        Check("L", SYS("mean_in_system"), _mmc["L"]),
        Check("Lq", stat("block", "q", "mean_contents"), _mmc["Lq"]),
        Check("L/(lambda W)", littles_ratio, 1.0, tol=0.03),
    ]),
    Case("mmck", "M/M/2/5 loss system: Queue capacity 3 drops", station(1.5, dist.expo(1.0), 2, 3, "drop"), [
        Check("P_block", SYS("loss_fraction"), _mmck["P_block"]),
        Check("L", SYS("mean_in_system"), _mmck["L"]),
    ]),
    Case("md1", "M/D/1, lambda 0.5, D 1 (Pollaczek-Khinchine)", station(0.5, 1.0, 1), [
        Check("L", SYS("mean_in_system"), _md1["L"]),
        Check("Lq", stat("block", "q", "mean_contents"), _md1["Lq"]),
    ]),
    Case("jackson", "M/M/1 with 20% feedback (Jackson network)", jackson, [
        Check("L", SYS("mean_in_system"), _jackson_L),
        Check("W", SYS("mean_time_in_system"), _jackson_L / 0.5),
    ]),
    Case("mm3_service", "M/M/3 through a Service block and a pool", mm3_service, [
        Check("L", SYS("mean_in_system"), mmc(2.0, 1.0, 3)["L"]),
        Check("utilization", stat("pool", "servers", "utilization"), 2 / 3),
    ], seed=21),
    Case("mm2_seize", "M/M/2 through Seize, Delay, Release", mm2_seize, [
        Check("L", SYS("mean_in_system"), mmc(1.0, 1.0, 2)["L"]),
    ], seed=21),
    Case("priority_nonpreemptive", "M/M/1, two classes, non-preemptive priority (Cobham)", two_class(False), [
        Check("W high", sojourn("sink_hi"), _np[0]),
        Check("W low", sojourn("sink_lo"), _np[1]),
    ], seed=21),
    Case("priority_preemptive", "M/M/1, two classes, preemptive resume", two_class(True), [
        Check("W high", sojourn("sink_hi"), _pr[0]),
        Check("W low", sojourn("sink_lo"), _pr[1]),
    ], seed=21),
    Case("failures", "One machine, exponential up 9 and repair 1", failing_machine, [
        Check("unavailability", stat("pool", "machine", "mean_failed"), 0.1),
    ], seed=21),
    # Each cycle is 20 busy minutes of clock (mean) plus the rest of the job in progress (mean 1,
    # memoryless), after which the machine fails at release: one failure per 21 busy minutes.
    Case("failures_busy_clock", "One machine busy half the time, busy-clock up 20, repair 1",
         busy_clock_machine, [
        Check("failures per busy minute", failures_per_busy_time, 1 / 21),
    ], seed=21),
    Case("mm1_impatience", "M/M/1+M, lambda 0.8, mu 1, patience rate 0.5 (Queue timeout)",
         impatient(0.8, 1.0, 0.5), [
        Check("P_abandon", per_rep_ratio(("block", "reneged", "entries"), ("system", "", "created")),
              _imp["P_abandon"]),
        Check("L", SYS("mean_in_system"), _imp["L"]),
    ]),
    Case("mm1_impatience_service", "M/M/1+M, lambda 0.8, mu 1, patience rate 0.5 (Service timeout)",
         impatient_service(0.8, 1.0, 0.5), [
        Check("P_abandon", per_rep_ratio(("block", "reneged", "entries"), ("system", "", "created")),
              _imp["P_abandon"]),
        Check("L", SYS("mean_in_system"), _imp["L"]),
    ]),
    Case("mm1k_balking", "M/M/1/5 modeled as balking via `accept`", balking(0.9, 1.0, 5), [
        Check("P_block", SYS("loss_fraction"), _balk["P_block"]),
        Check("L", SYS("mean_in_system"), _balk["L"]),
    ]),
    Case("batch_arrivals", "Poisson arrivals batched by 4 into a D=3.5 server", batch_arrivals, [
        Check("throughput", SYS("throughput"), 1.0),
    ]),
    Case("mm1_walk", "M/M/1 with a walk before the queue and one after the server", walk_mm1, [
        Check("W", SYS("mean_time_in_system"), _mm1["W"] + 2.0 + 2.0),
        Check("L", SYS("mean_in_system"), 0.5 * (_mm1["W"] + 4.0)),
        Check("Wq", stat("block", "q", "mean_time"), _mm1["Wq"]),
        Check("walk time", stat("block", "there", "mean_time"), 2.0, tol=1e-9),
        Check("distance", SYS("mean_distance"), 7.0, tol=1e-9),
    ]),
    Case("corridor_erlang_b", "A corridor for 3 as an M/G/3/3 loss system (Erlang B)", corridor, [
        Check("P_block", SYS("loss_fraction"), _corridor["P_block"]),
        Check("L", stat("block", "corridor", "mean_contents"), _corridor["L"]),
    ]),
]
