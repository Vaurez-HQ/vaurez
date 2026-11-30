import pytest

from vz.validation.formulas import md1, mm1_impatience, mmc, mmck, priority_nonpreemptive, priority_preemptive_resume


def test_mm1_is_mmc_with_one_server():
    r = mmc(0.5, 1.0, 1)
    assert (r["Lq"], r["L"], r["W"]) == pytest.approx((0.5, 1.0, 2.0))


def test_mmc_hand_computed():
    r = mmc(2.0, 1.0, 3)
    assert r["Lq"] == pytest.approx(8 / 9)
    assert r["L"] == pytest.approx(2 + 8 / 9)


def test_mmck_erlang_loss_and_limit():
    assert mmck(1.0, 1.0, 1, 1)["P_block"] == pytest.approx(0.5)
    assert mmck(2.0, 1.0, 3, 300)["L"] == pytest.approx(mmc(2.0, 1.0, 3)["L"], rel=1e-6)


def test_md1():
    assert md1(0.5, 1.0)["L"] == pytest.approx(0.75)


def test_mm1_impatience_limits():
    # no impatience: plain M/M/1
    assert mm1_impatience(0.5, 1.0, 1e-12)["L"] == pytest.approx(1.0, rel=1e-6)
    # mu = theta: the chain is M/M/inf, Poisson(lam/mu)
    r = mm1_impatience(0.8, 1.0, 1.0)
    assert r["L"] == pytest.approx(0.8)
    # flow balance: arrivals = served + abandoned
    r = mm1_impatience(0.8, 1.0, 0.5)
    assert 0.8 * (1 - r["P_abandon"]) == pytest.approx(1.0 * (1 - r["P0"]))


def test_priority_formulas_match_hand_values():
    # two classes, lambda 0.3 each, mu 1: Cobham and preemptive resume closed forms
    assert priority_nonpreemptive([0.3, 0.3], 1.0) == pytest.approx([0.6 / 0.7 + 1, 0.6 / (0.7 * 0.4) + 1])
    assert priority_preemptive_resume([0.3, 0.3], 1.0) == pytest.approx([1 / 0.7, 1 / (0.7 * 0.4)])
    # one class: both reduce to M/M/1
    assert priority_nonpreemptive([0.5], 1.0)[0] == pytest.approx(mmc(0.5, 1.0, 1)["W"])
    assert priority_preemptive_resume([0.5], 1.0)[0] == pytest.approx(mmc(0.5, 1.0, 1)["W"])
