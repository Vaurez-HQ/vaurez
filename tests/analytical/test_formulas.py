import pytest

from formulas import md1, mmc, mmck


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
    from formulas import mm1_impatience
    # no impatience: plain M/M/1
    assert mm1_impatience(0.5, 1.0, 1e-12)["L"] == pytest.approx(1.0, rel=1e-6)
    # mu = theta: the chain is M/M/inf, Poisson(lam/mu)
    r = mm1_impatience(0.8, 1.0, 1.0)
    assert r["L"] == pytest.approx(0.8)
    # flow balance: arrivals = served + abandoned
    r = mm1_impatience(0.8, 1.0, 0.5)
    assert 0.8 * (1 - r["P_abandon"]) == pytest.approx(1.0 * (1 - r["P0"]))
