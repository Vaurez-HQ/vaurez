"""per_rep's ("data", name, metric) for data elements (charts and data, stage 1): warmup, pooling
over an agent type's agents, and data rows kept out of the generic custom metrics."""
import math
import statistics as st

import pytest

from vz import Agent, Model, dataset, output, param, statistics
from vz.stats import per_rep, summarize


def test_discrete_statistics_and_histogram_leave_out_rows_before_the_warmup():
    m = Model()
    m.statistics("s")
    m.histogram_data("h", bins=3)
    m.event("early", lambda main: (main.s.add(100), main.h.add(100)), at=1.0)
    late = [3, 1, 4, 1, 5]
    m.event("late", lambda main: [(main.s.add(v), main.h.add(v)) for v in late], at=3.0)
    got = per_rep(m.run(until=10, warmup=2).trace)[0]
    for name in ("s", "h"):
        assert got[("data", name, "count")] == 5
        assert got[("data", name, "mean")] == pytest.approx(st.fmean(late))
        assert (got[("data", name, "min")], got[("data", name, "max")]) == (1, 5)
        assert got[("data", name, "std")] == pytest.approx(st.stdev(late))


def test_continuous_statistics_are_weighted_by_time_over_the_window():
    def run(warmup):
        m = Model()
        m.statistics("level", continuous=True)
        for t, v in ((1.0, 2), (4.0, 5), (5.0, 1)):
            m.event(f"at{int(t)}", lambda main, v=v: main.level.add(v), at=t)
        return per_rep(m.run(until=10, warmup=warmup).trace)[0]
    got = run(0)
    assert got[("data", "level", "mean")] == pytest.approx(16 / 9)  # from the first add, as in the model
    assert got[("data", "level", "count")] == 3
    got = run(4.5)  # 5 is held at the warmup: 5 over [4.5, 5), 1 over [5, 10]
    assert got[("data", "level", "mean")] == pytest.approx(7.5 / 5.5)
    assert got[("data", "level", "count")] == 1
    assert (got[("data", "level", "min")], got[("data", "level", "max")]) == (1, 5)
    mean = 7.5 / 5.5
    assert got[("data", "level", "std")] == pytest.approx(math.sqrt((25 * 0.5 + 1 * 5) / 5.5 - mean ** 2))


def test_dataset_and_output_metrics():
    m = Model()
    m.dataset("ds", value=lambda main: main.now * 2, every=1.0)
    m.output("o", value=lambda main: 7.5)
    got = per_rep(m.run(until=10, warmup=2.5).trace)[0]
    assert got[("data", "ds", "count")] == 7  # samples at 3 .. 9
    assert got[("data", "ds", "mean")] == pytest.approx(st.fmean([6, 8, 10, 12, 14, 16, 18]))
    assert got[("data", "ds", "last")] == 18
    assert got[("data", "o", "value")] == 7.5


class Shopper(Agent):
    budget = param(1.0)
    spend = statistics()
    level = statistics(continuous=True)
    worth = output(value=lambda self: self.budget * 10)

    def on_startup(self):
        self.spend.add(self.budget)
        self.level.add(self.budget)
        self.after(5.0, lambda: self.population.remove(self) if self.budget == 1 else None)


def test_an_agent_types_element_pools_every_agents_values():
    m = Model()
    m.population("shoppers", Shopper, size=3, init={"budget": lambda i: i + 1.0})
    got = per_rep(m.run(until=10).trace)[0]
    assert got[("data", "spend", "count")] == 3 and got[("data", "spend", "mean")] == pytest.approx(2.0)
    # levels 1 over [0, 5) (then removed), 2 and 3 over [0, 10]: area 5 + 20 + 30 over time 25
    assert got[("data", "level", "mean")] == pytest.approx(55 / 25)
    assert got[("data", "worth", "value")] == pytest.approx(25.0)  # the two left at the end


def test_data_rows_stay_out_of_the_custom_metrics_and_user_rows_stay_in():
    m = Model()
    m.statistics("s")
    m.event("e", lambda main: (main.s.add(1), main.emit({"v": 4})), at=1.0)
    got = per_rep(m.run(until=2).trace)[0]
    assert got[("custom", "model v", "count")] == 1 and got[("custom", "model v", "sum")] == 4
    assert not any(k[0] == "custom" and "data" in k[1] for k in got)


def test_an_element_with_no_values_has_a_zero_count_and_missing_numbers():
    m = Model()
    m.statistics("s")
    m.dataset("d")
    m.output("o", value=lambda main: None)
    got = per_rep(m.run(until=2, replications=2).trace)
    assert got[0][("data", "s", "count")] == 0 and math.isnan(got[0][("data", "s", "mean")])
    assert got[0][("data", "d", "count")] == 0 and math.isnan(got[0][("data", "o", "value")])
    s = summarize(m.run(until=2, replications=2).trace)
    assert s[("data", "s", "count")].mean == 0 and s[("data", "o", "value")].n == 0
