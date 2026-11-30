"""Oracle: the same networks in vz and in Ciw 3.x must agree on mean time in system.

Each network runs 20 replications in each tool (until 2000, warmup 200). The per replication means are
compared with a Welch interval at 99%, which must cover 0. Seeds are fixed (vz `VZ_SEED`, Ciw
`CIW_SEEDS`); never tune them. A mismatch is a bug in one of the two tools until proven otherwise.

Mapping notes (read from ref/ciw, Ciw 3.2.7):
- Ciw `queue_capacities` is the waiting room excluding servers; the node holds queue + servers
  (`node_capacity = queueing_capacity + c`). vz uses a Queue with that capacity for the waiting room
  and a Delay or Service with capacity c for the servers.
- Ciw blocking is Type I: a customer whose next node is full stays in its server, holding it. In vz the
  blocked entity stays in its Delay holding capacity, which is the same. Blocked customers are released
  FIFO across upstream nodes in both.
- External arrivals that find node 1 full are rejected in Ciw (a "rejection" record, no departure).
  vz models that with `on_full="drop"` on the first Queue. Dropped entities count in neither metric.
- Ciw baulking functions get `n`, the number at the node (waiting + in service); they return a baulk
  probability. vz uses `accept` on the Queue with the same count and `on_full="drop"`.
- Ciw reneging: patience runs from arrival at the node and only while waiting (`not ind.server`), the
  same as a vz Queue `timeout`. Renegers leave the system in both and count toward time in system.
- Ciw priority classes: lower number is higher priority; `(mapping, ["resume"])` preempts the lowest
  priority customer in service and resumes its remaining time. vz: Service with `preempt=True`,
  `on_preempted="resume"`, higher number is higher priority.
- Ciw records are per node visit. Time in system is per individual: first `arrival_date` to the last
  `exit_date`, for individuals in the exit node created after warmup, excluding baulks and rejections.
  In vz it is `mean_time_in_system` (create to Sink destroy).
"""
from collections import defaultdict

import ciw
import pytest

from vz import Entity, Model, dist
from vz.blocks import Delay, Queue, SelectOutput, Service, Sink, Source
from vz.resources import ResourcePool
from vz.stats import per_rep, welch

UNTIL, WARMUP, REPS = 2000, 200, 20
VZ_SEED = 101
CIW_SEEDS = range(1000, 1000 + REPS)
Exp, Det = ciw.dists.Exponential, ciw.dists.Deterministic


def ciw_sojourns(network, by_class=False):
    """Per replication mean time in system (per class if `by_class`)."""
    out = defaultdict(list)
    for s in CIW_SEEDS:
        ciw.seed(s)
        q = ciw.Simulation(network)
        q.simulate_until_max_time(UNTIL)
        times = defaultdict(list)
        for ind in q.nodes[-1].all_individuals:
            recs = ind.data_records
            if any(r.record_type in ("baulk", "rejection") for r in recs):
                continue
            start = min(r.arrival_date for r in recs)
            if start >= WARMUP:
                t = max(r.exit_date for r in recs) - start
                times[None].append(t)
                if by_class:
                    times[ind.customer_class].append(t)
        for k, v in times.items():
            out[k].append(sum(v) / len(v))
    return out


def vz_sojourns(model):
    return [x[("system", "", "mean_time_in_system")]
            for x in per_rep(model.run(until=UNTIL, warmup=WARMUP, replications=REPS).trace)]


def assert_agree(a, b, what):
    w = welch(a, b)
    assert abs(w.mean) <= w.half99, (
        f"{what}: vz - Ciw = {w.mean:.4f} ± {w.half99:.4f} (99%, df {w.df:.1f}); "
        f"vz seed {VZ_SEED}, Ciw seeds {CIW_SEEDS.start}..{CIW_SEEDS.stop - 1}")


def station(m, i, mean_service, qcap=float("inf"), on_full="block", **qkw):
    q = m.add(Queue(f"q{i}", capacity=qcap, on_full=on_full, **qkw))
    s = m.add(Delay(f"s{i}", dist.expo(mean_service), capacity=1))
    m.connect(q.out, s.inp)
    return q, s


def test_tandem_finite_buffers_type1_blocking():
    m = Model(seed=VZ_SEED)
    src = m.add(Source("src", dist.expo(1.0)))
    q1, s1 = station(m, 1, 1 / 1.2, qcap=2, on_full="drop")
    q2, s2 = station(m, 2, 1 / 1.1, qcap=1)
    m.connect(src.out, q1.inp)
    m.connect(s1.out, q2.inp)
    m.connect(s2.out, m.add(Sink("sink")).inp)
    net = ciw.create_network(arrival_distributions=[Exp(1.0), None], service_distributions=[Exp(1.2), Exp(1.1)],
                             number_of_servers=[1, 1], queue_capacities=[2, 1], routing=[[0.0, 1.0], [0.0, 0.0]])
    assert_agree(vz_sojourns(m), ciw_sojourns(net)[None], "tandem W")


