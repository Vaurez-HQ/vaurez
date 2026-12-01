"""ResourcePool on its own: validation, capacity and schedule rows, shift changes with busy units,
periodic and one-pass schedules, failures and repairs (idle and busy units, every sampler form),
unit_attrs, stats, params, reset."""
import pytest

from helpers import at, chain, rows
from vz import Model, dist
from vz.blocks import Service, Sink, Source
from vz.resources import ResourcePool


def cap_rows(r):
    return [(t, d) for t, k, e, b, p, d in rows(r, ("capacity",))]


def busy_line(pool, n=1, ia=1.0, job=4.0, until=30, reps=1):
    m = Model()
    m.add(pool)
    chain(m, Source("src", ia, limit=n), Service("svc", pool, job), Sink("k"))
    return m.run(until=until, replications=reps)


def seizes(r):
    return [(t, e, u) for t, k, e, u in rows(r, ("seize",), cols=("t", "kind", "entity", "unit"))]


# validation

@pytest.mark.parametrize("kw,msg", [
    ({"capacity": 0}, "capacity must be an int >= 1"),
    ({"capacity": 1.5}, "capacity must be an int >= 1"),
    ({"schedule": [(1, 2)]}, "start at t=0"),
    ({"schedule": [(0, 1), (5, 2), (3, 1)]}, "be sorted"),
    ({"schedule": [(0, 1), (5, -1)]}, "k >= 0"),
    ({"schedule": [(0, 1), (5, 2)], "period": 5}, "period must be longer"),
    ({"schedule": [(0, 0), (5, 0)]}, "at least one unit"),
])
def test_validation(kw, msg):
    with pytest.raises(ValueError, match=msg):
        ResourcePool("p", **kw)
    with pytest.raises(ValueError, match="non-empty string"):
        ResourcePool("")


def test_size_is_the_schedule_maximum():
    p = ResourcePool("p", schedule=[(0, 1), (5, 3), (9, 0)])
    assert (p.capacity, p.size) == (1, 3)


# capacity and schedules

def test_capacity_row_at_start():
    assert cap_rows(busy_line(ResourcePool("p", 2))) == [(0.0, '{"capacity": 2}')]


def test_periodic_schedule_repeats_and_one_pass_stops():
    r = busy_line(ResourcePool("p", schedule=[(0, 1), (4, 2)], period=10), n=0, until=25)
    assert cap_rows(r) == [(0.0, '{"capacity": 1}'), (4.0, '{"capacity": 2}'), (10.0, '{"capacity": 1}'),
                           (14.0, '{"capacity": 2}'), (20.0, '{"capacity": 1}'), (24.0, '{"capacity": 2}')]
    r = busy_line(ResourcePool("p", schedule=[(0, 1), (4, 2)]), n=0, until=25)
    assert cap_rows(r) == [(0.0, '{"capacity": 1}'), (4.0, '{"capacity": 2}')]


def test_a_capacity_increase_grants_waiting_requests_at_once():
    r = busy_line(ResourcePool("p", schedule=[(0, 1), (2.5, 2)]), n=2, job=10.0)
    assert seizes(r) == [(1.0, 0, 0), (2.5, 1, 1)]


def test_a_busy_unit_going_off_shift_finishes_its_task_first():
    r = busy_line(ResourcePool("p", schedule=[(0, 2), (3, 1)]), n=3, job=4.0)
    # 0 on unit 0 (1..5), 1 on unit 1 (2..6) though unit 1 is off shift from 3; 2 waits for unit 0
    assert seizes(r) == [(1.0, 0, 0), (2.0, 1, 1), (5.0, 2, 0)]


def test_zero_capacity_period():
    r = busy_line(ResourcePool("p", schedule=[(0, 0), (5, 1)]), n=1, job=1.0)
    assert seizes(r) == [(5.0, 0, 0)]


# failures

def test_idle_unit_fails_and_is_repaired():
    r = busy_line(ResourcePool("p", 1, failures=(3.0, 2.0)), n=0, until=12)
    assert [(t, k) for t, k, *_ in rows(r, ("fail", "repair"))] == [
        (3.0, "fail"), (5.0, "repair"), (8.0, "fail"), (10.0, "repair")]


def test_a_failed_unit_is_not_granted_and_repair_grants():
    r = busy_line(ResourcePool("p", 1, failures=(0.5, 2.0)), n=1, job=1.0, until=3)
    assert seizes(r) == [(2.5, 0, 0)]


def test_a_busy_unit_fails_at_release():
    r = busy_line(ResourcePool("p", 1, failures=(2.0, 3.0)), n=2, job=4.0, until=12)
    at5 = [(k, e) for t, k, e, *_ in rows(r) if t == 5.0 and k in ("release", "fail", "seize")]
    assert at5 == [("release", 0), ("fail", None)]  # entity 1 waits for the repair
    assert seizes(r)[1] == (8.0, 1, 0)


