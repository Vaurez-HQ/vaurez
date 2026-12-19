"""Population metrics in stats (agent layer, stage 1)."""
import math

import pytest

from vz import Agent, Model, param
from vz.stats import per_rep


class Life(Agent):
    life = param(1.0)

    def on_startup(self):
        self.after(self.life, self.main.ps.remove, self)


def model(arrivals, until_life=None):
    m = Model(seed=7)
    m.population("ps", Life)
    for t, life in arrivals:
        m.event(f"e{t}".replace(".", "_"), lambda main, life=life: main.ps.add(life=life), at=t)
    return m


def test_population_metrics_hand_computed():
    # agents alive [1, 4), [2, 3), [5, 10 (end)): size 1 on [1,2), 2 on [2,3), 1 on [3,4), 0 on [4,5), 1 on [5,10]
    r = model([(1.0, 3.0), (2.0, 1.0), (5.0, 100.0)]).run(until=10)
    got = {k[2]: v for k, v in per_rep(r.trace)[0].items() if k[:2] == ("population", "ps")}
    assert got == {"created": 3, "removed": 2, "mean_size": pytest.approx(10 / 10 * 0.9), "max_size": 2,
                   "final_size": 1, "mean_time_alive": 2.0}


def test_warmup_counts_only_what_happens_after_it():
    r = model([(1.0, 3.0), (2.0, 1.0), (5.0, 100.0)]).run(until=10, warmup=2.5)
    got = {k[2]: v for k, v in per_rep(r.trace)[0].items() if k[:2] == ("population", "ps")}
    # size 2 on [2.5,3), 1 on [3,4), 0 on [4,5), 1 on [5,10]: area 1 + 1 + 5 = 7 over 7.5
    assert math.isnan(got.pop("mean_time_alive"))
    assert got == {"created": 1, "removed": 2, "mean_size": pytest.approx(7 / 7.5), "max_size": 2, "final_size": 1}


def test_models_without_populations_have_no_population_metrics():
    from helpers import golden_model
    assert not [k for k in per_rep(golden_model().run(until=10).trace)[0] if k[0] == "population"]


def test_littles_law_mean_size_is_rate_times_life():
    m = Model(seed=20261219)
    m.population("ps", Life)
    m.event("arrive", lambda main: main.ps.add(life=4.0), rate=2.5)
    r = m.run(until=2000, warmup=100, replications=5)
    est = r.stats[("population", "ps", "mean_size")]
    assert abs(est.mean - 10.0) <= est.half99, est


def test_a_population_that_never_had_an_agent_has_size_zero_not_missing():
    r = model([]).run(until=10, replications=2)
    for rep in per_rep(r.trace):
        got = {k[2]: v for k, v in rep.items() if k[:2] == ("population", "ps")}
        assert math.isnan(got.pop("mean_time_alive"))  # an average of no lives is missing, not 0
        assert got == {"created": 0, "removed": 0, "mean_size": 0.0, "max_size": 0, "final_size": 0}
