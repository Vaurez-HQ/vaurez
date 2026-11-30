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


def mm1_impatience(lam, mu, theta, nmax=200):
    """M/M/1+M: waiting customers renege at rate theta each. Birth and death chain on the number in
    system, truncated at nmax: birth lam, death mu + (n - 1) * theta."""
    w = [1.0]
    for n in range(1, nmax + 1):
        w.append(w[-1] * lam / (mu + (n - 1) * theta))
    p = [x / sum(w) for x in w]
    L = sum(n * pn for n, pn in enumerate(p))
    Lq = sum((n - 1) * pn for n, pn in enumerate(p) if n > 1)
    return {"L": L, "Lq": Lq, "P0": p[0], "P_abandon": theta * Lq / lam}


def _sigma(lams, mu):
    """Cumulative load of classes 0..k (class 0 has the highest priority)."""
    out, acc = [], 0.0
    for lam in lams:
        acc += lam / mu
        out.append(acc)
    return out


def priority_nonpreemptive(lams, mu):
    """M/M/1 with classes in priority order (highest first), common rate mu: W per class (Cobham)."""
    w0 = sum(lam * 2 / mu**2 for lam in lams) / 2  # sum lambda_i E[S^2] / 2
    sig = [0.0, *_sigma(lams, mu)]
    return [w0 / ((1 - sig[k]) * (1 - sig[k + 1])) + 1 / mu for k in range(len(lams))]


def priority_preemptive_resume(lams, mu):
    """M/M/1 preemptive resume, classes in priority order (highest first): W per class."""
    sig = [0.0, *_sigma(lams, mu)]
    out = []
    for k in range(len(lams)):
        r = sum(lam * 2 / mu**2 for lam in lams[:k + 1]) / 2
        out.append((1 / mu) / (1 - sig[k]) + r / ((1 - sig[k]) * (1 - sig[k + 1])))
    return out
