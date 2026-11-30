"""Distributions. A Dist samples with an explicit rng so runs are reproducible."""
import bisect
import math
import numbers

from vz.core.callables import takes_rng


class Dist:
    def __init__(self, name, fn, *args):
        self.name, self.fn, self.args = name, fn, args

    def sample(self, rng) -> float:
        return self.fn(rng, *self.args)

    def __repr__(self):
        return f"{self.name}({', '.join(map(repr, self.args))})"


def const(v):
    return Dist("const", lambda rng, v: v, v)


def expo(mean):
    return Dist("expo", lambda rng, m: rng.expovariate(1.0 / m), mean)


def uniform(a, b):
    return Dist("uniform", lambda rng, a, b: rng.uniform(a, b), a, b)


def tri(low, mode, high):
    # random.triangular takes (low, high, mode)
    return Dist("tri", lambda rng, lo, mo, hi: rng.triangular(lo, hi, mo), low, mode, high)


def normal(mu, sigma):
    return Dist("normal", lambda rng, m, s: rng.gauss(m, s), mu, sigma)


def lognormal(mu, sigma):
    return Dist("lognormal", lambda rng, m, s: rng.lognormvariate(m, s), mu, sigma)


def erlang(k, mean):
    return Dist("erlang", lambda rng, k, m: rng.gammavariate(k, m / k), k, mean)


def gamma(shape, scale):
    return Dist("gamma", lambda rng, a, b: rng.gammavariate(a, b), shape, scale)


def weibull(scale, shape):
    return Dist("weibull", lambda rng, a, b: rng.weibullvariate(a, b), scale, shape)


def empirical(values):
    return Dist("empirical", lambda rng, vs: rng.choice(vs), tuple(values))


def as_sampler(spec):
    """number | Dist | callable(entity, t) or callable(entity, t, rng) -> sampler(model, entity) -> float."""
    if isinstance(spec, numbers.Real):
        v = float(spec)
        return lambda model, entity: v
    if isinstance(spec, Dist):
        return lambda model, entity: spec.sample(model.rng)
    if callable(spec):
        if takes_rng(spec, 2):
            return lambda model, entity: spec(entity, model.now, model.rng)
        return lambda model, entity: spec(entity, model.now)
    raise TypeError(f"expected a number, Dist, or callable(entity, t), got {spec!r}")


class rate_schedule:
    """Poisson arrivals whose rate steps through `[(t, rate), ...]` (first t = 0), repeating every
    `period`, or holding the last rate forever without one. Use it as a Source interarrival.
    Exact: it inverts the integrated rate from the current time, so rate-0 segments get no
    arrivals and no rate is ever thinned. Without a period, a last rate of 0 stops arrivals."""

    def __init__(self, steps, period=None):
        steps = [(float(t), float(r)) for t, r in steps]
        ts = [t for t, _ in steps]
        if not steps or ts[0] != 0 or ts != sorted(ts):
            raise ValueError("rate_schedule: steps must start at t=0 and be sorted")
        if any(r < 0 for _, r in steps):
            raise ValueError("rate_schedule: rates must be >= 0")
        if period is not None and period <= ts[-1]:
            raise ValueError("rate_schedule: period must be longer than the last step time")
        if not any(r > 0 for _, r in steps):
            raise ValueError("rate_schedule: needs a positive rate")
        self.steps, self.period = steps, period

    def __repr__(self):
        return f"rate_schedule({self.steps!r}, period={self.period!r})"

    def __call__(self, entity, t, rng):
        steps, period = self.steps, self.period
        k = int(t // period) if period else 0
        base = k * period if period else 0.0
        i = bisect.bisect_right(steps, (t - base, math.inf)) - 1
        need, s = rng.expovariate(1.0), t  # unit-rate work left to the next arrival
        while True:
            rate = steps[i][1]
            if i + 1 < len(steps):
                end = base + steps[i + 1][0]
            elif period:
                end = base + period
            else:
                return s + need / rate - t if rate > 0 else math.inf
            if rate > 0 and need <= rate * (end - s):
                return s + need / rate - t
            need -= rate * (end - s)
            s, i = end, i + 1
            if i == len(steps):
                base, i = base + period, 0
