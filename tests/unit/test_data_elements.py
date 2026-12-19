"""Data elements (charts and data, stage 1): Data Set, Statistics, Histogram Data, Output on Main
and on agent types. Acceptance item 1 is the first five tests, on hand data."""
import json
import math
import statistics as st

import pytest

from vz import Agent, Model, SimError, dataset, histogram_data, output, param, statistics
from vz.core.trace import meta, rows
from vz.stats import t_quantile

VALUES = [3, 1, 4, 1, 5, 9, 2, 6, 5.5]


def data_rows(table, name=None):
    out = []
    for r in rows(table):
        if r[3] == "custom" and r[5] is None and r[9]:
            d = json.loads(r[9])
            if "data" in d and (name is None or d["data"] == name):
                out.append((r[0], r[2], r[4], d))
    return out


def feed(m, name, values, at=1.0):
    m.event("feed", lambda main: [getattr(main, name).add(v) for v in values], at=at)


def test_statistics_matches_the_statistics_module():
    m = Model()
    m.statistics("s")
    feed(m, "s", VALUES)
    res = m.run(until=10)
    s = m.main.s
    assert s.count == len(VALUES)
    assert s.mean == pytest.approx(st.fmean(VALUES), rel=1e-12)
    assert (s.min, s.max) == (min(VALUES), max(VALUES))
    assert s.std == pytest.approx(st.stdev(VALUES), rel=1e-12)
    assert s.sum == pytest.approx(math.fsum(VALUES), rel=1e-12)
    half = t_quantile(0.975, len(VALUES) - 1) * st.stdev(VALUES) / math.sqrt(len(VALUES))
    lo, hi = s.ci(0.95)
    assert lo == pytest.approx(st.fmean(VALUES) - half, rel=1e-12) and hi == pytest.approx(st.fmean(VALUES) + half, rel=1e-12)
    assert [d for *_, d in data_rows(res.trace)] == [{"data": "s", "v": v} for v in VALUES]
    assert {t for _, t, _, _ in data_rows(res.trace)} == {1.0}


def test_continuous_statistics_weights_the_level_by_time():
    m = Model()
    m.statistics("level", continuous=True)
    m.event("a", lambda main: main.level.add(2), at=1.0)  # 2 over [1, 4), 5 over [4, 5), 1 over [5, 10]
    m.event("b", lambda main: main.level.add(5), at=4.0)
    m.event("c", lambda main: main.level.add(1), at=5.0)
    seen = []
    m.event("look", lambda main: seen.append(main.level.mean), at=4.5)
    m.run(until=10)
    assert seen == [pytest.approx((2 * 3 + 5 * 0.5) / 3.5)]
    lv = m.main.level
    assert lv.mean == pytest.approx((2 * 3 + 5 * 1 + 1 * 5) / 9)
    assert lv.count == 3 and (lv.min, lv.max) == (1, 5)
    mean = 16 / 9
    assert lv.std == pytest.approx(math.sqrt((4 * 3 + 25 * 1 + 1 * 5) / 9 - mean ** 2))


def test_histogram_bins_with_a_fixed_range_and_from_the_data():
    m = Model()
    m.histogram_data("fixed", bins=4, low=0, high=8)
    m.histogram_data("free", bins=4)
    fixed = [0, 1.9, 2, 3.99, 4, 7.9, 8, -1, 9]  # -1 and 9 are outside the range: counted, in no bin
    feed(m, "fixed", fixed)
    m.event("f2", lambda main: [main.free.add(v) for v in (1, 2, 2, 3, 5)], at=2.0)
    m.run(until=5)
    h = m.main.fixed
    assert h.bins() == [(0, 2, 2), (2, 4, 2), (4, 6, 1), (6, 8, 2)]
    assert h.count == 9 and h.mean == pytest.approx(st.fmean(fixed))
    assert m.main.free.bins() == [(1, 2, 1), (2, 3, 2), (3, 4, 1), (4, 5, 1)]
    assert m.main.free.mean == pytest.approx(13 / 5)


def test_an_output_is_worked_out_once_when_the_run_ends():
    m = Model()
    m.var("n", 0)
    m.event("tick", lambda main: setattr(main, "n", main.n + 1), every=1.0)
    m.output("final_n", value=lambda main: main.n * 0.5)
    res = m.run(until=10, replications=2)
    got = data_rows(res.trace, "final_n")
    assert [(rep, t, d) for rep, t, _, d in got] == [(0, 10, {"data": "final_n", "v": 5.0}), (1, 10, {"data": "final_n", "v": 5.0})]
    assert m.main.final_n.value == 5.0


def test_a_dataset_sampled_every_1_over_10_has_10_points():
    m = Model()
    m.dataset("ds", value=lambda main: main.now * 2, every=1.0)
    res = m.run(until=10)
    assert [(t, d["x"], d["v"]) for _, t, _, d in data_rows(res.trace)] == [(float(i), float(i), 2.0 * i) for i in range(10)]
    ds = m.main.ds
    assert ds.count == 10 and ds.last == (9.0, 18.0) and ds.mean == pytest.approx(9.0)


def test_a_dataset_by_hand_keeps_only_the_latest_n():
    m = Model()
    m.dataset("pts", keep=3)
    m.event("e", lambda main: [main.pts.add(i, i * i) for i in range(5)], at=0.5)
    res = m.run(until=1)
    assert m.main.pts.points == [(2, 4), (3, 9), (4, 16)]
    assert m.main.pts.count == 5 and len(data_rows(res.trace)) == 5
    assert m.main.pts.mean == pytest.approx(st.fmean([0, 1, 4, 9, 16]))


