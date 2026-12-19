"""What the editor needs from experiments: the choices a model offers, a recipe's problems without
running it, progress per replication, sensitivity swings, and the recipe file's text."""
import copy
import json
from pathlib import Path

import pytest

from vz import experiments, modelfile
from vz.experiments import ExperimentError, check_recipe, choices, dumps_recipe, run_experiment, same_json, swings

ROOT = Path(__file__).parents[2]
DOG = ROOT / "examples/dogfood"
RECIPES = sorted(DOG.glob("*.vzexp.json"))
MM1 = ROOT / "examples/mm1.vz.json"


def models():
    return sorted({*ROOT.glob("examples/*.vz.json"), *DOG.glob("*.vz.json")})


@pytest.mark.parametrize("path", models(), ids=lambda p: p.name)
def test_every_input_offered_binds(path):
    doc = modelfile.read(path)
    offered = choices(doc)
    names = [c["name"] for c in offered["inputs"]]
    assert len(names) == len(set(names))
    for c in offered["inputs"]:
        steps, value = experiments._bind(doc, c["name"], c["binding"])  # nothing offered is refused
        assert experiments._same(value, c["value"])
    if not modelfile.errors(modelfile.problems(doc)) and offered["inputs"]:
        # and each one runs the checks of a whole recipe, at its own value
        first = offered["inputs"][0]
        spec = {"vz_experiment": 1, "mode": "variation", "until": 10, "seed": 1, "replications": 1,
                "inputs": {first["name"]: first["binding"]}, "metrics": {"made": ["system", "", "created"]},
                "grid": {first["name"]: [first["value"]]}}
        assert check_recipe(path, spec) == {"problems": [], "cases": 1}


@pytest.mark.parametrize("path", models(), ids=lambda p: p.name)
def test_every_metric_offered_is_known(path):
    doc = modelfile.read(path)
    offered = choices(doc)["metrics"]
    ids = {"block": {x["id"]: x["type"] for x in doc.get("blocks", [])}, "pool": {x["id"] for x in doc.get("pools", [])},
           "var": {x["name"] for x in doc.get("vars", []) if x.get("traced", True)},
           "population": {x["name"] for x in doc.get("populations", [])}}
    keys = {f"m{i}": [scope, id, m] for i, (scope, id, m) in enumerate(
        [("system", "", m) for m in offered["system"]]
        + [(s, id, m) for s in ("block", "pool", "var", "population") for id, ms in offered[s].items() for m in ms])}
    spec = {"vz_experiment": 1, "mode": "monte_carlo", "until": 1, "seed": 1, "replications": 2, "metrics": keys}
    experiments._settings(spec)
    experiments._known(keys, ids)  # raises on a metric the block's type never measures


def test_choices_on_the_hospital():
    offered = choices(modelfile.read(DOG / "hospital_floor.vz.json"))
    by = {json.dumps(c["binding"], sort_keys=True): c for c in offered["inputs"]}
    night = by[json.dumps({"kind": "pool", "id": "doctors", "path": ["schedule", 0, 1]}, sort_keys=True)]
    assert night["value"] == 3 and night["name"] == "doctors_schedule_0_1"
    assert by[json.dumps({"kind": "block", "id": "arrivals", "path": ["interarrival", "args", 0]}, sort_keys=True)]["value"] == 10.0
    assert by[json.dumps({"kind": "pool", "id": "beds", "path": ["capacity"]}, sort_keys=True)]["value"] == 8
    assert not any(c["binding"].get("path", [""])[0] == "period" for c in offered["inputs"])  # code is not an input
    m = offered["metrics"]
    assert "mean_wait" in m["block"]["get_bed"] and "mean_wait" not in m["block"]["discharged"]
    assert m["pool"]["doctors"] == list(experiments.FAMILIES["pool"])
    assert m["system"] == list(experiments.FAMILIES["system"])


def test_choices_offer_params_vars_and_statechart_states():
    k = choices(modelfile.read(DOG / "kanjurmarg.vz.json"))
    assert {"name": "multiplier", "binding": {"kind": "param", "id": "multiplier"}, "value": 1.0,
            "field": "param"} in k["inputs"]
    assert set(k["metrics"]["var"]) >= {"fob2", "fob3", "direct_pf1", "fob2_mean_util", "fob3_mean_util"}
    bass = choices(modelfile.read(DOG / "bass.vz.json"))["metrics"]["population"]["people"]
    assert {"adoption.Potential.mean", "adoption.Adopter.final"} <= set(bass)


def test_choices_never_raise_on_a_broken_document():
    for doc in ({}, [], {"blocks": [1, {"id": 3}], "pools": "x", "params": [{"name": None}]},
                {"populations": [{"name": "p", "agent": "Nope"}], "agents": [{"name": 1, "statecharts": 3}]}):
        out = choices(doc)
        assert set(out) == {"inputs", "metrics"}


