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


# rate_schedule (F06)

def arrivals(sampler, until, rng):
    t, out = 0.0, []
    while True:
        t += sampler(None, t, rng)
        if t >= until:
            return out
        out.append(t)


def test_rate_schedule_counts_per_segment_match_rate_times_duration():
    import statistics
    rs = dist.rate_schedule([(0, 2.0), (3, 0.0), (5, 0.5)], period=10)
    rng = random.Random(1)
    # segments over two periods: [0,3) rate 2, [3,5) 0, [5,10) 0.5, then repeat
    bins = [(0, 3, 6.0), (3, 5, 0.0), (5, 10, 2.5), (10, 13, 6.0), (13, 15, 0.0), (15, 20, 2.5)]
    counts = [[] for _ in bins]
    for _ in range(4000):
        ts = arrivals(rs, 20.0, rng)
        for k, (a, b, _) in enumerate(bins):
            counts[k].append(sum(a <= x < b for x in ts))
    for (a, b, expect), c in zip(bins, counts):
        m = statistics.fmean(c)
        # 4 non-zero bins checked at once: 99.9% each keeps the family-wise level near 99.6%
        half = 3.29 * statistics.stdev(c) / len(c) ** 0.5 if expect else 0.0
        assert abs(m - expect) <= half, (a, b, m, expect)


def test_rate_schedule_without_period_keeps_the_last_rate_or_stops():
    rng = random.Random(2)
    rs = dist.rate_schedule([(0, 0.0), (4, 1.0)])
    assert all(x >= 4 for x in arrivals(rs, 50.0, rng))
    stop = dist.rate_schedule([(0, 1.0), (4, 0.0)])
    assert stop(None, 4.0, rng) == float("inf")
    assert all(x < 4 for x in arrivals(stop, 50.0, rng))


def test_rate_schedule_starts_mid_period_and_from_a_segment_boundary():
    rs = dist.rate_schedule([(0, 0.0), (5, 1e9)], period=10)
    rng = random.Random(3)
    assert 25.0 <= 23.0 + rs(None, 23.0, rng) < 25.001  # zero until 25 in the third period
    assert 15.0 <= 10.0 + rs(None, 10.0, rng) < 15.001
    assert 0 < rs(None, 7.0, rng) < 0.001


@pytest.mark.parametrize("steps,period,msg", [
    ([], None, "start at t=0"),
    ([(1, 1.0)], None, "start at t=0"),
    ([(0, 1.0), (5, 1.0), (3, 1.0)], None, "sorted"),
    ([(0, -1.0)], None, "rates must be >= 0"),
    ([(0, 0.0), (5, 0.0)], 10, "positive rate"),
    ([(0, 0.0)], None, "positive rate"),
    ([(0, 1.0), (5, 1.0)], 5, "period must be longer"),
])
def test_rate_schedule_validation(steps, period, msg):
    with pytest.raises(ValueError, match=msg):
        dist.rate_schedule(steps, period)


def test_rate_schedule_feeds_a_source_and_has_a_stable_repr():
    from vz import Model
    from vz.blocks import Sink, Source
    rs = dist.rate_schedule([(0, 0.0), (5, 2.0), (8, 0.0)], period=10)
    assert repr(rs) == "rate_schedule([(0.0, 0.0), (5.0, 2.0), (8.0, 0.0)], period=10)"
    m = Model(seed=4)
    m.connect(m.add(Source("src", rs)).out, m.add(Sink("k")).inp)
    r = m.run(until=40)
    ts = [x["t"] for x in r.trace.to_pylist() if x["kind"] == "create"]
    assert ts and all(5 <= t % 10 < 8 for t in ts)
