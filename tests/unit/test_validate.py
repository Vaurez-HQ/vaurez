import pytest

from vz.cli import main
from vz.stats import Estimate, t_quantile
from vz.validation import cases
from vz.validation.verdict import verdict

N = 20
R = t_quantile(0.995, N - 1) / t_quantile(0.975, N - 1)  # 99% half / 95% half


def est(mean, half99):
    return Estimate(mean, half99 / R, N)


def test_pass_when_every_seed_covers():
    label, bias = verdict([est(1.1, 0.2), est(0.9, 0.2), est(1.0, 0.2)], 1.0)
    assert label == "PASS" and bias == pytest.approx(0.0)


def test_noise_when_a_minority_misses_and_bias_is_small():
    label, bias = verdict([est(1.3, 0.2), est(0.9, 0.2), est(1.0, 0.2)], 1.0)
    assert label == "NOISE" and bias == pytest.approx((1.5 - 0.5 + 0) / 3)


def test_fail_when_a_majority_misses():
    assert verdict([est(1.3, 0.2), est(0.7, 0.2), est(1.0, 0.2)], 1.0)[0] == "FAIL"


def test_fail_on_bias_one_even_if_every_seed_covers():
    label, bias = verdict([est(1.2, 0.2)] * 3, 1.0)
    assert label == "FAIL" and bias == pytest.approx(1.0)


def test_tolerance_replaces_the_ci():
    assert verdict([Estimate(1.02, 0.0001, N)], 1.0, tol=0.03)[0] == "PASS"
    assert verdict([Estimate(1.05, 0.0001, N)], 1.0, tol=0.03)[0] == "FAIL"


def test_validate_one_case_one_seed(capsys):
    main(["validate", "--case", "failures", "--seeds", "1"])
    out = capsys.readouterr().out
    assert "failures" in out and "unavailability" in out and "11" in out
    assert "PASS" in out or "NOISE" in out


def test_validate_mm1_one_seed(capsys):
    main(["validate", "--case", "mm1", "--seeds", "1"])
    out = capsys.readouterr().out
    for word in ("mm1", "Lq", "Wq", "bias", "verdict"):
        assert word in out


def test_validate_list(capsys):
    main(["validate", "--list"])
    out = capsys.readouterr().out
    for c in cases.CASES:
        assert c.name in out


def test_validate_exits_1_on_fail(monkeypatch, capsys):
    good = cases.find("failures")
    bad = cases.Case("bad", "wrong theory", good.build,
                     [cases.Check("unavailability", good.checks[0].metric, 0.5)], run=good.run)
    monkeypatch.setattr(cases, "CASES", [bad])
    with pytest.raises(SystemExit) as e:
        main(["validate", "--seeds", "1"])
    assert e.value.code == 1
    assert "FAIL" in capsys.readouterr().out
