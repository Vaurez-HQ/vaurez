"""Inputs bound to the settings of a model file."""
import copy
import json

import pytest
from exp import CLINIC_INPUTS, ROOT, clinic, clinic_spec

from vz import modelfile, stats
from vz.core import trace
from vz.experiments import ExperimentError, run_experiment

HOSPITAL = ROOT / "examples/dogfood/hospital_floor.vz.json"


@pytest.fixture
def path(tmp_path):
    p = tmp_path / "clinic.vz.json"
    p.write_text(json.dumps(clinic(), indent=1))
    return p


def test_the_settings_in_the_file_are_the_defaults(path):
    result = run_experiment(path, clinic_spec())
    assert result.settings["baseline"] == {"early_staff": 1, "gap": 2.0, "preempt": False, "rooms": 3, "visit_mode": 1.0}
    assert [(c["inputs"]["early_staff"], c["inputs"]["rooms"]) for c in result.cases] == [(1, 1), (1, 3), (2, 1), (2, 3)]
    assert result.settings["model"]["path"] == str(path) and len(result.settings["model"]["sha256"]) == 64


def test_a_space_setting_is_an_input(tmp_path):
    s = clinic_spec(inputs={"walk": {"kind": "space", "path": ["speed"]}}, grid={"walk": [60, 78]}, until=300, warmup=0,
                    metrics={"walk_time": ["block", "to_waiting", "mean_time"]})
    result = run_experiment(HOSPITAL, s, out=tmp_path / "out", keep_traces=True)
    assert result.settings["baseline"] == {"walk": 78}
    # every Move of this model has its own speed, so the numbers do not move; the built space does
    assert [trace.meta(trace.read(tmp_path / f"out/traces/case-000{i}.parquet"))["graph"]["space"]["speed"]
            for i in (0, 1)] == [60, 78]


def test_a_case_is_the_file_with_its_inputs_set(path, tmp_path):
    """The kept trace of a case equals a direct run of the document changed by hand."""
    run_experiment(path, clinic_spec(), out=tmp_path / "out", keep_traces=True)
    doc = clinic(seed=9)
    doc["pools"][0]["schedule"][0][1] = 2
    doc["pools"][1]["capacity"] = 1
    direct = modelfile.build(doc).run(until=400.0, replications=2, warmup=50.0)
    kept = trace.read(tmp_path / "out/traces/case-0002.parquet")
    assert kept.equals(direct.trace) and trace.meta(kept) == direct.meta


def test_the_file_and_the_document_are_not_changed(path, monkeypatch):
    before = path.read_bytes()
    docs = []
    read = modelfile.read
    monkeypatch.setattr(modelfile, "read", lambda p: docs.append(read(p)) or docs[-1])
    first = run_experiment(path, clinic_spec())
    assert len(docs) == 1 and docs[0] == clinic()  # read once, and still what the file holds after four builds
    assert path.read_bytes() == before
    assert run_experiment(path, clinic_spec()).data == first.data


@pytest.mark.parametrize("decl,message", [
    ({"kind": "pool", "id": "nurses", "path": ["capacity"]}, "no pool 'nurses'"),
    ({"kind": "block", "id": "staff", "path": ["capacity"]}, "no block 'staff'"),
    ({"kind": "queue", "id": "staff", "path": ["capacity"]}, "kind must be"),
    ({"kind": "pool", "id": "staff", "path": ["schedule", 2, 1]}, "nothing at schedule[2]"),
    ({"kind": "pool", "id": "staff", "path": ["schedule", -1, 1]}, "nothing at schedule[-1]"),
    ({"kind": "pool", "id": "staff", "path": ["schedule", "0", 1]}, "nothing at schedule.0"),
    ({"kind": "pool", "id": "staff", "path": ["schedule", True, 1]}, "path must be"),
    ({"kind": "pool", "id": "staff", "path": []}, "path must be"),
    ({"kind": "pool", "id": "staff", "path": ["schedule"]}, "one number or flag"),
    ({"kind": "pool", "id": "staff", "path": ["failures"]}, "nothing at failures"),  # a setting the file does not have
    ({"kind": "pool", "id": "staff", "path": ["id"]}, "'id' is not a setting"),
    ({"kind": "block", "id": "visit", "path": ["type"]}, "'type' is not a setting"),
    ({"kind": "block", "id": "visit", "path": ["speed"]}, "'speed' is not a setting"),
    ({"kind": "block", "id": "arrivals", "path": ["entity", "code"]}, "code is not an input"),
    ({"kind": "block", "id": "visit", "path": ["delay", "dist"]}, "one number or flag"),
    ({"kind": "block", "id": "visit", "path": ["resources"]}, "one number or flag"),
    ({"kind": "space", "path": ["speed"]}, "the model has no space"),
    ({"kind": "space", "id": "x", "path": ["speed"]}, "a space input"),
    ({"kind": "space", "path": ["unit"]}, "a space input"),
    ({"kind": "pool", "id": "staff"}, "a model file input is"),
    ({"default": 3}, "a model file input is"),
    ({"kind": "pool", "id": "staff", "path": ["capacity"], "default": 3}, "a model file input is"),
])
def test_a_bad_binding_is_refused(path, decl, message):
    with pytest.raises(ExperimentError) as e:
        run_experiment(path, clinic_spec(inputs={**CLINIC_INPUTS, "x": decl}))
    assert str(e.value).startswith("inputs.x: ") and message in str(e.value), str(e.value)