def test_failure_sampler_forms_and_per_unit_streams():
    a = busy_line(ResourcePool("p", 2, failures=(dist.expo(5.0), dist.expo(1.0))), n=0, until=50)
    b = busy_line(ResourcePool("p", 2, failures=(lambda u, t, rng: rng.expovariate(0.2),
                                                 lambda u, t, rng: rng.expovariate(1.0))), n=0, until=50)
    assert rows(a) == rows(b)
    r = busy_line(ResourcePool("p", 2, failures=(lambda u, t: 3.0 + u.index, 1.0)), n=0, until=5)
    assert [(t, u) for t, k, u in rows(r, ("fail",), cols=("t", "kind", "unit"))] == [(3.0, 0), (4.0, 1)]


# unit_attrs

def test_unit_attrs_with_and_without_rng():
    p = ResourcePool("p", 2, unit_attrs=lambda i: {"skill": "x" * (i + 1)})
    busy_line(p, n=0)
    assert [u.skill for u in p.units] == ["x", "xx"]
    p = ResourcePool("p", 2, unit_attrs=lambda i, rng: {"r": rng.random()})
    busy_line(p, n=0)
    assert all(0 <= u.r < 1 for u in p.units)


# stats, params, reset

def test_pool_stats():
    st = busy_line(ResourcePool("p", schedule=[(0, 2), (5, 1)]), n=1, job=4.0, until=10).stats
    v = lambda k: st[("pool", "p", k)].mean
    assert (v("mean_busy"), v("mean_capacity"), v("seizes"), v("failures"), v("mean_failed")) == (0.4, 1.5, 1, 0, 0)
    assert v("utilization") == pytest.approx(0.4 / 1.5)


def test_params_and_reset():
    p = ResourcePool("p", schedule=[(0, 1), (4, 2)], period=10, failures=(6.0, 1.0))
    r = busy_line(p, n=3, until=25, reps=2)
    g = r.meta["graph"]["pools"][0]
    assert (g["capacity"], g["size"], g["schedule"], g["period"]) == (1, 2, [[0.0, 1], [4.0, 2]], 10)
    assert rows(r, rep=0) == rows(r, rep=1)



# mutation-testing kills (phase 1.5.4)

def test_validation_messages_and_three_step_period():
    with pytest.raises(ValueError, match="^pool id must be a non-empty string$"):
        ResourcePool("")
    with pytest.raises(ValueError, match="period must be longer"):
        ResourcePool("p", schedule=[(0, 1), (5, 2), (8, 1)], period=7)


def test_capacity_down_limits_grants_to_k_units():
    r = busy_line(ResourcePool("p", schedule=[(0, 3), (0.5, 1)]), n=3, ia=1.0, job=0.5)
    assert seizes(r) == [(1.0, 0, 0), (2.0, 1, 0), (3.0, 2, 0)]
    r = busy_line(ResourcePool("p", schedule=[(0, 3), (0.5, 1)]), n=2, ia=1.0, job=5.0)
    assert seizes(r) == [(1.0, 0, 0), (6.0, 1, 0)]  # capacity 1 from 0.5: unit 1 is never handed out


def test_a_schedule_change_before_time_one_applies():
    r = busy_line(ResourcePool("p", schedule=[(0, 0), (0.5, 1)]), n=1, ia=0.75, job=1.0)
    assert seizes(r) == [(0.75, 0, 0)]


def test_repair_sampler_gets_the_unit_and_params_list_failures():
    p = ResourcePool("p", 2, failures=(3.0, lambda u, t: 1.0 + u.index))
    r = busy_line(p, n=0, until=6)
    assert [(t, k, u) for t, k, u in rows(r, ("repair",), cols=("t", "kind", "unit"))] == [(4.0, "repair", 0), (5.0, "repair", 1)]
    assert "failures" in r.meta["graph"]["pools"][0]


# failure clock (F04)

def test_clock_validation_and_params():
    with pytest.raises(ValueError, match="clock must be"):
        ResourcePool("p", 1, failures=(1.0, 1.0), clock="wall")
    with pytest.raises(ValueError, match="clock needs failures"):
        ResourcePool("p", 1, clock="busy")
    r = busy_line(ResourcePool("p", 1, failures=(5.0, 1.0), clock="busy"), n=0, until=5)
    assert r.meta["graph"]["pools"][0]["clock"] == "busy"


def test_busy_clock_counts_only_held_time():
    # jobs [2,3], [4,5], ... (busy half the time); 9.5 busy minutes to failure fall due mid job at
    # 20.5, so the unit fails at its release at 21, is repaired at 21.5, and the clock restarts
    r = busy_line(ResourcePool("p", 1, failures=(9.5, 0.5), clock="busy"), n=30, ia=2.0, job=1.0, until=45)
    assert [(t, k) for t, k, *_ in rows(r, ("fail", "repair"))] == [
        (21.0, "fail"), (21.5, "repair"), (41.0, "fail"), (41.5, "repair")]


def test_busy_clock_idle_unit_never_fails():
    r = busy_line(ResourcePool("p", 1, failures=(1.0, 1.0), clock="busy"), n=0, until=50)
    assert not rows(r, ("fail",))
