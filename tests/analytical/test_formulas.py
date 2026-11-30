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