def test_two_inputs_cannot_bind_one_setting(path):
    twice = {**CLINIC_INPUTS, "also_rooms": {"kind": "pool", "id": "rooms", "path": ["capacity"]}}
    with pytest.raises(ExperimentError, match=r"^inputs\.rooms: is the same setting as input 'also_rooms'"):
        run_experiment(path, clinic_spec(inputs=twice))


@pytest.mark.parametrize("change,where", [
    ({"grid": {"early_staff": [1, 1.5]}}, "grid.early_staff"),  # the model's own check: a schedule holds whole units
    ({"grid": {"preempt": [0, 1]}}, "grid.preempt"),
    ({"grid": {"rooms": [True]}}, "grid.rooms"),
    ({"baseline": {"early_staff": 0.5}}, "baseline.early_staff"),
    ({"metrics": {"x": ["pool", "nurses", "utilization"]}}, "metrics.x"),
    ({"metrics": {"x": ["block", "staff", "entries"]}}, "metrics.x"),
    ({"metrics": {"x": ["block", "arrivals", "mean_wait"]}}, "metrics.x"),  # a Source measures no wait
    ({"metrics": {"x": ["block", "visit", "fraction_open"]}}, "metrics.x"),
])
def test_the_model_checks_every_value_before_anything_runs(path, change, where, monkeypatch):
    monkeypatch.setattr(modelfile, "build", lambda doc: pytest.fail("built a model"))
    with pytest.raises(ExperimentError) as e:
        run_experiment(path, clinic_spec(**change))
    assert str(e.value).startswith(f"{where}: "), str(e.value)


def test_a_missing_or_broken_model_file(tmp_path):
    with pytest.raises(ExperimentError, match=r"^model: cannot read"):
        run_experiment(tmp_path / "none.vz.json", clinic_spec())
    (tmp_path / "bad.vz.json").write_text(json.dumps(clinic(blocks=[])))
    with pytest.raises(ExperimentError, match=r"^model: connections"):
        run_experiment(tmp_path / "bad.vz.json", clinic_spec())
    doc = clinic()
    doc["connections"].pop()
    (tmp_path / "open.vz.json").write_text(json.dumps(doc))
    with pytest.raises(ExperimentError, match=r"^case 0 .*visit.out is not connected"):  # only a run finds this
        run_experiment(tmp_path / "open.vz.json", clinic_spec())
    (tmp_path / "worse.vz.json").write_text(json.dumps(clinic(nonsense=1)))
    with pytest.raises(ExperimentError, match=r"^model: nonsense"):
        run_experiment(tmp_path / "worse.vz.json", clinic_spec())


def test_what_only_a_build_can_refuse_names_the_case(path):
    # 2.5 rooms passes the catalog (a capacity is a number); the pool itself refuses it
    with pytest.raises(ExperimentError) as e:
        run_experiment(path, clinic_spec(grid={"rooms": [3, 2.5]}))
    assert str(e.value).startswith('case 1 (inputs {"early_staff":1,"gap":2.0,"preempt":false,"rooms":2.5,"visit_mode":1.0})')


