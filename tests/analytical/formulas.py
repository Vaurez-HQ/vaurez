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
