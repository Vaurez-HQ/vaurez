"""Monte Carlo: one case many times, or many sampled cases."""
import hashlib
import random

import pytest
from exp import CALLS, line, noisy, spec

from vz import stats
from vz.experiments import ExperimentError, case_seed, histogram, quantile, run_experiment

NOISY = {"inputs": {"gap": {"default": 2.0}, "delay": {"default": 1.5}}, "grid": None, "mode": "monte_carlo",
         "metrics": {"done": ["block", "sink", "entries"], "time": ["system", "", "mean_time_in_system"]}}


def mc(**over):
    return spec(**{**NOISY, "replications": 6, "until": 300, **over})


def sampled(draws=5, **over):
    return mc(**{"replications": 3, "sampling": {"draws": draws, "inputs": {
        "gap": {"dist": "tri", "args": [1.5, 2.0, 3.0]}, "delay": {"dist": "uniform", "args": [1.0, 2.0]}}}, **over})


def test_quantiles_interpolate_at_p_times_n_less_one():
    assert quantile([4, 1, 3, 2], 0.5) == 2.5
    assert quantile([1, 2, 3, 4], 0.05) == pytest.approx(1.15)
    assert quantile([1, 2, 3, 4], 0.95) == pytest.approx(3.85)
    assert quantile([10, 20], 0.25) == 12.5
    assert quantile([7], 0.05) == quantile([7], 0.5) == quantile([7], 0.95) == 7  # one value is all three
    assert quantile([], 0.5) is None


def test_a_histogram_counts_ten_equal_bins():
    assert histogram(list(range(20))) == {"lo": 0, "hi": 19, "counts": [2] * 10}
    assert histogram([0, 1, 1, 10]) == {"lo": 0, "hi": 10, "counts": [1, 2, 0, 0, 0, 0, 0, 0, 0, 1]}
    assert histogram([3, 3, 3]) == {"lo": 3, "hi": 3, "counts": [3]}
    assert histogram([]) is None


def test_fixed_inputs_are_one_case_of_ordinary_replications():
    result = run_experiment(noisy, mc())
    assert len(result.cases) == 1 and result.cases[0]["inputs"] == {"delay": 1.5, "gap": 2.0}
    assert result.cases[0]["seed"] == "7" and "draw" not in result.cases[0]
    per = stats.per_rep(noisy({"gap": 2.0, "delay": 1.5}, 7).run(until=300.0, replications=6).trace)
    times = [p[("system", "", "mean_time_in_system")] for p in per]
    assert [r["metrics"]["time"] for r in result.cases[0]["replications"]] == times
    d = result.distributions["time"]
    assert (d["of"], d["n"]) == ("replications", 6) and len(set(times)) == 6
    assert (d["p05"], d["median"], d["p95"]) == (quantile(times, 0.05), quantile(times, 0.5), quantile(times, 0.95))
    assert sum(d["histogram"]["counts"]) == 6 and (d["histogram"]["lo"], d["histogram"]["hi"]) == (min(times), max(times))


def test_a_constant_metric_has_one_bin_and_one_value():
    result = run_experiment(line, spec(mode="monte_carlo", grid=None, replications=4))
    d = result.distributions["done"]
    assert d == {"of": "replications", "n": 4, "p05": 3, "median": 3, "p95": 3, "histogram": {"lo": 3, "hi": 3, "counts": [4]}}


def test_fixed_inputs_need_two_replications():
    with pytest.raises(ExperimentError, match="^replications: Monte Carlo with fixed inputs needs at least 2"):
        run_experiment(noisy, mc(replications=1))


def test_draws_and_seeds_follow_the_written_rule():
    result = run_experiment(noisy, sampled())
    rng = random.Random("vz-experiment-v1:inputs:7")
    want = []
    for _ in range(5):  # one stream; within a draw, inputs in sorted name order: delay, then gap
        delay = rng.uniform(1.0, 2.0)
        want.append({"delay": delay, "gap": rng.triangular(1.5, 3.0, 2.0)})
    assert [c["inputs"] for c in result.cases] == want
    assert [c["draw"] for c in result.cases] == [0, 1, 2, 3, 4]
    seeds = [int.from_bytes(hashlib.sha256(f"vz-experiment-v1:case:7:{i}".encode()).digest()[:16], "big") for i in range(5)]
    assert [c["seed"] for c in result.cases] == [str(s) for s in seeds] and len(set(seeds)) == 5
    assert case_seed(7, 0) == seeds[0] and all(0 <= s < 2**128 for s in seeds)


def test_the_draws_do_not_depend_on_the_model_or_the_run():
    a = run_experiment(noisy, sampled())
    b = run_experiment(noisy, sampled(until=50, replications=2))
    assert [c["inputs"] for c in a.cases] == [c["inputs"] for c in b.cases]
    assert [c["seed"] for c in a.cases] == [c["seed"] for c in b.cases]
    assert [c["inputs"] for c in run_experiment(noisy, sampled(draws=3)).cases] == [c["inputs"] for c in a.cases[:3]]
    assert run_experiment(noisy, sampled()).data == a.data  # and the whole experiment repeats
    assert [c["inputs"] for c in run_experiment(noisy, sampled(seed=8)).cases] != [c["inputs"] for c in a.cases]


