"""Parameter Variation through the Python API, on a native Python factory."""
import copy
import math
from types import MappingProxyType

import pytest
from exp import CALLS, line, noisy, spec

from vz import Model, SimError, stats
from vz.blocks import Delay, Sink, Source
from vz.experiments import ExperimentError, run_experiment


def test_a_two_input_grid_runs_every_case_in_order():
    CALLS.clear()
    seen = []
    result = run_experiment(line, spec(), progress=lambda case: seen.append(case["case"]))
    # axes in sorted name order (delay, then n), each list in its own order; the last axis turns fastest
    want = [{"delay": 2.5, "gap": 1.0, "n": 3}, {"delay": 2.5, "gap": 1.0, "n": 5},
            {"delay": 4.0, "gap": 1.0, "n": 3}, {"delay": 4.0, "gap": 1.0, "n": 5}]
    assert [c["inputs"] for c in result.cases] == want
    assert CALLS == [(inputs, 7) for inputs in want]  # one factory call per case, each with the whole map
    assert [c["case"] for c in result.cases] == seen == [0, 1, 2, 3]
    assert all(c["seed"] == "7" for c in result.cases)  # every case gets the experiment seed
    for case, inputs in zip(result.cases, want):
        assert [r["rep"] for r in case["replications"]] == [0, 1]
        assert [r["metrics"] for r in case["replications"]] == [{"done": inputs["n"], "time": inputs["delay"]}] * 2
        assert case["summary"]["done"] == {"n": 2, "mean": inputs["n"], "half": 0.0, "lo": inputs["n"], "hi": inputs["n"]}
    assert len(result.replications) == 8 and len(result.summary) == 8
    assert result.replications[5] == {"case": 2, "rep": 1, "seed": "7", "inputs": want[2],
                                      "metrics": {"done": 3, "time": 4.0}}
    assert result.settings["baseline"] == {"delay": 2.5, "gap": 1.0, "n": 3}


def test_defaults_fill_inputs_outside_the_grid_and_baseline_overrides_them():
    result = run_experiment(line, spec(grid={"n": [4]}, baseline={"delay": 1.0}))
    assert [c["inputs"] for c in result.cases] == [{"delay": 1.0, "gap": 1.0, "n": 4}]  # one case is a valid grid
    assert result.cases[0]["replications"][0]["metrics"] == {"done": 4, "time": 1.0}


def test_the_factory_gets_a_read_only_map():
    def factory(inputs, seed):
        assert isinstance(inputs, MappingProxyType)
        return line(inputs, seed)

    run_experiment(factory, spec(grid={"n": [1]}))


def test_the_caller_spec_is_not_changed():
    s = spec()
    before = copy.deepcopy(s)
    run_experiment(line, s)
    assert s == before


