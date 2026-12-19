"""Experiments in the editor's server: the recipe files beside a model, the choices it offers, and
an experiment run as a child process with progress, cancel, and its kept result."""
import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vz import experiments
from vz.serve.edit import create_app

ROOT = Path(__file__).parents[2]
DOG = ROOT / "examples/dogfood"
URL = "http://127.0.0.1:8766"
H = "hospital_floor.vz.json"
SHIPPED = ["hospital_floor_monte_carlo", "hospital_floor_monte_carlo_sampled", "hospital_floor_sensitivity",
           "hospital_floor_variation"]


@pytest.fixture
def folder(tmp_path):
    for p in [DOG / H, DOG / "kanjurmarg.vz.json", *DOG.glob("*.vzexp.json"), ROOT / "examples/mm1.vz.json"]:
        shutil.copy(p, tmp_path / p.name)
    return tmp_path


@pytest.fixture
def client(folder):
    app = create_app(folder, None)
    yield TestClient(app, base_url=URL)
    app.state.runs.close()
    app.state.experiments.close()


def recipe(**over):
    """A small experiment of mm1: two cases of two replications."""
    r = {"vz_experiment": 1, "model": "mm1.vz.json", "mode": "variation", "until": 200, "seed": 3, "replications": 2,
         "inputs": {"servers": {"kind": "block", "id": "server", "path": ["capacity"]}},
         "metrics": {"done": ["system", "", "destroyed"]}, "grid": {"servers": [1, 2]}}
    r.update(over)
    return r


def put(client, name, r, **more):
    return client.put("/api/experiment", params={"file": "mm1.vz.json", "name": name}, json={"recipe": r, **more})


# --- files --------------------------------------------------------------------------------------

def test_list_shows_only_this_models_experiments(client, folder):
    out = client.get("/api/experiments", params={"file": H}).json()["experiments"]
    assert [e["name"] for e in out] == SHIPPED
    assert {e["mode"] for e in out} == {"variation", "monte_carlo", "sensitivity"}
    assert not any(e["result"] for e in out)
    k = client.get("/api/experiments", params={"file": "kanjurmarg.vz.json"}).json()["experiments"]
    assert k == [{"name": "kanjurmarg_scenarios", "mode": "variation", "result": False}]
    (folder / "broken.vzexp.json").write_text("{not json")
    names = [e["name"] for e in client.get("/api/experiments", params={"file": "mm1.vz.json"}).json()["experiments"]]
    assert names == ["broken"]  # a file that does not read is listed (it may be this model's), to be fixed or deleted


@pytest.mark.parametrize("name", SHIPPED + ["kanjurmarg_scenarios"])
def test_open_a_shipped_recipe(client, name):
    model = "kanjurmarg.vz.json" if name.startswith("kanjurmarg") else H
    got = client.get("/api/experiment", params={"file": model, "name": name}).json()
    assert got["recipe"] == json.loads((DOG / f"{name}.vzexp.json").read_text())
    assert got["problems"] == [] and got["cases"] >= 1 and got["result"] is False