def test_a_choice_draws_from_the_list_and_equal_draws_still_run_apart():
    CALLS.clear()
    s = spec(mode="monte_carlo", grid=None, replications=2,
             sampling={"draws": 6, "inputs": {"n": {"choices": [2, 4]}}})
    result = run_experiment(line, s)
    picked = [c["inputs"]["n"] for c in result.cases]
    rng = random.Random("vz-experiment-v1:inputs:7")
    assert picked == [rng.choice([2, 4]) for _ in range(6)] and set(picked) == {2, 4}
    assert len(CALLS) == 6 and len({seed for _, seed in CALLS}) == 6  # a fresh model and seed per draw
    assert [c["summary"]["done"]["mean"] for c in result.cases] == picked
    same = run_experiment(noisy, mc(replications=2, sampling={"draws": 3, "inputs": {"gap": {"choices": [2.0]}}}))
    assert len({c["summary"]["time"]["mean"] for c in same.cases}) == 3  # the same inputs, three different runs


def test_the_distribution_is_of_case_means_not_of_pooled_replications():
    result = run_experiment(noisy, sampled(draws=7))
    means = [c["summary"]["time"]["mean"] for c in result.cases]
    pooled = [r["metrics"]["time"] for r in result.replications]
    d = result.distributions["time"]
    assert (d["of"], d["n"]) == ("case_means", 7) and len(pooled) == 21
    assert (d["p05"], d["median"], d["p95"]) == tuple(quantile(means, p) for p in (0.05, 0.5, 0.95))
    assert d["p95"] != quantile(pooled, 0.95) and d["p05"] != quantile(pooled, 0.05)
    assert sum(d["histogram"]["counts"]) == 7


def test_a_draw_with_no_data_is_not_an_observation():
    # with a gap of 500 nobody arrives, so that draw has no mean time
    s = spec(mode="monte_carlo", grid=None, replications=2, metrics={"time": ["block", "d", "mean_time"]},
             sampling={"draws": 8, "inputs": {"gap": {"choices": [1.0, 500.0]}}})
    result = run_experiment(line, s)
    empty = [c["inputs"]["gap"] == 500.0 for c in result.cases]
    assert 0 < sum(empty) < 8
    assert [c["summary"]["time"]["mean"] is None for c in result.cases] == empty
    assert result.distributions["time"]["n"] == 8 - sum(empty)
    assert result.distributions["time"]["median"] == 2.5


def test_a_saved_draw_runs_again_from_its_inputs_and_seed():
    result = run_experiment(noisy, sampled())
    case = result.cases[3]
    per = stats.per_rep(noisy(case["inputs"], int(case["seed"])).run(until=300.0, replications=3).trace)
    assert [r["metrics"] for r in case["replications"]] == [
        {"done": p[("block", "sink", "entries")], "time": p[("system", "", "mean_time_in_system")]} for p in per]


@pytest.mark.parametrize("sampling,where", [
    ({"draws": 0, "inputs": {"gap": {"choices": [1.0]}}}, "sampling.draws"),
    ({"draws": 2.0, "inputs": {"gap": {"choices": [1.0]}}}, "sampling.draws"),
    ({"draws": 2}, "sampling"),
    ({"draws": 2, "inputs": {}}, "sampling.inputs"),
    ({"draws": 2, "inputs": {"gap": {"choices": [1.0]}}, "seed": 1}, "sampling"),
    ({"draws": 2, "inputs": {"speed": {"choices": [1.0]}}}, "sampling.inputs.speed"),
    ({"draws": 2, "inputs": {"gap": {"choices": []}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": {"choices": [1.0, True]}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": {"dist": "expo", "args": [1.0]}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": {"dist": "tri", "args": [1.0, 2.0]}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": {"dist": "tri", "args": [1.0, 3.0, 2.0]}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": {"dist": "uniform", "args": [2.0, 1.0]}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": {"dist": "uniform", "args": [1.0, "2"]}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": {"dist": "uniform", "args": [1.0, 2.0], "choices": [1]}}}, "sampling.inputs.gap"),
    ({"draws": 2, "inputs": {"gap": 2.0}}, "sampling.inputs.gap"),
])
def test_bad_sampling_is_refused_before_anything_runs(sampling, where):
    CALLS.clear()
    with pytest.raises(ExperimentError) as e:
        run_experiment(line, spec(mode="monte_carlo", grid=None, sampling=sampling))
    assert str(e.value).startswith(f"{where}: "), str(e.value)
    assert CALLS == []


def test_a_flag_is_sampled_with_choices():
    s = spec(inputs={"gap": {"default": 1.0}, "n": {"default": 3}, "delay": {"default": 2.5}, "on": {"default": True}},
             mode="monte_carlo", grid=None)
    run_experiment(line, {**s, "sampling": {"draws": 2, "inputs": {"on": {"choices": [True, False]}}}})
    with pytest.raises(ExperimentError, match=r"^sampling\.inputs\.on: a flag is sampled with choices"):
        run_experiment(line, {**s, "sampling": {"draws": 2, "inputs": {"on": {"dist": "uniform", "args": [0, 1]}}}})


def test_a_sampled_value_the_model_file_refuses_names_its_draw(tmp_path):
    import json

    from exp import clinic, clinic_spec
    (tmp_path / "clinic.vz.json").write_text(json.dumps(clinic()))
    s = clinic_spec(mode="monte_carlo", grid=None,
                    sampling={"draws": 4, "inputs": {"early_staff": {"dist": "uniform", "args": [1, 3]}}})
    with pytest.raises(ExperimentError) as e:  # a schedule holds whole units: an int field is sampled with choices
        run_experiment(tmp_path / "clinic.vz.json", s)
    assert str(e.value).startswith("sampling.inputs.early_staff: draw 0: the model refuses ") and "k an int" in str(e.value)
