"""Experiments over Main's params, with var and population metrics (agent layer, stage 1)."""
import json

import pytest

from vz import Agent, Model, param
from vz.experiments import ExperimentError, run_experiment

DOC = {
    "vz_model": 1, "seed": 1,
    "params": [{"name": "rate", "default": 1.0}, {"name": "label", "default": "x"}],
    "vars": [{"name": "made", "initial": 0}],
    "events": [{"name": "arrive", "trigger": "rate", "rate": {"code": "self.rate"},
                "action": ["self.made += 1", "self.ps.add()"]}],
    "populations": [{"name": "ps", "agent": "P"}],
    "agents": [{"name": "P", "on_startup": "self.after(2.0, self.main.ps.remove, self)"}],
}


def recipe(**more):
    return {"vz_experiment": 1, "mode": "variation", "until": 200, "seed": 3, "replications": 3,
            "inputs": {"rate": {"kind": "param", "id": "rate"}},
            "metrics": {"made": ["var", "made", "final"], "size": ["population", "ps", "mean_size"]},
            "grid": {"rate": [1.0, 2.0]}, **more}


@pytest.fixture
def path(tmp_path):
    p = tmp_path / "m.vz.json"
    p.write_text(json.dumps(DOC))
    return p


def test_a_param_input_varies_main_and_var_and_population_metrics_come_back(path):
    res = run_experiment(path, recipe())
    means = {(r["inputs"]["rate"], r["metric"]): r["mean"] for r in res.summary}
    assert means[(1.0, "made")] == pytest.approx(200, rel=0.15)
    assert means[(2.0, "made")] == pytest.approx(400, rel=0.15)
    assert means[(2.0, "size")] == pytest.approx(4.0, rel=0.15)  # Little: rate 2 times life 2


@pytest.mark.parametrize("change, message", [
    (dict(inputs={"rate": {"kind": "param", "id": "speed"}}), "inputs.rate: no param 'speed' in the model"),
    (dict(inputs={"rate": {"kind": "param", "id": "label"}}), "inputs.rate: binds \"x\""),
    (dict(inputs={"rate": {"kind": "param", "id": "rate", "path": ["x"]}}), "inputs.rate: a param input is"),
    (dict(metrics={"m": ["var", "nope", "final"]}), "metrics.m: no var 'nope' in the model"),
    (dict(metrics={"m": ["population", "ps", "size"]}), "metrics.m: no population metric 'size'"),
])
def test_bad_param_inputs_and_metrics_are_refused(path, change, message):
    with pytest.raises(ExperimentError, match=message.replace("(", r"\(")):
        run_experiment(path, recipe(**change))


class P(Agent):
    life = param(2.0)


def factory(inputs, seed):
    m = Model(seed=seed)
    m.param("rate", inputs["rate"])
    m.var("made", 0)

    def arrive(main):
        main.made += 1
        a = main.ps.add()
        main.after(a.life, main.ps.remove, a)

    m.event("arrive", arrive, rate=lambda main: main.rate)
    m.population("ps", P)
    return m


def test_the_python_factory_gives_what_the_file_gives(path):
    spec = recipe(inputs={"rate": {"default": 1.0}})
    a = run_experiment(factory, spec)
    b = run_experiment(path, recipe())
    assert [r["mean"] for r in a.summary] == [r["mean"] for r in b.summary]


def test_the_kanjurmarg_recipe_runs_and_its_python_factory_agrees():
    import runpy
    from pathlib import Path
    from vz.experiments import load_recipe
    root = Path(__file__).parents[2]
    model, spec = load_recipe(root / "examples/dogfood/kanjurmarg_scenarios.vzexp.json")
    spec.update(replications=2, grid={"multiplier": [1.0, 1.2]})
    from_file = run_experiment(model, spec)
    factory = runpy.run_path(str(root / "examples/dogfood/kanjurmarg.py"))["scenarios"]
    from_python = run_experiment(factory, {**spec, "inputs": {"multiplier": {"default": 1.0}}})
    assert [r["mean"] for r in from_file.summary] == [r["mean"] for r in from_python.summary]
    assert from_file.summary[0]["metric"] == "fob2_crossings" and 3800 < from_file.summary[0]["mean"] < 4500