@pytest.mark.parametrize("path", RECIPES, ids=lambda p: p.name)
def test_every_shipped_recipe_is_offered_and_clean(path):
    model, spec = experiments.load_recipe(path)
    offered = choices(modelfile.read(model))
    bindings = [c["binding"] for c in offered["inputs"]]
    for decl in spec.get("inputs", {}).values():
        assert decl in bindings
    for scope, id, m in spec["metrics"].values():
        assert m in (offered["metrics"]["system"] if scope == "system" else offered["metrics"][scope][id])
    found = check_recipe(model, spec)
    assert found["problems"] == [] and found["cases"] >= 1


@pytest.mark.parametrize("path", RECIPES, ids=lambda p: p.name)
def test_recipe_text_round_trips(path):
    text = path.read_text(encoding="utf-8")
    assert dumps_recipe(json.loads(text)) == text


def hospital(**over):
    model, spec = experiments.load_recipe(DOG / "hospital_floor_variation.vzexp.json")
    spec.update(over)
    return model, spec


@pytest.mark.parametrize("change, where", [
    ({"inputs": {"x": {"kind": "block", "id": "nope", "path": ["capacity"]}}, "grid": {"x": [1]}}, "inputs.x"),
    ({"metrics": {"w": ["block", "discharged", "mean_wait"]}}, "metrics.w"),
    ({"grid": {}}, "grid"),
    ({"until": -1}, "until"),
    ({"inputs": "no"}, "inputs"),
    ({"inputs": {"x": {"kind": "block", "id": ["unhashable"], "path": ["capacity"]}}}, None),
])
def test_check_recipe_gives_the_problem_and_never_raises(change, where):
    model, spec = hospital(**change)
    found = check_recipe(model, spec)
    assert len(found["problems"]) == 1 and found["cases"] is None
    problem = found["problems"][0]
    assert set(problem) == {"where", "message"} and problem["message"]
    if where is not None:
        assert problem["where"] == where
        with pytest.raises(ExperimentError, match=f"^{where}: "):  # the same words a run would stop with
            run_experiment(model, spec)


def test_check_recipe_of_a_model_that_is_not_there(tmp_path):
    found = check_recipe(tmp_path / "gone.vz.json", hospital()[1])
    assert found["problems"][0]["where"] == "model"


def mm1(**over):
    spec = {"vz_experiment": 1, "mode": "variation", "until": 200, "seed": 3, "replications": 2,
            "inputs": {"servers": {"kind": "block", "id": "server", "path": ["capacity"]}},
            "metrics": {"done": ["system", "", "destroyed"]}, "grid": {"servers": [1, 2]}}
    spec.update(over)
    return spec


def test_on_rep_reports_each_replication_and_changes_nothing():
    seen, done = [], []
    with_calls = run_experiment(MM1, mm1(), on_rep=lambda case, rep: seen.append((case, rep)),
                                progress=lambda c: done.append(c["case"]))
    assert seen == [(0, 0), (0, 1), (1, 0), (1, 1)] and done == [0, 1]
    assert with_calls.data == run_experiment(MM1, mm1()).data


def test_swings_sort_inputs_by_their_reach():
    spec = mm1(mode="sensitivity", inputs={"servers": {"kind": "block", "id": "server", "path": ["capacity"]},
                                           "gap": {"kind": "block", "id": "arrivals", "path": ["interarrival", "args", 0]}},
               axes={"servers": [1, 2, 3], "gap": [0.9, 3.0]})
    spec.pop("grid")
    doc = modelfile.read(MM1)
    assert any(c["binding"] == spec["inputs"]["gap"] for c in choices(doc)["inputs"]), "mm1 changed shape"
    result = run_experiment(MM1, spec)
    out = swings(result.data)["done"]
    base = result.data["cases"][0]["summary"]["done"]["mean"]
    assert out["base"] == base
    axes = out["axes"]
    assert [a["axis"] for a in axes] == sorted(["servers", "gap"], key=lambda n: -next(
        a["swing"] for a in axes if a["axis"] == n))
    for a in axes:
        means = [r["mean"] for r in result.summary if r.get("axis") == a["axis"] and r["metric"] == "done"]
        assert a["low"] == min(means + [base]) and a["high"] == max(means + [base])
        assert a["swing"] == a["high"] - a["low"]
    assert swings(run_experiment(MM1, mm1()).data) is None  # only sensitivity has swings


def test_same_json_keeps_flags_numbers_and_order_apart():
    assert same_json({"a": [1, 2.0]}, {"a": [1.0, 2]})
    assert not same_json({"a": 1}, {"a": True})
    assert not same_json({"a": 1, "b": 2}, {"b": 2, "a": 1})
    assert not same_json([1], [1, 2])
    assert same_json(None, None) and not same_json(None, 0)


def test_dumps_recipe_of_an_edited_recipe_loads_back():
    model, spec = hospital()
    spec = copy.deepcopy(spec)
    spec["model"] = "hospital_floor.vz.json"
    spec["baseline"] = {"night_doctors": 4}
    assert json.loads(dumps_recipe(spec)) == spec
