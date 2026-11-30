"""Distributions. A Dist samples with an explicit rng so runs are reproducible."""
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
