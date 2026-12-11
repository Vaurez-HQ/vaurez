"""Sensitivity Analysis: one input at a time against a baseline."""
import csv

import pytest
from exp import CALLS, line, spec

from vz.cli import main
from vz.experiments import ExperimentError, run_experiment

# the line's time in system is `delay` and its count is `n`: each input moves one metric and not the other


def sens(**over):
    return spec(**{"mode": "sensitivity", "grid": None, "axes": {"n": [3, 5], "delay": [1.0, 2.5, 4.0]}, **over})


def test_one_input_changes_at_a_time_and_the_baseline_runs_once():
    CALLS.clear()
    result = run_experiment(line, sens())
    base = {"delay": 2.5, "gap": 1.0, "n": 3}
    # the baseline first, then the axes in sorted name order; a value equal to the baseline is not run again
    assert [c["inputs"] for c in result.cases] == [base, {**base, "delay": 1.0}, {**base, "delay": 4.0}, {**base, "n": 5}]
    assert CALLS == [(c["inputs"], 7) for c in result.cases] and len(CALLS) == 4
    assert {c["seed"] for c in result.cases} == {"7"}
    assert len(result.replications) == 8  # four distinct cases, two replications each


def test_every_point_has_its_mean_and_its_difference_from_the_baseline():
    result = run_experiment(line, sens())
    rows = [(r["axis"], r["value"], r["case"], r["metric"], r["mean"], r["delta"]) for r in result.summary]
    assert rows == [
        ("delay", 1.0, 1, "done", 3.0, 0.0), ("delay", 1.0, 1, "time", 1.0, -1.5),
        ("delay", 2.5, 0, "done", 3.0, 0.0), ("delay", 2.5, 0, "time", 2.5, 0.0),
        ("delay", 4.0, 2, "done", 3.0, 0.0), ("delay", 4.0, 2, "time", 4.0, 1.5),
        ("n", 3, 0, "done", 3.0, 0.0), ("n", 3, 0, "time", 2.5, 0.0),
        ("n", 5, 3, "done", 5.0, 2.0), ("n", 5, 3, "time", 2.5, 0.0)]
    # the baseline shows once per axis that holds it, as the same case with its own interval
    shown = [r for r in result.summary if r["case"] == 0 and r["metric"] == "time"]
    assert [r["axis"] for r in shown] == ["delay", "n"]
    assert all({k: r[k] for k in ("n", "mean", "half", "lo", "hi")} == result.cases[0]["summary"]["time"] for r in shown)
    assert all(r["inputs"] == result.cases[r["case"]]["inputs"] for r in result.summary)


def test_an_axis_without_the_baseline_value_still_compares_with_it():
    CALLS.clear()
    result = run_experiment(line, sens(axes={"n": [5, 7]}, baseline={"n": 4}))
    assert [c["inputs"]["n"] for c in result.cases] == [4, 5, 7] and len(CALLS) == 3
    assert [(r["value"], r["delta"]) for r in result.summary if r["metric"] == "done"] == [(5, 1.0), (7, 3.0)]
    assert all(r["case"] != 0 for r in result.summary)  # the baseline is case 0 in `cases`, not a point of the axis


def test_no_difference_where_a_mean_is_missing():
    # at a gap of 500 nobody arrives: no mean time there, so no delta; the count still has one
    result = run_experiment(line, sens(axes={"gap": [1.0, 500.0]}, metrics={
        "done": ["block", "sink", "entries"], "time": ["block", "d", "mean_time"]}))
    assert [(r["value"], r["metric"], r["mean"], r["delta"]) for r in result.summary] == [
        (1.0, "done", 3.0, 0.0), (1.0, "time", 2.5, 0.0), (500.0, "done", 0.0, -3.0), (500.0, "time", None, None)]
    missing_base = run_experiment(line, sens(axes={"gap": [1.0]}, baseline={"gap": 500.0}, metrics={"time": ["block", "d", "mean_time"]}))
    assert [(r["mean"], r["delta"]) for r in missing_base.summary] == [(2.5, None)]


def test_a_baseline_named_in_two_ways_is_one_run():
    CALLS.clear()
    result = run_experiment(line, sens(axes={"n": [3.0, 5], "delay": [2.5]}))  # 3.0 is the baseline 3
    assert len(CALLS) == 2 and [r["case"] for r in result.summary if r["metric"] == "done"] == [0, 0, 1]


def test_the_summary_file_has_the_axis_the_value_and_the_delta(tmp_path):
    result = run_experiment(line, sens(), out=tmp_path / "out")
    with open(tmp_path / "out/summary.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [(r["axis"], r["value"], r["case"], r["metric"], r["delta"]) for r in rows[:4]] == [
        ("delay", "1.0", "1", "done", "0.0"), ("delay", "1.0", "1", "time", "-1.5"),
        ("delay", "2.5", "0", "done", "0.0"), ("delay", "2.5", "0", "time", "0.0")]
    assert len(rows) == len(result.summary) == 10
    with open(tmp_path / "out/replications.csv", newline="") as f:
        assert [r["case"] for r in csv.DictReader(f)] == ["0", "0", "1", "1", "2", "2", "3", "3"]  # no case twice


@pytest.mark.parametrize("change,where", [
    ({"axes": None}, "axes"),
    ({"axes": {}}, "axes"),
    ({"axes": {"n": []}}, "axes.n"),
    ({"axes": {"n": [3, 5, 3]}}, "axes.n"),
    ({"axes": {"speed": [1]}}, "axes.speed"),
    ({"axes": {"n": ["many"]}}, "axes.n"),
    ({"grid": {"n": [3]}}, "grid"),
    ({"sampling": {"draws": 2, "inputs": {"n": {"choices": [1]}}}}, "sampling"),
])
def test_bad_axes_are_refused(change, where):
    with pytest.raises(ExperimentError) as e:
        run_experiment(line, sens(**change))
    assert str(e.value).startswith(f"{where}: "), str(e.value)


def test_the_cli_shows_each_axis_with_the_baseline(tmp_path, capsys):
    import json

    from exp import clinic, clinic_spec
    (tmp_path / "clinic.vz.json").write_text(json.dumps(clinic()))
    (tmp_path / "s.vzexp.json").write_text(json.dumps({"model": "clinic.vz.json", **clinic_spec(
        mode="sensitivity", grid=None, axes={"early_staff": [1, 2], "rooms": [1, 3]})}))
    main(["experiment", str(tmp_path / "s.vzexp.json"), "--out", str(tmp_path / "out")])
    text = capsys.readouterr().out
    assert "sensitivity: 3 cases x 2 replications = 6 runs" in text
    assert 'baseline {"early_staff":1,"gap":2.0,"preempt":false,"rooms":3,"visit_mode":1.0}' in text
    assert "axis early_staff" in text and "axis rooms" in text and "(+0)" in text
