"""Closed-form queueing results used as ground truth."""
from math import factorial


def mmc(lam, mu, c):
    a, rho = lam / mu, lam / (c * mu)
    tail = a**c / factorial(c) / (1 - rho)
    p_wait = tail / (sum(a**k / factorial(k) for k in range(c)) + tail)  # Erlang C
    lq = p_wait * rho / (1 - rho)
    return {"Lq": lq, "L": lq + a, "Wq": lq / lam, "W": (lq + a) / lam}


def mmck(lam, mu, c, K):
    a = lam / mu
    w = [a**n / factorial(n) if n <= c else a**n / (factorial(c) * c ** (n - c)) for n in range(K + 1)]
    p = [x / sum(w) for x in w]
    L = sum(n * pn for n, pn in enumerate(p))
    Lq = sum((n - c) * pn for n, pn in enumerate(p) if n > c)
    return {"P_block": p[K], "L": L, "Lq": Lq, "W": L / (lam * (1 - p[K]))}


def md1(lam, d):
    rho = lam * d
    lq = rho**2 / (2 * (1 - rho))  # Pollaczek-Khinchine with zero service variance
    return {"Lq": lq, "L": lq + rho, "W": (lq + rho) / lam}


def assert_covers(est, theory, what):
    """Assert theory lies in the 99% CI. The suite makes ~25 such checks, so 95% per check would
    miss by chance on most seed sets; bugs show up as bias across seeds instead."""
    from vz.stats import t_quantile
    half = est.half * t_quantile(0.995, est.n - 1) / t_quantile(0.975, est.n - 1)
    assert est.mean - half <= theory <= est.mean + half, (
        f"{what}: theory {theory:.4f} outside 99% CI [{est.mean - half:.4f}, {est.mean + half:.4f}] (95%: {est})")
