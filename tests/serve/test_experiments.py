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


# --- the run ------------------------------------------------------------------------------------

def finish(client, timeout=120):
    """Ask until the run has ended (a test may wait; the page asks the same way)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        status = client.get("/api/experiment/run").json()
        if status["state"] != "running":
            return status
        time.sleep(0.05)
    raise AssertionError("the experiment did not end")


def start(client, name, file="mm1.vz.json"):
    return client.post("/api/experiment/run", params={"file": file, "name": name})


def test_runner_reports_progress_and_writes_the_files(folder, capsys):
    from vz.serve import runner
    (folder / "e.vzexp.json").write_text(json.dumps(recipe()))
    out = folder / "out"
    assert runner.main(["--experiment", str(folder / "e.vzexp.json"), str(out)]) == 0
    said = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert said == [{"cases": 2, "reps": 2}, {"case": 0, "rep": 0}, {"case": 0, "rep": 1}, {"finished": 0},
                    {"case": 1, "rep": 0}, {"case": 1, "rep": 1}, {"finished": 1}, {"done": True}]
    assert sorted(p.name for p in out.iterdir()) == ["replications.csv", "results.json", "summary.csv"]
    (folder / "bad.vzexp.json").write_text(json.dumps(recipe(grid={"servers": [0.5]})))  # only the constructor refuses it
    assert runner.main(["--experiment", str(folder / "bad.vzexp.json"), str(folder / "out2")]) == 1
    said = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert said[-1]["error"].startswith("case 0 (inputs {\"servers\":0.5}): ")
    assert not (folder / "out2").exists()


def test_run_keeps_a_result_equal_to_the_command_line(client, folder):
    put(client, "e", recipe(), create=True)
    r = start(client, "e")
    assert r.status_code == 200 and r.json()["state"] == "running" and r.json()["name"] == "e"
    status = finish(client)
    assert status["state"] == "done" and status["cases"] == 2 and status["done"] == 2 and status["reps"] == 2
    assert [p.name for p in folder.iterdir() if p.name.startswith(".")] == []  # no working folder left behind
    model, spec = experiments.load_recipe(folder / "e.vzexp.json")
    want = experiments.run_experiment(model, spec, out=folder / "cli")
    for table in ("replications", "summary"):
        r = client.get("/api/experiment/result.csv", params={"file": "mm1.vz.json", "name": "e", "table": table})
        assert r.status_code == 200 and r.content == (folder / "cli" / f"{table}.csv").read_bytes()
    assert json.loads((folder / "e.vzexp/results.json").read_text()) == json.loads((folder / "cli/results.json").read_text())
    got = client.get("/api/experiment/result", params={"file": "mm1.vz.json", "name": "e"}).json()
    assert got["summary"] == want.summary and got["settings"] == want.settings
    assert [c["case"] for c in got["cases"]] == [0, 1] and "replications" not in got["cases"][0]
    assert got["cases"][1]["summary"] == want.cases[1]["summary"]
    assert got["swings"] is None and got["distributions"] is None
    assert got["recipe_changed"] is False and got["model_changed"] is False
    assert client.get("/api/experiments", params={"file": "mm1.vz.json"}).json()["experiments"] == [
        {"name": "e", "mode": "variation", "result": True}]
    put(client, "e", recipe(seed=4))
    assert client.get("/api/experiment/result", params={"file": "mm1.vz.json", "name": "e"}).json()["recipe_changed"] is True
    (folder / "mm1.vz.json").write_text((folder / "mm1.vz.json").read_text() + " ")
    assert client.get("/api/experiment/result", params={"file": "mm1.vz.json", "name": "e"}).json()["model_changed"] is True
    assert client.get("/api/experiment/result.csv", params={"file": "mm1.vz.json", "name": "e",
                                                            "table": "results"}).status_code == 400
    assert client.get("/api/experiment/result", params={"file": "mm1.vz.json", "name": "nope"}).status_code == 404


def test_sensitivity_and_monte_carlo_results_carry_their_views(client):
    s = recipe(mode="sensitivity", axes={"servers": [1, 2, 3]})
    del s["grid"]
    put(client, "s", s, create=True)
    start(client, "s")
    assert finish(client)["state"] == "done"
    got = client.get("/api/experiment/result", params={"file": "mm1.vz.json", "name": "s"}).json()
    assert [a["axis"] for a in got["swings"]["done"]["axes"]] == ["servers"]
    put(client, "m", {k: v for k, v in recipe(mode="monte_carlo", replications=3).items() if k not in ("grid", "inputs")},
        create=True)
    start(client, "m")
    assert finish(client)["state"] == "done"
    got = client.get("/api/experiment/result", params={"file": "mm1.vz.json", "name": "m"}).json()
    assert got["distributions"]["done"]["n"] == 3 and got["swings"] is None


def test_a_wrong_recipe_is_refused_with_its_message(client):
    put(client, "bad", recipe(grid={"servers": []}), create=True)
    r = start(client, "bad")
    assert r.status_code == 422 and r.json()["detail"] == "grid.servers: must be a non-empty list of values"
    assert client.get("/api/experiment/run").json()["state"] == "idle"
    assert start(client, "gone").status_code == 404


def test_a_failed_case_is_reported(client, folder):
    put(client, "f", recipe(grid={"servers": [1, 0.5]}), create=True)
    start(client, "f")
    status = finish(client)
    assert status["state"] == "failed" and status["error"].startswith("case 1 (inputs {\"servers\":0.5}): ")
    assert not (folder / "f.vzexp").exists() and [p for p in folder.iterdir() if p.name.startswith(".")] == []


def slow(**over):
    """Long enough to cancel: many replications of a long run."""
    return recipe(until=200000, replications=50, grid={"servers": [1, 2, 3]}, **over)


def test_cancel_stops_the_run_and_keeps_the_last_result(client, folder):
    put(client, "e", recipe(), create=True)
    start(client, "e")
    assert finish(client)["state"] == "done"
    before = (folder / "e.vzexp/results.json").read_bytes()
    put(client, "e", slow())
    start(client, "e")
    end = time.monotonic() + 60
    while client.get("/api/experiment/run").json().get("rep") is None:  # wait until it is running cases
        assert time.monotonic() < end
        time.sleep(0.05)
    running = client.get("/api/experiment/run").json()
    assert running["state"] == "running" and running["cases"] == 3 and running["reps"] == 50
    t = time.monotonic()
    assert client.delete("/api/experiment/run").json()["state"] == "cancelled"
    assert finish(client, timeout=5)["state"] == "cancelled"
    end = time.monotonic() + 10
    while [p for p in folder.iterdir() if p.name.startswith(".")]:  # its working folder is cleared
        assert time.monotonic() < end
        time.sleep(0.05)
    assert time.monotonic() - t < 10
    assert (folder / "e.vzexp/results.json").read_bytes() == before


def test_one_run_at_a_time_and_not_beside_a_model_run(client, folder):
    put(client, "e", slow(), create=True)
    put(client, "other", recipe(), create=True)
    assert start(client, "e").status_code == 200
    assert start(client, "other").status_code == 409
    mm1 = json.loads((folder / "mm1.vz.json").read_text())
    assert client.post("/api/run", json={"doc": mm1}).status_code == 409
    assert client.delete("/api/experiment", params={"file": "mm1.vz.json", "name": "e"}).status_code == 409
    assert client.post("/api/experiment/rename", json={"file": "mm1.vz.json", "from": "e", "to": "x"}).status_code == 409
    assert put(client, "e", recipe()).status_code == 409
    client.delete("/api/experiment/run")
    finish(client)
    assert client.post("/api/run", json={"doc": {**mm1, "run": {"until": 100000, "replications": 20}}}).status_code == 200
    assert start(client, "other").status_code == 409
    client.delete("/api/run")


@pytest.mark.parametrize("name, over", [
    ("hospital_floor_variation", {"grid": {"night_doctors": [3, 4]}}),
    ("hospital_floor_monte_carlo", {}),
    ("hospital_floor_monte_carlo_sampled", {"sampling": {"draws": 2, "inputs": {"arrival_interval": {"dist": "tri", "args": [8, 10, 12]}}}}),
    ("hospital_floor_sensitivity", {"axes": {"night_doctors": [3, 4], "beds": [6]}}),
])
def test_a_reduced_hospital_recipe_runs_as_the_command_line(client, folder, name, over):
    path = folder / f"{name}.vzexp.json"
    spec = {**json.loads(path.read_text()), "until": 4320, "warmup": 1440, "replications": 2, **over}
    path.write_text(experiments.dumps_recipe(spec))
    assert start(client, name, H).status_code == 200
    assert finish(client, timeout=300)["state"] == "done"
    model, s = experiments.load_recipe(path)
    want = experiments.run_experiment(model, s)
    kept = json.loads((folder / f"{name}.vzexp/results.json").read_text())
    assert kept == want.data
    got = client.get("/api/experiment/result", params={"file": H, "name": name}).json()
    assert got["summary"] == want.summary and got["distributions"] == want.distributions
    assert (got["swings"] is None) == (want.data["mode"] != "sensitivity")


def test_close_kills_the_run_and_clears_its_work_folder(folder):
    app = create_app(folder, None)
    client = TestClient(app, base_url=URL)
    put(client, "e", slow(), create=True)
    start(client, "e")
    proc = app.state.experiments._proc
    assert [p for p in folder.iterdir() if p.name.startswith(".vz-experiment-")]
    app.state.experiments.close()
    assert proc.poll() is not None  # dead when close returns, not at its next line of output
    assert [p.name for p in folder.iterdir() if p.name.startswith(".")] == []
    assert not (folder / "e.vzexp").exists()


def test_vz_edit_stops_an_experiment_on_exit(folder, monkeypatch):
    from vz import cli
    from vz.serve import edit
    closed = []
    made = edit.create_app

    def create_app(*a, **k):
        app = made(*a, **k)
        monkeypatch.setattr(app.state.experiments, "close", lambda: closed.append("experiments"))
        monkeypatch.setattr(app.state.runs, "close", lambda: closed.append("runs"))
        return app

    def interrupted(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(edit, "create_app", create_app)
    monkeypatch.setattr("uvicorn.run", interrupted)
    (folder / "static").mkdir()
    (folder / "static/index.html").write_text("")
    monkeypatch.setattr(edit, "STATIC", folder / "static")
    with pytest.raises(KeyboardInterrupt):
        cli.main(["edit", str(folder)])
    assert sorted(closed) == ["experiments", "runs"]


def test_a_child_that_cannot_start_leaves_no_work_folder(client, folder, monkeypatch):
    import subprocess
    put(client, "e", recipe(), create=True)

    def no(*a, **k):
        raise OSError(24, "Too many open files")

    monkeypatch.setattr(subprocess, "Popen", no)
    with pytest.raises(OSError):
        client.app.state.experiments.start(folder / "e.vzexp.json", folder / "e.vzexp", "e", "mm1.vz.json")
    assert [p.name for p in folder.iterdir() if p.name.startswith(".")] == []
    assert client.get("/api/experiment/run").json()["state"] == "idle"
    r = start(client, "e")  # through the route: a clear refusal, not a crash
    assert r.status_code == 400 and "Too many open files" in r.json()["detail"]
    assert [p.name for p in folder.iterdir() if p.name.startswith(".")] == []


@pytest.mark.parametrize("text", ['{"vz_experiment_result": 1, "mode": "varia', "[]", '{"mode": "variation"}'])
def test_a_kept_result_that_does_not_read_is_a_clear_error(client, folder, text):
    put(client, "e", recipe(), create=True)
    (folder / "e.vzexp").mkdir()
    (folder / "e.vzexp/results.json").write_text(text)
    r = client.get("/api/experiment/result", params={"file": "mm1.vz.json", "name": "e"})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("the kept result of e cannot be read") and "run it again" in r.json()["detail"]