@pytest.mark.parametrize("name", SHIPPED + ["kanjurmarg_scenarios"])
def test_save_unchanged_writes_nothing(client, folder, name):
    model = "kanjurmarg.vz.json" if name.startswith("kanjurmarg") else H
    path = folder / f"{name}.vzexp.json"
    before = path.read_bytes(), path.stat().st_mtime_ns
    got = client.get("/api/experiment", params={"file": model, "name": name}).json()["recipe"]
    # what a page sends back: JSON.stringify writes 1.0 as 1
    sent = json.loads(json.dumps(got).replace("1.0,", "1,"))
    r = client.put("/api/experiment", params={"file": model, "name": name}, json={"recipe": sent})
    assert r.status_code == 200 and r.json()["written"] is False and r.json()["problems"] == []
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_save_new_edited_and_refused(client, folder):
    r = put(client, "two servers", recipe(), create=True)
    assert r.status_code == 200 and r.json() == {"written": True, "problems": [], "cases": 2}
    path = folder / "two servers.vzexp.json"
    assert path.read_text() == experiments.dumps_recipe(recipe())
    assert put(client, "two servers", recipe(), create=True).status_code == 409
    r = put(client, "two servers", recipe(grid={"servers": []}))  # saved with its problem, as a model is
    assert r.json()["written"] is True and r.json()["problems"][0]["where"] == "grid.servers"
    assert json.loads(path.read_text())["grid"] == {"servers": []}
    assert put(client, "x", recipe(model=H)).status_code == 422  # it would not be this model's experiment
    assert put(client, "x", ["not", "an", "object"]).status_code == 422
    for bad in ("", ".hidden", "a/b", "..", "a\\b", "x\x00y"):
        assert put(client, bad, recipe()).status_code == 400
    assert client.put("/api/experiment", params={"file": "../mm1.vz.json", "name": "x"},
                      json={"recipe": recipe()}).status_code == 400


def test_a_wrong_recipe_shows_its_problem(client, folder):
    (folder / "bad.vzexp.json").write_text(json.dumps(recipe(metrics={"w": ["block", "done", "mean_wait"]})))
    got = client.get("/api/experiment", params={"file": "mm1.vz.json", "name": "bad"}).json()
    assert got["problems"] == [{"where": "metrics.w", "message": "block 'done' is a Sink; mean_wait is only measured "
                                "at Service and Seize"}] and got["cases"] is None
    (folder / "broken.vzexp.json").write_text("{not json")
    got = client.get("/api/experiment", params={"file": "mm1.vz.json", "name": "broken"}).json()
    assert got["recipe"] is None and got["problems"][0]["message"]
    (folder / "other.vzexp.json").write_text(json.dumps(recipe(model="../elsewhere.vz.json")))
    got = client.get("/api/experiment", params={"file": "mm1.vz.json", "name": "other"}).json()
    assert got["problems"] == [{"where": "model", "message": "this is an experiment of ../elsewhere.vz.json, not of mm1.vz.json"}]
    assert client.get("/api/experiment", params={"file": "mm1.vz.json", "name": "gone"}).status_code == 404


def test_rename_and_delete(client, folder):
    put(client, "a", recipe(), create=True)
    (folder / "a.vzexp").mkdir()
    (folder / "a.vzexp/results.json").write_text("{}")
    put(client, "b", recipe(), create=True)
    move = {"file": "mm1.vz.json", "from": "a", "to": "b"}
    assert client.post("/api/experiment/rename", json=move).status_code == 409
    r = client.post("/api/experiment/rename", json={**move, "to": "c"})
    assert r.status_code == 200 and r.json() == {"name": "c"}
    assert not (folder / "a.vzexp.json").exists() and (folder / "c.vzexp.json").exists()
    assert (folder / "c.vzexp/results.json").exists()  # its kept result goes with it
    assert client.post("/api/experiment/rename", json={**move, "from": "gone", "to": "d"}).status_code == 404
    assert client.post("/api/experiment/rename", json={**move, "to": "../d"}).status_code == 400
    assert client.delete("/api/experiment", params={"file": "mm1.vz.json", "name": "c"}).status_code == 200
    assert not (folder / "c.vzexp.json").exists() and not (folder / "c.vzexp").exists()
    assert (folder / "mm1.vz.json").exists() and (folder / "b.vzexp.json").exists()
    assert client.delete("/api/experiment", params={"file": "mm1.vz.json", "name": "c"}).status_code == 404


def test_choices(client, folder):
    got = client.get("/api/experiment/choices", params={"file": H}).json()
    assert got == json.loads(json.dumps(experiments.choices(json.loads((folder / H).read_text()))))
    assert {"kind": "pool", "id": "doctors", "path": ["schedule", 0, 1]} in [c["binding"] for c in got["inputs"]]
    (folder / "bad.vz.json").write_text("{")
    assert client.get("/api/experiment/choices", params={"file": "bad.vz.json"}).status_code == 422