def test_metrics_come_from_the_trace(path, tmp_path):
    result = run_experiment(path, clinic_spec(), out=tmp_path / "out", keep_traces=True)
    for case in result.cases:
        per = stats.per_rep(trace.read(tmp_path / f"out/traces/case-{case['case']:04d}.parquet"))
        assert [r["metrics"]["done"] for r in case["replications"]] == [p[("block", "done", "entries")] for p in per]
        assert [r["metrics"]["staff_busy"] for r in case["replications"]] == [p[("pool", "staff", "utilization")] for p in per]


def test_a_pool_may_be_named_code(tmp_path):
    """A resources map keyed by a pool called `code` is a quantity, not code."""
    doc = json.loads(json.dumps(clinic()).replace('"rooms"', '"code"'))
    (tmp_path / "m.vz.json").write_text(json.dumps(doc))
    inputs = {"per_visit": {"kind": "block", "id": "visit", "path": ["resources", "code"]}}
    result = run_experiment(tmp_path / "m.vz.json", clinic_spec(inputs=inputs, grid={"per_visit": [1, 2]},
                                                              metrics={"done": ["block", "done", "entries"]}))
    assert result.settings["baseline"] == {"per_visit": 1} and len(result.cases) == 2


def quiet_clinic(seed=5):
    """The clinic with an arrival every 5000: nobody comes before a run of 400 ends."""
    doc = clinic(seed=seed)
    doc["blocks"][0]["interarrival"] = 5000.0
    return doc


WAITS = {"wait": ["block", "visit", "mean_wait"], "busy": ["block", "visit", "share_busy"],
         "bumped": ["block", "visit", "preemptions"], "done": ["block", "done", "entries"]}


def test_a_metric_its_block_measures_may_still_have_no_data_from_a_file(tmp_path):
    """Refusing a metric a type never has must not refuse one that only had nothing to measure."""
    (tmp_path / "m.vz.json").write_text(json.dumps(quiet_clinic()))
    result = run_experiment(tmp_path / "m.vz.json", clinic_spec(
        inputs={"rooms": CLINIC_INPUTS["rooms"]}, metrics=WAITS, grid={"rooms": [3]}))
    case = result.cases[0]
    assert [r["metrics"] for r in case["replications"]] == [{"wait": None, "busy": 0.0, "bumped": 0, "done": 0}] * 2
    assert case["summary"]["wait"] == {"n": 0, "mean": None, "half": None, "lo": None, "hi": None}
    assert case["summary"]["bumped"]["n"] == 2


def test_a_metric_its_block_measures_may_still_have_no_data_from_a_factory():
    s = clinic_spec(inputs={"rooms": {"default": 3}}, metrics=WAITS, grid={"rooms": [3]})
    result = run_experiment(lambda inputs, seed: modelfile.build(quiet_clinic(seed)), s)
    assert [r["metrics"] for r in result.cases[0]["replications"]] == [{"wait": None, "busy": 0.0, "bumped": 0, "done": 0}] * 2
    assert result.cases[0]["summary"]["wait"]["n"] == 0


def test_a_factory_metric_of_the_wrong_block_type_is_refused_before_the_run():
    started = []

    def factory(inputs, seed):
        doc = clinic(seed=seed, code="def began(e):\n    started.append(1)")
        doc["blocks"][0]["on_exit"] = {"code": "began"}
        return modelfile.build({**doc, "code": doc["code"]})

    s = clinic_spec(inputs={"rooms": {"default": 3}}, grid={"rooms": [3]}, metrics={"x": ["block", "done", "mean_wait"]})
    with pytest.raises(ExperimentError) as e:
        run_experiment(factory, s)
    assert str(e.value) == "metrics.x: block 'done' is a Sink; mean_wait is only measured at Service and Seize"
    s["metrics"] = {"x": ["block", "visit", "mean_distance"]}
    with pytest.raises(ExperimentError, match="block 'visit' is a Service; mean_distance is only measured at Move"):
        run_experiment(factory, s)


def test_a_file_metric_of_the_wrong_block_type_names_the_block(path):
    with pytest.raises(ExperimentError) as e:
        run_experiment(path, clinic_spec(metrics={"x": ["block", "arrivals", "share_busy"]}))
    assert str(e.value) == "metrics.x: block 'arrivals' is a Source; share_busy is only measured at Service"
    run_experiment(HOSPITAL, clinic_spec(inputs={}, grid=None, mode="monte_carlo", until=300, warmup=0, metrics={
        "a": ["block", "get_bed", "mean_wait"], "b": ["block", "courier", "mean_distance"], "c": ["block", "treat", "share_busy"]}))