@pytest.mark.parametrize("change,where", [
    ({"vz_experiment": 2}, "vz_experiment"),
    ({"mode": "optimize"}, "mode"),
    ({"extra": 1}, "extra"),
    ({"seed": None}, "seed"),
    ({"seed": 1.0}, "seed"),
    ({"seed": True}, "seed"),
    ({"until": 0}, "until"),
    ({"until": math.inf}, "until"),
    ({"until": "100"}, "until"),
    ({"warmup": 100}, "warmup"),
    ({"warmup": -1}, "warmup"),
    ({"replications": 0}, "replications"),
    ({"replications": 2.0}, "replications"),
    ({"replications": True}, "replications"),
    ({"inputs": {"n": {"default": "three"}}}, "inputs.n"),
    ({"inputs": {"n": {"default": math.nan}}}, "inputs.n"),
    ({"inputs": {"n": {"value": 3}}}, "inputs.n"),
    ({"metrics": {}}, "metrics"),
    ({"metrics": {"done": ["block", "sink"]}}, "metrics.done"),
    ({"metrics": {"done": ["block", "sink", "nonsense"]}}, "metrics.done"),
    ({"metrics": {"done": ["system", "sink", "created"]}}, "metrics.done"),
    ({"metrics": {"done": ["custom", "x", "count"]}}, "metrics.done"),
    ({"grid": None}, "grid"),
    ({"grid": {}}, "grid"),
    ({"grid": {"n": []}}, "grid.n"),
    ({"grid": {"n": [3, 3]}}, "grid.n"),
    ({"grid": {"n": [3, 3.0]}}, "grid.n"),
    ({"grid": {"speed": [1]}}, "grid.speed"),
    ({"grid": {"n": [True]}}, "grid.n"),
    ({"grid": {"n": [math.inf]}}, "grid.n"),
    ({"grid": {"n": 3}}, "grid.n"),
    ({"baseline": {"speed": 1}}, "baseline.speed"),
    ({"baseline": {"n": "3"}}, "baseline.n"),
    ({"axes": {"n": [3]}}, "axes"),
    ({"sampling": {"draws": 2, "inputs": {"n": {"choices": [1]}}}}, "sampling"),
])
def test_a_bad_recipe_is_refused_before_anything_runs(change, where):
    CALLS.clear()
    with pytest.raises(ExperimentError) as e:
        run_experiment(line, spec(**change))
    assert str(e.value).startswith(f"{where}: "), str(e.value)
    assert CALLS == []


def test_a_flag_input_takes_only_flags():
    s = spec(inputs={"gap": {"default": 1.0}, "n": {"default": 3}, "delay": {"default": 2.5}, "on": {"default": True}})
    run_experiment(line, {**s, "grid": {"on": [True, False]}})
    with pytest.raises(ExperimentError, match=r"^grid\.on: "):
        run_experiment(line, {**s, "grid": {"on": [1]}})


def test_an_unknown_block_in_a_metric_is_refused_before_the_run():
    ran = []

    def factory(inputs, seed):
        m = line(inputs, seed)
        m.blocks["src"].on_exit = lambda e: ran.append(1)
        return m

    with pytest.raises(ExperimentError, match=r"^metrics\.done: no block 'nowhere'"):
        run_experiment(factory, spec(metrics={"done": ["block", "nowhere", "entries"]}))
    assert ran == []


@pytest.mark.parametrize("metric,only", [
    ("mean_wait", "Service and Seize"), ("preemptions", "Service"), ("share_busy", "Service"),
    ("fraction_open", "Hold"), ("mean_distance", "Move"), ("mean_speed", "Move"),
])
def test_a_metric_the_block_type_never_measures_is_refused_before_the_run(metric, only):
    """Else every case would run and the column would come back empty, with no word of why."""
    ran = []

    def factory(inputs, seed):
        m = line(inputs, seed)
        m.blocks["src"].on_exit = lambda e: ran.append(1)
        return m

    with pytest.raises(ExperimentError) as e:
        run_experiment(factory, spec(metrics={"x": ["block", "d", metric]}))
    assert str(e.value) == f"metrics.x: block 'd' is a Delay; {metric} is only measured at {only}"
    assert ran == []


def test_a_zero_count_is_zero_and_an_average_of_nothing_is_missing():
    # nobody arrives before the run ends: 0 entries is a count, the mean time has no data
    result = run_experiment(line, spec(grid={"gap": [500.0]}, metrics={
        "done": ["block", "sink", "entries"], "time": ["block", "d", "mean_time"], "all": ["system", "", "created"]}))
    case = result.cases[0]
    assert case["replications"][0]["metrics"] == {"done": 0, "time": None, "all": 0}
    assert case["summary"]["done"] == {"n": 2, "mean": 0.0, "half": 0.0, "lo": 0.0, "hi": 0.0}
    assert case["summary"]["time"] == {"n": 0, "mean": None, "half": None, "lo": None, "hi": None}


def test_one_replication_has_a_mean_and_no_interval():
    result = run_experiment(line, spec(replications=1, grid={"n": [3]}))
    assert result.cases[0]["summary"]["done"] == {"n": 1, "mean": 3.0, "half": None, "lo": None, "hi": None}


