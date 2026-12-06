import pytest

from vz import Model
from vz.blocks import Move, Sink, Source
from vz.space import Space
from vz.stats import summarize


def model():
    """One walker a time unit apart, from a to b (10) at speed 2, then b to c (5) at speed 5."""
    m = Model()
    sp = m.space = Space()
    sp.point("a", 0, 0), sp.point("b", 10, 0), sp.point("c", 10, 5)
    sp.path("a", "b"), sp.path("b", "c")
    blocks = [m.add(b) for b in (Source("src", 1.0, limit=3, place="a"), Move("far", to="b", speed=2),
                                 Move("near", to="c", speed=5), Sink("sink"))]
    for x, y in zip(blocks, blocks[1:]):
        m.connect(x.out, y.inp)
    return m


def test_distance_and_speed_per_move_and_per_entity():
    st = model().run(until=50).stats
    assert st[("block", "far", "mean_distance")].mean == 10.0
    assert st[("block", "far", "mean_speed")].mean == 2.0
    assert st[("block", "near", "mean_distance")].mean == 5.0
    assert st[("block", "near", "mean_speed")].mean == 5.0
    assert st[("system", "", "mean_distance")].mean == 15.0
    assert ("block", "sink", "mean_distance") not in st and ("block", "src", "mean_distance") not in st


def test_warmup_drops_earlier_walks():
    # walkers start "far" at 1, 2, 3 and "near" at 6, 7, 8; with warmup 2.5 only the third "far" walk counts
    r = model().run(until=50, warmup=2.5)
    st = summarize(r.trace)
    assert st[("block", "far", "mean_distance")].mean == 10.0 and st[("block", "near", "mean_distance")].mean == 5.0
    assert st[("system", "", "mean_distance")].mean == 15.0  # the one root created after warmup


def test_a_walk_of_no_time_has_no_speed():
    m = Model()
    sp = m.space = Space()
    sp.point("a", 0, 0)
    blocks = [m.add(b) for b in (Source("src", 1.0, limit=1, place="a"), Move("stay", to="a"), Sink("sink"))]
    for x, y in zip(blocks, blocks[1:]):
        m.connect(x.out, y.inp)
    st = m.run(until=5).stats
    assert st[("block", "stay", "mean_distance")].mean == 0.0
    assert st[("block", "stay", "mean_speed")].n == 0  # no data, not a number


def test_a_model_with_no_moves_has_no_distance_keys():
    m = Model()
    a, b = m.add(Source("src", 1.0, limit=1)), m.add(Sink("sink"))
    m.connect(a.out, b.inp)
    assert not [k for k in m.run(until=5).stats if "distance" in k[2] or "speed" in k[2]]
