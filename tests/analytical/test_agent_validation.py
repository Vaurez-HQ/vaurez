"""Validation of the agent layer against theory, at 99% on fixed seeds (never tuned)."""
import math
import statistics

from vz import Model
from vz.stats import per_rep


def test_a_rate_events_count_is_poisson_in_mean_and_variance():
    rate, until, n = 3.0, 100.0, 200
    m = Model(seed=20261219)
    m.var("count", 0)
    m.event("e", lambda main: setattr(main, "count", main.count + 1), rate=rate)
    counts = [rep[("var", "count", "final")] for rep in per_rep(m.run(until=until, replications=n).trace)]
    mean, lam = statistics.fmean(counts), rate * until
    assert abs(mean - lam) <= 2.576 * math.sqrt(lam / n), mean
    # dispersion index: sum((x - mean)^2) / lam is chi-square with n - 1 df for Poisson counts;
    # Wilson-Hilferty for its 99% interval.
    d = sum((x - mean) ** 2 for x in counts) / lam
    k = n - 1
    lo, hi = (k * (1 - 2 / (9 * k) + s * 2.576 * math.sqrt(2 / (9 * k))) ** 3 for s in (-1, 1))
    assert lo <= d <= hi, (d, lo, hi)
