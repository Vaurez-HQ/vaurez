"""`vz experiment`: recipes from files, the output files, and what a failure leaves."""
import csv
import json

import pytest
from exp import ROOT, clinic, clinic_spec, line, spec

from vz import stats
from vz.cli import main
from vz.core import trace
from vz.experiments import ExperimentError, load_recipe, run_experiment

DOGFOOD = ROOT / "examples/dogfood"


def recipe(tmp_path, **over):
    """A clinic model and its recipe in `tmp_path/models`; the recipe's path."""
    folder = tmp_path / "models"
    folder.mkdir(exist_ok=True)
    (folder / "clinic.vz.json").write_text(json.dumps(clinic()))
    (folder / "sweep.vzexp.json").write_text(json.dumps({"model": "clinic.vz.json", **clinic_spec(**over)}))
    return folder / "sweep.vzexp.json"


def table(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_the_cli_runs_a_recipe_from_another_folder(tmp_path, monkeypatch, capsys):
    path = recipe(tmp_path)
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    main(["experiment", str(path), "--out", "found"])
    text = capsys.readouterr().out
    assert "variation: 4 cases x 2 replications = 8 runs" in text
    # the count so far, then the case by the id the tables and any error use
    assert [line.split("  ")[0] for line in text.splitlines() if line.startswith("[")] == [
        f"[{i + 1}/4] case {i}" for i in range(4)]
    assert "results written to found" in text
    assert sorted(p.name for p in (tmp_path / "elsewhere/found").iterdir()) == ["replications.csv", "results.json", "summary.csv"]
    # the same records as the direct call on the same recipe
    model, s = load_recipe(path)
    assert json.loads((tmp_path / "elsewhere/found/results.json").read_text()) == run_experiment(model, s).data
    assert json.loads((tmp_path / "models/clinic.vz.json").read_text()) == clinic()  # the model file is as it was


def test_results_json_is_what_the_api_returned(tmp_path):
    result = run_experiment(tmp_path / "models/clinic.vz.json" if recipe(tmp_path) else None, clinic_spec(),
                            out=tmp_path / "out")
    data = json.loads((tmp_path / "out/results.json").read_text())
    assert data == result.data
    assert data["vz_experiment_result"] == 1 and data["seed"] == "9" and data["recipe"] == clinic_spec()
    assert [c["seed"] for c in data["cases"]] == ["9"] * 4


def test_the_csv_files_read_back(tmp_path):
    recipe(tmp_path)
    result = run_experiment(tmp_path / "models/clinic.vz.json", clinic_spec(), out=tmp_path / "out")
    reps = table(tmp_path / "out/replications.csv")
    assert list(reps[0]) == ["case", "rep", "seed", "inputs", "metric.done", "metric.wait", "metric.staff_busy"]
    assert [(int(r["case"]), int(r["rep"])) for r in reps] == [(c, r) for c in range(4) for r in range(2)]
    assert [{"case": int(r["case"]), "rep": int(r["rep"]), "seed": r["seed"], "inputs": json.loads(r["inputs"]),
             "metrics": {k[7:]: json.loads(v) for k, v in r.items() if k.startswith("metric.")}}
            for r in reps] == result.replications  # exact: a float reads back as the same float
    rows = table(tmp_path / "out/summary.csv")
    assert list(rows[0]) == ["case", "seed", "inputs", "axis", "value", "metric", "n", "mean", "half", "lo", "hi", "delta"]
    assert [(int(r["case"]), r["metric"]) for r in rows] == [(c, m) for c in range(4) for m in ("done", "wait", "staff_busy")]
    for r, want in zip(rows, result.summary):
        assert (json.loads(r["inputs"]), int(r["n"]), float(r["mean"]), float(r["half"])) == (
            want["inputs"], want["n"], want["mean"], want["half"])
        assert r["axis"] == r["value"] == r["delta"] == ""


def test_values_keep_their_kind_and_missing_ones_are_blank(tmp_path):
    s = spec(inputs={"gap": {"default": 500.0}, "n": {"default": 3}, "delay": {"default": 2.5}, "on": {"default": True}},
             grid={"delay": [1, 2.0], "on": [True, False]}, replications=1,
             metrics={"done": ["block", "sink", "entries"], "time": ["block", "d", "mean_time"]})
    result = run_experiment(line, s, out=tmp_path / "out")
    reps = table(tmp_path / "out/replications.csv")
    assert [r["inputs"] for r in reps] == [
        '{"delay":1,"gap":500.0,"n":3,"on":true}', '{"delay":1,"gap":500.0,"n":3,"on":false}',
        '{"delay":2.0,"gap":500.0,"n":3,"on":true}', '{"delay":2.0,"gap":500.0,"n":3,"on":false}']
    assert [(r["metric.done"], r["metric.time"]) for r in reps] == [("0", "")] * 4  # a zero count; no mean time
    rows = [r for r in table(tmp_path / "out/summary.csv") if r["metric"] == "time"]
    assert [(r["n"], r["mean"], r["half"], r["lo"], r["hi"]) for r in rows] == [("0", "", "", "", "")] * 4
    text = (tmp_path / "out/results.json").read_text()
    assert "NaN" not in text and json.loads(text) == result.data
    assert result.cases[0]["summary"]["done"] == {"n": 1, "mean": 0.0, "half": None, "lo": None, "hi": None}


def test_a_kept_trace_is_an_ordinary_trace(tmp_path, capsys):
    main(["experiment", str(recipe(tmp_path)), "--out", str(tmp_path / "out"), "--keep-traces"])
    kept = sorted(p.name for p in (tmp_path / "out/traces").iterdir())
    assert kept == [f"case-000{i}.parquet" for i in range(4)]
    per = stats.per_rep(trace.read(tmp_path / "out/traces/case-0003.parquet"))
    data = json.loads((tmp_path / "out/results.json").read_text())
    want = [p[("pool", "staff", "utilization")] for p in per]
    assert [r["metrics"]["staff_busy"] for r in data["cases"][3]["replications"]] == want
    assert [float(r["metric.staff_busy"]) for r in table(tmp_path / "out/replications.csv") if r["case"] == "3"] == want
    main(["trace", str(tmp_path / "out/traces/case-0003.parquet"), "--summary"])  # the ordinary tools read it
    assert "arrivals" in capsys.readouterr().out


def test_an_output_folder_in_use_is_refused_and_left_alone(tmp_path):
    path = recipe(tmp_path)
    (tmp_path / "used").mkdir()
    (tmp_path / "used/notes.txt").write_text("mine")
    (tmp_path / "file").write_text("mine")
    for out in ("used", "file"):
        with pytest.raises(SystemExit, match="out: .* is in use"):
            main(["experiment", str(path), "--out", str(tmp_path / out)])
    assert (tmp_path / "used/notes.txt").read_text() == (tmp_path / "file").read_text() == "mine"
    (tmp_path / "empty").mkdir()
    main(["experiment", str(path), "--out", str(tmp_path / "empty")])  # an empty folder is fresh
    assert (tmp_path / "empty/results.json").exists()


def test_an_output_folder_that_cannot_be_written_is_one_line(tmp_path, monkeypatch):
    path = recipe(tmp_path)
    (tmp_path / "file").write_text("mine")
    with pytest.raises(SystemExit, match="^vz experiment: out: cannot write"):  # a folder under a file
        main(["experiment", str(path), "--out", str(tmp_path / "file/out")])
    from vz import experiments

    def full(out, result):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(experiments, "_write", full)
    with pytest.raises(SystemExit, match="^vz experiment: out: cannot write .*No space left"):
        main(["experiment", str(path), "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists() and (tmp_path / "file").read_text() == "mine"


def test_a_case_that_fails_leaves_no_files(tmp_path, capsys):
    # the third case asks for 2.5 rooms, which only the pool itself refuses
    path = recipe(tmp_path, grid={"rooms": [1, 3, 2.5]})
    (tmp_path / "empty").mkdir()
    for out in ("new", "empty"):
        with pytest.raises(SystemExit) as e:
            main(["experiment", str(path), "--out", str(tmp_path / out), "--keep-traces"])
        assert e.value.code != 0 and "vz experiment: case 2 (inputs {" in str(e.value.code) and '"rooms":2.5' in str(e.value.code)
    assert not (tmp_path / "new").exists()  # made by this run, so removed
    assert (tmp_path / "empty").is_dir() and not list((tmp_path / "empty").iterdir())  # there before: emptied, kept
    assert capsys.readouterr().out.count("[2/3] case 1") == 2  # two cases finished before the failure, each time


def test_a_model_error_is_shown_with_its_place(tmp_path):
    doc = clinic(code="def slow(e, t):\n    return 1 / (t - t)")
    doc["blocks"][1]["delay"] = {"code": "slow"}
    inputs = {"rooms": {"kind": "pool", "id": "rooms", "path": ["capacity"]}}
    folder = tmp_path / "models"
    folder.mkdir()
    (folder / "clinic.vz.json").write_text(json.dumps(doc))
    (folder / "r.vzexp.json").write_text(json.dumps({"model": "clinic.vz.json", **clinic_spec(
        inputs=inputs, grid={"rooms": [1]}, metrics={"done": ["block", "done", "entries"]})}))
    with pytest.raises(SystemExit) as e:
        main(["experiment", str(folder / "r.vzexp.json"), "--out", str(tmp_path / "out")])
    assert 'case 0 (inputs {"rooms":1}): ZeroDivisionError' in str(e.value.code)
    assert "raised in block 'visit'" in str(e.value.code)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("text,message", [
    ("{", "cannot read a recipe"),
    ("[]", "must hold a JSON object"),
    ('{"vz_experiment": 1, "vz_experiment": 1}', "cannot read a recipe"),
    ('{"vz_experiment": 1, "until": NaN}', "cannot read a recipe"),
    ('{"vz_experiment": 1}', "model: a recipe names its model file"),
    ('{"vz_experiment": 1, "model": "model.py"}', "model: a recipe names its model file"),
    ('{"vz_experiment": 1, "model": "gone.vz.json", "mode": "variation", "seed": 1, "until": 10, "replications": 1, '
     '"metrics": {"x": ["system", "", "created"]}, "grid": {"a": [1]}}', "model: cannot read"),
])
def test_a_recipe_that_cannot_be_read(tmp_path, text, message):
    (tmp_path / "r.vzexp.json").write_text(text)
    with pytest.raises(SystemExit, match=message):
        main(["experiment", str(tmp_path / "r.vzexp.json"), "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()


def test_a_bad_recipe_stops_before_the_model_runs(tmp_path, monkeypatch):
    from vz import modelfile
    monkeypatch.setattr(modelfile, "build", lambda doc: pytest.fail("built a model"))
    for change in ({"grid": {"rooms": [1, "two"]}}, {"inputs": {"rooms": {"kind": "pool", "id": "rooms", "path": ["size"]}}},
                   {"until": -1}, {"mode": "sensitivity"}):
        with pytest.raises(SystemExit, match="vz experiment: (grid|inputs|until|axes)"):
            main(["experiment", str(recipe(tmp_path, **change)), "--out", str(tmp_path / "out")])
        assert not (tmp_path / "out").exists()


def test_keep_traces_needs_somewhere_to_keep_them():
    with pytest.raises(ExperimentError, match="^keep_traces: needs out"):
        run_experiment(line, spec(), keep_traces=True)


def normal(data):
    """Result records without where the model file was: the API and the CLI name it differently."""
    return {**data, "model": {**data["model"], "path": None}}


@pytest.mark.parametrize("name", ["variation", "monte_carlo", "monte_carlo_sampled", "sensitivity"])
def test_the_hospital_recipes_agree_through_the_api_and_the_cli(name, tmp_path, capsys):
    """Each hospital recipe, cut short for the suite, through both ways in."""
    full = json.loads((DOGFOOD / f"hospital_floor_{name}.vzexp.json").read_text())
    assert (full["until"], full["warmup"], full["seed"]) == (43200, 2880, 202)
    short = {**full, "model": str(DOGFOOD / full["model"]), "until": 1500, "warmup": 200, "replications": 2}
    (tmp_path / "short.vzexp.json").write_text(json.dumps(short))
    main(["experiment", str(tmp_path / "short.vzexp.json"), "--out", str(tmp_path / "cli"), "--keep-traces"])
    capsys.readouterr()
    model, s = load_recipe(tmp_path / "short.vzexp.json")
    result = run_experiment(model, s, out=tmp_path / "api", keep_traces=True)
    assert normal(json.loads((tmp_path / "cli/results.json").read_text())) == normal(result.data)
    for file in ("replications.csv", "summary.csv"):
        assert (tmp_path / "cli" / file).read_bytes() == (tmp_path / "api" / file).read_bytes()
    for kept in (tmp_path / "api/traces").iterdir():
        assert trace.read(kept).equals(trace.read(tmp_path / "cli/traces" / kept.name))
