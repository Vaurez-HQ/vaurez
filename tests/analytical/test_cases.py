"""Every validation case check at the case's default seed: theory inside the 99% CI (or the check's
relative tolerance). Seeds are fixed; if one fails, run `vz validate --case NAME` on three seeds
before concluding. Never tune a seed."""
from functools import cache

import pytest

from vz.validation import CASES, find, run_case

# Analytical checks before the move into vz.validation: 25 closed-form CI checks plus Little's law.
N_BEFORE = 26


@cache
def results(name):
    case = find(name)
    return case.build(case.seed).run(**case.run)


@pytest.mark.parametrize("name,check", [(c.name, k.name) for c in CASES for k in c.checks])
def test_check(name, check):
    chk = next(k for k in find(name).checks if k.name == check)
    est = chk.metric(results(name))
    if chk.tol is not None:
        assert est.mean == pytest.approx(chk.theory, rel=chk.tol), f"{name} {check}: {est}"
    else:
        lo, hi = est.mean - est.half99, est.mean + est.half99
        assert lo <= chk.theory <= hi, f"{name} {check}: theory {chk.theory:.4f} outside 99% CI [{lo:.4f}, {hi:.4f}]"


def test_check_count_not_dropped():
    assert sum(len(c.checks) for c in CASES) >= N_BEFORE


def test_batch_arrivals_keep_members_inside_batches():
    assert results("batch_arrivals").stats[("system", "", "mean_in_batches")].mean > 0


def test_run_case_scales_for_deep_runs(monkeypatch):
    from vz import Model
    seen = []
    run = Model.run
    monkeypatch.setattr(Model, "run", lambda self, **kw: seen.append(kw) or run(self, **kw))
    case = find("failures")
    assert [c.name for c, _ in run_case(case, 3)] == ["unavailability"]
    run_case(case, 3, scale=4)
    assert seen[0] == case.run
    assert seen[1] == dict(until=8000, warmup=800, replications=80)