@pytest.mark.parametrize("factory,inputs", [(line, {"gap": 1.0, "n": 3, "delay": 2.5}), (noisy, {"gap": 2.0, "delay": 1.5})])
def test_a_case_gives_what_model_run_gives(factory, inputs):
    """The same model, seed, and settings run directly: every selected metric agrees, replication by replication."""
    metrics = {"done": ["block", "sink", "entries"], "time": ["system", "", "mean_time_in_system"],
               "inside": ["block", "d", "mean_contents"], "rate": ["system", "", "throughput"]}
    s = spec(inputs={k: {"default": v} for k, v in inputs.items()}, grid={"delay": [inputs["delay"]]},
             metrics=metrics, replications=4, until=300, warmup=20, seed=31)
    result = run_experiment(factory, s)
    direct = factory(inputs, 31).run(until=300.0, replications=4, warmup=20.0)
    per = stats.per_rep(direct.trace)
    assert [r["metrics"] for r in result.cases[0]["replications"]] == [
        {name: None if math.isnan(rep[tuple(key)]) else rep[tuple(key)] for name, key in metrics.items()} for rep in per]
    est = stats.estimate([rep[("system", "", "throughput")] for rep in per])
    assert result.cases[0]["summary"]["rate"] == {"n": 4, "mean": est.mean, "half": est.half,
                                                  "lo": est.lo, "hi": est.hi}
    if factory is noisy:
        assert len({r["metrics"]["time"] for r in result.cases[0]["replications"]}) == 4


def test_the_trace_header_of_a_case_is_an_ordinary_one(tmp_path):
    from vz.core import trace
    run_experiment(line, spec(grid={"n": [3]}), out=tmp_path / "out", keep_traces=True)
    kept = trace.read(tmp_path / "out/traces/case-0000.parquet")
    direct = line({"gap": 1.0, "n": 3, "delay": 2.5}, 7).run(until=100.0, replications=2, warmup=0.0)
    assert kept.equals(direct.trace) and trace.meta(kept) == direct.meta


def test_a_failing_factory_names_the_case_and_keeps_the_error():
    def factory(inputs, seed):
        if inputs["n"] == 5:
            raise KeyError("no such thing")
        return line(inputs, seed)

    done = []
    with pytest.raises(ExperimentError) as e:
        run_experiment(factory, spec(grid={"n": [3, 5, 7]}), progress=lambda case: done.append(case["case"]))
    assert 'case 1 (inputs {"delay":2.5,"gap":1.0,"n":5})' in str(e.value) and "KeyError" in str(e.value)
    assert isinstance(e.value.__cause__, KeyError)
    assert done == [0]  # progress only after a case that finished


def test_a_failing_block_keeps_where_it_failed():
    def factory(inputs, seed):
        m = Model(seed=seed)
        src = m.add(Source("src", 1.0))
        d = m.add(Delay("d", lambda e, t: 1 / (5 - inputs["n"])))
        k = m.add(Sink("sink"))
        m.connect(src.out, d.inp)
        m.connect(d.out, k.inp)
        return m

    with pytest.raises(ExperimentError) as e:
        run_experiment(factory, spec(grid={"n": [3, 5]}))
    assert "case 1" in str(e.value) and "ZeroDivisionError" in str(e.value)
    assert any("raised in block 'd'" in note for note in e.value.__cause__.__notes__)


@pytest.mark.parametrize("bad,message", [
    (lambda inputs, seed: None, "must return a Model"),
    (lambda inputs, seed: line(inputs, seed + 1), "seed"),
])
def test_a_factory_must_return_a_model_with_the_case_seed(bad, message):
    with pytest.raises(ExperimentError, match=message):
        run_experiment(bad, spec(grid={"n": [3]}))


def test_experiment_error_is_a_sim_error():
    assert issubclass(ExperimentError, SimError)
