"""Statecharts in the header, the invariants, the stats, and experiments (statecharts, stage 1)."""
import json

import pytest

from vz import Agent, Model, state, statechart, transition
from vz.experiments import ExperimentError, run_experiment
from vz.invariants import InvariantError, check
from vz.stats import per_rep


class Flipper(Agent):
    sc = statechart(initial="A", states=[state("A"), state("B", initial="B1"), state("B1", parent="B")],
                    transitions=[transition("A", "B", timeout=2.0)])


def model(size=3, seed=0):
    m = Model(seed=seed)
    m.population("flips", Flipper, size=size)
    m.event("rm", lambda main: main.flips.remove(next(iter(main.flips))), at=6.0)
    return m


def test_header_lists_leaf_states_per_agent_type_only_when_a_model_has_charts():
    r = model().run(until=10)
    assert r.meta["graph"]["statecharts"] == {"Flipper": {"sc": ["A", "B1"]}}
    m = Model()
    m.population("p", type("Plain", (Agent,), {}))
    assert "statecharts" not in m.run(until=1).meta["graph"]


def test_state_counts_over_time_and_at_the_end():
    stats = per_rep(model().run(until=10, warmup=1.0).trace)[0]
    # 3 agents in A until 2, then in B1; one removed at 6. Over [1, 10]: A 3 * 1 / 9; B1 (3 * 4 + 2 * 4) / 9
    assert stats[("population", "flips", "sc.A.mean")] == pytest.approx(3 / 9)
    assert stats[("population", "flips", "sc.B1.mean")] == pytest.approx(20 / 9)
    assert stats[("population", "flips", "sc.A.final")] == 0
    assert stats[("population", "flips", "sc.B1.final")] == 2


def test_invariants_refuse_a_state_that_is_not_a_leaf_of_the_chart():
    r = model().run(until=10)
    t = r.trace.to_pylist()
    bad = [dict(x) for x in t]
    i = next(i for i, x in enumerate(bad) if x["kind"] == "attr")
    bad[i]["data"] = json.dumps({"sc": "B"})
    import pyarrow as pa
    with pytest.raises(InvariantError, match="statechart sc in 'B', which is not one of its leaf states"):
        check(pa.Table.from_pylist(bad, schema=r.trace.schema))


def test_experiment_reads_a_state_count_and_refuses_an_unknown_one():
    recipe = {"vz_experiment": 1, "mode": "monte_carlo", "until": 10, "seed": 1, "replications": 2,
              "inputs": {"k": {"default": 1}}, "metrics": {"b": ["population", "flips", "sc.B1.final"]}}
    res = run_experiment(lambda inputs, seed: model(seed=seed), recipe)
    assert res.cases[0]["summary"]["b"]["mean"] == 2
    recipe["metrics"] = {"b": ["population", "flips", "sc.B.final"]}
    with pytest.raises(ExperimentError, match="Flipper has no leaf state 'B' in statechart sc"):
        run_experiment(lambda inputs, seed: model(seed=seed), recipe)
    recipe["metrics"] = {"b": ["population", "flips", "sc.B1.max"]}
    with pytest.raises(ExperimentError, match="no population metric 'sc.B1.max'"):
        run_experiment(lambda inputs, seed: model(seed=seed), recipe)
