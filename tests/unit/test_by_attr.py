"""Metrics grouped by an entity attribute or a unit attribute (F14)."""
import json
import statistics

import pytest

from helpers import chain, rows
from vz import Entity, Model, traced
from vz.blocks import SelectOutput, Service, Sink, Source
from vz.resources import ResourcePool
from vz.core.trace import rows as trace_rows
from vz.stats import summarize


class Job(Entity):
    kind = traced("a")


def two_kinds():
    """Kinds alternate a, b, a, ...; b jobs go to a lost Sink half the time (by id)."""
    m = Model()
    p = m.add(ResourcePool("p", 1, unit_attrs=lambda i: {"crew": "x"}))
    n = iter(range(10**6))
    src = m.add(Source("src", 1.0, limit=6, entity=lambda: Job(kind="ab"[next(n) % 2])))
    svc = m.add(Service("svc", p, 1.5))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: 1 if e.kind == "b" and e.id % 4 == 1 else 0, n=2))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, sel.inp)
    m.connect(sel.outs[0], m.add(Sink("done")).inp)
    m.connect(sel.outs[1], m.add(Sink("lost", lost=True)).inp)
    return m


def test_by_entity_attribute_matches_a_hand_computation():
    r = two_kinds().run(until=30)
    st = summarize(r.trace, by=["kind"])
    born, end, kind, enter, wait = {}, {}, {}, {}, {}
    for t, k, e, b, p, d in rows(r):
        if k == "create":
            born[e], kind[e] = t, json.loads(d)["attrs"]["kind"]
        elif k == "destroy":
            end[e] = (t, d)
        elif k == "enter" and b == "svc":
            enter[e] = t
        elif k == "seize":
            wait[e] = t - enter[e]
    for v in "ab":
        es = [e for e in born if kind[e] == v]
        done = [end[e][0] - born[e] for e in es if end[e][1] is None]
        lost = [e for e in es if end[e][1] == '{"lost": true}']
        assert st[("by kind", v, "created")].mean == len(es)
        assert st[("by kind", v, "mean_time_in_system")].mean == pytest.approx(statistics.fmean(done))
        assert st[("by kind", v, "loss_fraction")].mean == pytest.approx(len(lost) / len(es))
        assert st[("by kind", v, "mean_wait svc")].mean == pytest.approx(statistics.fmean(wait[e] for e in es))
    assert ("by kind", "a", "mean_time_in_system") in st and summarize(r.trace) == summarize(r.trace, by=())


def test_by_unit_attribute_splits_pool_metrics():
    m = Model()
    p = m.add(ResourcePool("p", schedule=[(0, 3), (10, 1)], unit_attrs=lambda i: {"crew": "xyx"[i]}))
    chain(m, Source("src", 1.0, limit=3), Service("svc", p, 4.0), Sink("k"))
    r = m.run(until=20)
    # units 0:x 1:y 2:x; jobs 1..5 on 0, 2..6 on 1, 3..7 on 2; capacity 3 to 10, then unit 0 only
    st = summarize(r.trace, by=["crew"])
    g = lambda v, k: st[("pool by crew", f"p {v}", k)].mean
    assert (g("x", "mean_busy"), g("y", "mean_busy")) == (pytest.approx(8 / 20), pytest.approx(4 / 20))
    assert (g("x", "mean_capacity"), g("y", "mean_capacity")) == (pytest.approx((2 * 10 + 10) / 20), pytest.approx(10 / 20))
    assert g("x", "utilization") == pytest.approx(8 / 30)
    assert (0.0, "capacity", None, None, None, '{"capacity": 3, "units": [{"crew": "x"}, {"crew": "y"}, {"crew": "x"}]}') in rows(r)


def test_entities_without_the_attribute_and_pools_without_unit_attrs_are_skipped():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    chain(m, Source("src", 1.0, limit=2), Service("svc", p, 0.5), Sink("k"))
    st = summarize(m.run(until=5).trace, by=["kind"])
    assert not [k for k in st if k[0].endswith("by kind")]


def test_hospital_ed_per_acuity_matches_a_hand_computation():
    import runpy
    from pathlib import Path
    model = runpy.run_path(str(Path(__file__).parents[2] / "examples/dogfood/hospital_ed.py"))["model"]
    r = model.run(until=6000, warmup=1000, replications=2)
    st = summarize(r.trace, by=["acuity"])
    born, acu, end = {}, {}, {}
    for rep, _, t, kind, e, b, _, _, _, d in trace_rows(r.trace):
        if kind == "create" and b == "arrivals":
            born[(rep, e)], acu[(rep, e)] = t, json.loads(d)["attrs"]["acuity"]
        elif kind == "destroy" and b in ("discharged", "lwbs"):
            end[(rep, e)] = (b, t)
    for a in range(1, 6):
        d2d, lwbs = [], []
        for rep in range(2):
            ks = [k for k in born if k[0] == rep and acu[k] == a and born[k] >= 1000]
            done = [end[k][1] - born[k] for k in ks if k in end and end[k][0] == "discharged"]
            d2d.append(statistics.fmean(done))
            lwbs.append(sum(k in end and end[k][0] == "lwbs" for k in ks) / len(ks))
        assert st[("by acuity", str(a), "mean_time_in_system")].mean == pytest.approx(statistics.fmean(d2d))
        assert st[("by acuity", str(a), "loss_fraction")].mean == pytest.approx(statistics.fmean(lwbs))
