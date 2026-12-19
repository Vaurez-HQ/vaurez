"""Experiments read data elements: metric scope `data` (charts and data, stage 1)."""
import pytest

from vz import Agent, Model, output
from vz.experiments import ExperimentError, choices, run_experiment
from vz.stats import summarize


class Shop(Agent):
    worth = output(value=lambda self: self.rng.random())


def make(inputs, seed):
    m = Model(seed=seed)
    m.statistics("gaps")
    m.event("e", lambda main: main.gaps.add(main.rng.expovariate(inputs["k"])), rate=1.0)
    m.population("shops", Shop, size=3)
    return m


def recipe(**metrics):
    return {"vz_experiment": 1, "mode": "variation", "until": 50, "seed": 4, "replications": 4,
            "inputs": {"k": {"default": 2.0}}, "metrics": metrics, "grid": {"k": [2.0]}}


def test_a_data_metric_gives_what_summarize_gives():
    res = run_experiment(make, recipe(gap=["data", "gaps", "mean"], n=["data", "gaps", "count"], worth=["data", "worth", "value"]))
    want = summarize(make({"k": 2.0}, 4).run(until=50, replications=4).trace)
    got = {r["metric"]: r["mean"] for r in res.summary}
    assert got["gap"] == want[("data", "gaps", "mean")].mean
    assert got["n"] == want[("data", "gaps", "count")].mean
    assert got["worth"] == want[("data", "worth", "value")].mean


@pytest.mark.parametrize("metric, message", [
    (["data", "gaps", "median"], "no data metric 'median'"),
    (["data", "worth", "mean"], "metrics.m: data element 'worth' is an output; it has value"),
    (["data", "nothing", "mean"], "metrics.m: no data 'nothing' in the model"),
])
def test_a_wrong_data_metric_is_refused(metric, message):
    with pytest.raises(ExperimentError, match=message):
        run_experiment(make, recipe(m=metric))


def test_choices_offer_each_data_element_by_its_kind():
    doc = {"vz_model": 1, "data": [{"name": "gaps", "kind": "statistics"}, {"name": "pts", "kind": "dataset"}],
           "agents": [{"name": "Shop", "data": [{"name": "worth", "kind": "output", "value": {"code": "1"}}]},
                      {"name": "Unused", "data": [{"name": "h", "kind": "histogram"}]}],
           "populations": [{"name": "shops", "agent": "Shop"}]}
    assert choices(doc)["metrics"]["data"] == {"gaps": ["count", "mean", "min", "max", "std"],
                                               "pts": ["count", "mean", "last"], "worth": ["value"]}
    assert choices({"vz_model": 1})["metrics"]["data"] == {}
    assert choices({"vz_model": 1, "data": "x", "agents": [{"name": "A", "data": [3]}]})["metrics"]["data"] == {}


def test_a_recipe_on_kanjurmarg_reads_its_histogram_data_as_the_stats_do(tmp_path):
    """Acceptance item 5: a recipe's data metric is the number summarize gives (the report's Data
    table prints summarize's estimate), on the shipped Kanjurmarg file."""
    from pathlib import Path
    from vz.modelfile import load
    model = Path(__file__).parents[2] / "examples/dogfood/kanjurmarg.vz.json"
    spec = {"vz_experiment": 1, "mode": "variation", "until": 60, "seed": 1001, "replications": 3,
            "inputs": {"multiplier": {"kind": "param", "id": "multiplier"}},
            "metrics": {"fob2": ["data", "fob2_util_hist", "mean"], "fob3": ["data", "fob3_util_hist", "mean"],
                        "minutes": ["data", "fob2_util_hist", "count"]},
            "grid": {"multiplier": [1.0]}}
    res = run_experiment(model, spec, out=tmp_path / "out")
    want = summarize(load(model).run(until=60, replications=3).trace)
    got = {r["metric"]: r for r in res.summary}
    for name, key in (("fob2", "fob2_util_hist"), ("fob3", "fob3_util_hist")):
        assert got[name]["mean"] == want[("data", key, "mean")].mean
        assert got[name]["half"] == want[("data", key, "mean")].half
    assert got["minutes"]["mean"] == 59
    assert "fob2" in (tmp_path / "out" / "summary.csv").read_text()