def test_three_node_feedback():
    route = [[0.0, 0.6, 0.4], [0.2, 0.0, 0.0], [0.0, 0.3, 0.0]]
    mu = [2.5, 2.0, 1.5]
    m = Model(seed=VZ_SEED)
    src = m.add(Source("src", dist.expo(1.0)))
    sink = m.add(Sink("sink"))
    nodes = [station(m, i, 1 / mu[i]) for i in range(3)]
    m.connect(src.out, nodes[0][0].inp)
    for i, (_, s) in enumerate(nodes):
        sel = m.add(SelectOutput(f"sel{i}", probs=[*route[i], 1 - sum(route[i])]))
        m.connect(s.out, sel.inp)
        for j in range(3):
            m.connect(sel.outs[j], nodes[j][0].inp)
        m.connect(sel.outs[3], sink.inp)
    net = ciw.create_network(arrival_distributions=[Exp(1.0), None, None],
                             service_distributions=[Exp(r) for r in mu], number_of_servers=[1, 1, 1], routing=route)
    assert_agree(vz_sojourns(m), ciw_sojourns(net)[None], "feedback W")


def test_two_class_preemptive_resume():
    m = Model(seed=VZ_SEED)
    pool = m.add(ResourcePool("server", 1))
    hi = m.add(Source("hi", dist.expo(1 / 0.3), entity=lambda: Entity(cls=1)))
    lo = m.add(Source("lo", dist.expo(1 / 0.4), entity=lambda: Entity(cls=0)))
    svc = m.add(Service("svc", pool, dist.expo(1 / 1.2), priority=lambda e: e.cls, preempt=True,
                        on_preempted="resume"))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: e.cls, n=2))
    m.connect(hi.out, svc.inp)
    m.connect(lo.out, svc.inp)
    m.connect(svc.out, sel.inp)
    m.connect(sel.outs[0], m.add(Sink("sink_lo")).inp)
    m.connect(sel.outs[1], m.add(Sink("sink_hi")).inp)
    result = m.run(until=UNTIL, warmup=WARMUP, replications=REPS)
    net = ciw.create_network(arrival_distributions={"hi": [Exp(0.3)], "lo": [Exp(0.4)]},
                             service_distributions={"hi": [Exp(1.2)], "lo": [Exp(1.2)]},
                             number_of_servers=[1], priority_classes=({"hi": 0, "lo": 1}, ["resume"]))
    c = ciw_sojourns(net, by_class=True)
    assert_agree([x[("system", "", "mean_time_in_system")] for x in per_rep(result.trace)], c[None], "priority W")
    per_class = _per_rep_by_sink(result)
    assert_agree(per_class["sink_hi"], c["hi"], "priority W high")
    assert_agree(per_class["sink_lo"], c["lo"], "priority W low")


def _per_rep_by_sink(result):
    from vz.core.trace import rows
    born, per = {}, defaultdict(lambda: defaultdict(list))
    for rep, _, t, kind, e, b, *_, data in rows(result.trace):
        if kind == "create":
            born[(rep, e)] = t
        elif kind == "destroy" and data is None and born[(rep, e)] >= WARMUP:
            per[b][rep].append(t - born[(rep, e)])
    return {b: [sum(v) / len(v) for _, v in sorted(reps.items())] for b, reps in per.items()}


def test_reneging_deterministic_patience():
    m = Model(seed=VZ_SEED)
    src = m.add(Source("src", dist.expo(1.0)))
    q, s = station(m, 1, 1 / 1.1, timeout=1.5)
    m.connect(src.out, q.inp)
    m.connect(s.out, m.add(Sink("sink")).inp)
    m.connect(q.timeout_out, m.add(Sink("reneged")).inp)
    net = ciw.create_network(arrival_distributions=[Exp(1.0)], service_distributions=[Exp(1.1)],
                             number_of_servers=[1], reneging_time_distributions=[Det(1.5)])
    assert_agree(vz_sojourns(m), ciw_sojourns(net)[None], "reneging W")


def test_baulking_by_queue_length():
    m = Model(seed=VZ_SEED)
    src = m.add(Source("src", dist.expo(1.0)))
    nodes = {}
    q, s = station(m, 1, 1.0, on_full="drop", accept=lambda e, b: len(b.contents) + len(nodes["s"].contents) < 3)
    nodes["s"] = s
    m.connect(src.out, q.inp)
    m.connect(s.out, m.add(Sink("sink")).inp)
    net = ciw.create_network(arrival_distributions=[Exp(1.0)], service_distributions=[Exp(1.0)],
                             number_of_servers=[1],
                             baulking_functions=[lambda n, **kw: 1.0 if n >= 3 else 0.0])
    assert_agree(vz_sojourns(m), ciw_sojourns(net)[None], "baulking W")
