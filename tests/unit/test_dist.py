import random
from types import SimpleNamespace

import pytest

from vz import dist


def test_same_seed_same_samples():
    d = dist.expo(2.0)
    a = [d.sample(random.Random(7)) for _ in range(3)]
    b = [d.sample(random.Random(7)) for _ in range(3)]
    assert a == b


def test_expo_mean():
    rng = random.Random(0)
    d = dist.expo(2.0)
    xs = [d.sample(rng) for _ in range(200_000)]
    assert sum(xs) / len(xs) == pytest.approx(2.0, rel=0.01)


def test_tri_bounds_and_mean():
    rng = random.Random(0)
    d = dist.tri(1, 2, 6)
    xs = [d.sample(rng) for _ in range(100_000)]
    assert min(xs) >= 1 and max(xs) <= 6
    assert sum(xs) / len(xs) == pytest.approx(3.0, rel=0.01)


def test_repr_is_stable():
    assert repr(dist.expo(2.0)) == "expo(2.0)"
    assert repr(dist.tri(1, 2, 6)) == "tri(1, 2, 6)"


def test_as_sampler_variants():
    model = SimpleNamespace(rng=random.Random(0), now=5.0)
    assert dist.as_sampler(3)(model, None) == 3.0
    assert dist.as_sampler(dist.const(4.0))(model, None) == 4.0
    seen = []
    f = dist.as_sampler(lambda e, t: seen.append((e, t)) or 1.5)
    assert f(model, "E") == 1.5
    assert seen == [("E", 5.0)]


def test_as_sampler_rejects_garbage():
    with pytest.raises(TypeError):
        dist.as_sampler("fast")
