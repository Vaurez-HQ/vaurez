"""Verdict for one check across seeds: PASS, NOISE, or FAIL, with a bias score."""
import math

EPS = 1e-9  # z exactly on the CI edge must not flip on rounding of the 95% to 99% rescale


def verdict(estimates, theory, tol=None) -> tuple:
    """`estimates` has one Estimate per seed. Each seed's interval is its 99% CI, or theory ± tol * |theory|
    when the check uses a relative tolerance. Bias is the mean over seeds of (sim - theory) / half-width.
    PASS: every seed covers (and |bias| < 1). NOISE: a minority misses and |bias| < 1.
    FAIL: a majority misses, or |bias| >= 1."""
    halves = [tol * abs(theory) if tol is not None else e.half99 for e in estimates]
    zs = [(e.mean - theory) / h if h > 0 else (0.0 if e.mean == theory else math.inf)
          for e, h in zip(estimates, halves)]
    bias = math.fsum(zs) / len(zs)
    misses = sum(abs(z) > 1 + EPS or math.isnan(z) for z in zs)
    if math.isnan(bias) or misses * 2 > len(zs) or abs(bias) >= 1 - EPS:
        return "FAIL", bias
    return ("PASS" if misses == 0 else "NOISE"), bias