def test_dataset_sampling_starts_at_first():
    m = Model()
    m.dataset("ds", value=lambda main: 1, every=2.0, first=0.5)
    res = m.run(until=6)
    assert [t for _, t, _, _ in data_rows(res.trace)] == [0.5, 2.5, 4.5]


def test_elements_reset_every_replication():
    m = Model()
    m.statistics("s")
    m.histogram_data("h")
    m.dataset("d")
    m.event("e", lambda main: (main.s.add(main.s.count), main.h.add(1), main.d.add(0, main.d.count)), every=1.0)
    res = m.run(until=3, replications=3)
    by_rep = {}
    for rep, _, _, d in data_rows(res.trace, "s"):
        by_rep.setdefault(rep, []).append(d["v"])
    assert by_rep == {0: [0, 1, 2], 1: [0, 1, 2], 2: [0, 1, 2]}
    assert m.main.s.count == 3 and m.main.h.count == 3 and m.main.d.count == 3


class Shopper(Agent):
    budget = param(1.0)
    spend = statistics()
    track = dataset(value=lambda self: self.budget, every=1.0)
    life = output(value=lambda self: self.now - self.created_at)

    def on_startup(self):
        self.spend.add(self.budget)
        self.after(2.5, lambda: self.population.remove(self) if self.budget > 2 else None)


def test_agent_owned_elements_record_their_owner():
    m = Model()
    m.population("shoppers", Shopper, size=2, init={"budget": lambda i: i + 2.0})
    res = m.run(until=4)
    spend = [(e, d) for _, _, e, d in data_rows(res.trace, "spend")]
    assert spend == [(None, {"data": "spend", "v": 2.0, "owner": 0}), (None, {"data": "spend", "v": 3.0, "owner": 1})]
    # the agent removed at 2.5 stops sampling then and has no output; the other samples to the end
    track = [(t, d["owner"]) for _, t, _, d in data_rows(res.trace, "track")]
    assert track == [(0.0, 0), (0.0, 1), (1.0, 0), (1.0, 1), (2.0, 0), (2.0, 1), (3.0, 0)]
    assert [(t, d) for _, t, _, d in data_rows(res.trace, "life")] == [(4, {"data": "life", "v": 4.0, "owner": 0})]


def test_the_header_lists_data_elements_only_when_there_are_some():
    assert "data" not in meta(Model().run(until=1).trace)["graph"]
    m = Model()
    m.statistics("s", continuous=True)
    m.histogram_data("h", bins=5, low=0, high=10)
    m.dataset("d", value=lambda main: 0, every=2.0, keep=10)
    m.output("o", value=lambda main: 1)
    m.population("shoppers", Shopper)
    assert meta(m.run(until=1).trace)["graph"]["data"] == [
        {"name": "s", "kind": "statistics", "continuous": True},
        {"name": "h", "kind": "histogram", "bins": 5, "low": 0, "high": 10},
        {"name": "d", "kind": "dataset", "every": 2.0, "first": 0, "keep": 10},
        {"name": "o", "kind": "output"},
        {"name": "spend", "kind": "statistics", "continuous": False, "agent": "Shopper"},
        {"name": "track", "kind": "dataset", "every": 1.0, "first": 0, "keep": None, "agent": "Shopper"},
        {"name": "life", "kind": "output", "agent": "Shopper"},
    ]


def test_names_are_unique_per_owner_and_across_the_model():
    m = Model()
    m.statistics("a")
    with pytest.raises(ValueError, match="duplicate name 'a'"):
        m.param("a", 1)
    with pytest.raises(ValueError, match="duplicate name 'a'"):
        m.output("a", value=lambda main: 1)
    with pytest.raises(TypeError, match="engine uses this name"):
        type("Bad", (Agent,), {"id": statistics()})
    m = Model()
    m.statistics("spend")
    m.population("shoppers", Shopper)
    with pytest.raises(SimError, match="data element 'spend' is declared on main and on agent type 'Shopper'"):
        m.run(until=1)


def test_bad_values_and_declarations_are_refused():
    for bad in ("x", True, math.nan, math.inf, None):
        m = Model()
        m.statistics("s")
        m.event("e", lambda main, bad=bad: main.s.add(bad), at=1.0)
        with pytest.raises(SimError, match="main, statistics s: add takes a finite number"):
            m.run(until=2)
    m = Model()
    m.output("o", value=lambda main: "high")
    with pytest.raises(SimError, match="main, output o: the value must be a finite number or None"):
        m.run(until=1)
    with pytest.raises(ValueError, match="bins must be an int >= 1"):
        histogram_data(bins=0)
    with pytest.raises(ValueError, match="low must be below high"):
        histogram_data(low=3, high=3)
    with pytest.raises(ValueError, match="value and every go together"):
        dataset(value=lambda main: 1)
    with pytest.raises(TypeError, match="output: value must be a callable"):
        output(value=3)


def test_an_output_of_none_is_recorded_as_null():
    m = Model()
    m.output("o", value=lambda main: None)
    res = m.run(until=1)
    assert [d for *_, d in data_rows(res.trace)] == [{"data": "o", "v": None}]
