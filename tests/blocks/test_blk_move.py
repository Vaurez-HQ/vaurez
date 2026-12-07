"""Move: a walk through the model's space that takes distance over speed."""
import json
import math

import pytest

from helpers import _At
from vz import Model, dist
from vz.blocks import Delay, Move, Queue, Sink, Source
from vz.core.errors import SimError
from vz.space import Space


def line_model(*moves, source_place="a", paths=True, sink_kw=None, source_kw=None):
    """a (0, 0), b (10, 0), c (10, 10) with paths a-b and b-c; Source at a, the given blocks, a Sink."""
    m = Model(seed=1)
    sp = m.space = Space(speed=2)
    sp.point("a", 0, 0), sp.point("b", 10, 0), sp.point("c", 10, 10)
    if paths:
        sp.path("a", "b"), sp.path("b", "c")
    blocks = [Source("src", 1.0, place=source_place, **{"limit": 1, **(source_kw or {})}), *moves, Sink("sink", **(sink_kw or {}))]
    for b in blocks:
        m.add(b)
    for x, y in zip(blocks, blocks[1:]):
        m.connect(x.out, y.inp)
    return m


def moves(result):
    return [(r["t"], r["entity"], r["block"], json.loads(r["data"])) for r in result.trace.to_pylist() if r["kind"] == "move"]


def times(result, kind, block):
    return [r["t"] for r in result.trace.to_pylist() if r["kind"] == kind and r["block"] == block]


def test_a_walk_takes_length_over_speed():
    r = line_model(Move("walk", to="c")).run(until=50)
    assert moves(r) == [(1.0, 0, "walk", {"from": "a", "to": "c", "paths": ["p1", "p2"], "length": 20.0, "time": 10.0})]
    assert times(r, "destroy", "sink") == [11.0]


def test_to_defaults_to_the_next_blocks_place():
    r = line_model(Move("walk"), Queue("q", place="b")).run(until=50)
    assert moves(r)[0][3]["to"] == "b" and times(r, "enter", "q") == [6.0]


def test_speed_from_a_callable_a_dist_and_the_space():
    slow = line_model(Move("walk", to="b", speed=lambda e, t: 0.5)).run(until=50)
    assert moves(slow)[0][3]["time"] == 20.0
    with_rng = line_model(Move("walk", to="b", speed=lambda e, t, rng: 1 + rng.random())).run(until=50)
    assert 5.0 < moves(with_rng)[0][3]["time"] < 10.0
    drawn = line_model(Move("walk", to="b", speed=dist.uniform(4, 5))).run(until=50)
    assert 2.0 <= moves(drawn)[0][3]["time"] <= 2.5
    assert moves(line_model(Move("walk", to="b")).run(until=50))[0][3]["time"] == 5.0  # the space's speed, 2


def test_to_from_a_callable():
    r = line_model(Move("walk", to=lambda e: "c" if e.id == 0 else "b")).run(until=50)
    assert moves(r)[0][3]["to"] == "c"
    sp_place = line_model(Move("walk", to=lambda e, rng: e._model.space.places["b"])).run(until=50)
    assert moves(sp_place)[0][3]["to"] == "b"


def test_via_straight():
    r = line_model(Move("walk", to="c", via="straight"), paths=False).run(until=50)
    d = moves(r)[0][3]
    assert d["paths"] == [] and d["length"] == pytest.approx(math.hypot(10, 10)) and d["time"] == pytest.approx(math.hypot(10, 10) / 2)


def test_capacity_is_a_corridor():
    r = line_model(Move("walk", to="b", capacity=1), source_kw={"limit": 2}).run(until=50)
    assert [t for t, *_ in moves(r)] == [1.0, 6.0]  # the second waits at the source until the first is through
    assert times(r, "block", "src") == [2.0]


def test_blocked_at_the_destination_is_at_the_destination():
    seen = []
    m = line_model(Move("walk", to="b"), Delay("busy", 100, capacity=1), source_kw={"limit": 2})
    m.add(_At("look", 20, lambda: seen.extend((e.id, e.at, e.block.id) for e in m.blocks["walk"].contents)))
    r = m.run(until=50)
    assert seen == [(1, "b", "walk")]
    assert times(r, "block", "walk") == [7.0]


def test_cut_short_then_walks_on_from_where_it_was():
    m = line_model(Move("walk", to="b"))
    # at t=3.5 the walker is 2.5 time units into a walk of 5: half way along p1
    back = m.add(Move("back", to="a"))
    home = m.add(Sink("home"))
    m.connect(back.out, home.inp)
    m.add(_At("pull", 3.5, lambda: m.blocks["walk"].remove(m.blocks["walk"].contents[0], to=back.inp)))
    r = m.run(until=50)
    assert moves(r)[1] == (3.5, 0, "back", {"from": {"path": "p1", "at": 5.0}, "to": "a", "paths": ["p1"], "length": 5.0, "time": 2.5})
    assert times(r, "destroy", "home") == [6.0]


def test_straight_cut_short_is_a_free_point():
    def build(via):
        m = line_model(Move("walk", to="b", via="straight"))
        back, home = m.add(Move("back", to="a", via=via)), m.add(Sink("home"))
        m.connect(back.out, home.inp)
        m.add(_At("pull", 3.5, lambda: m.blocks["walk"].remove(m.blocks["walk"].contents[0], to=back.inp)))
        return m
    r = build("straight").run(until=50)
    assert moves(r)[1][3] == {"from": {"x": 5.0, "y": 0.0}, "to": "a", "paths": [], "length": 5.0, "time": 2.5}
    with pytest.raises(SimError, match="off the paths"):
        build("paths").run(until=50)


def test_removed_after_arriving_is_at_the_destination():
    m = line_model(Move("walk", to="b"), Delay("busy", 100, capacity=1), source_kw={"limit": 2})
    back, home = m.add(Move("back", to="a")), m.add(Sink("home"))
    m.connect(back.out, home.inp)
    m.add(_At("pull", 20, lambda: m.blocks["walk"].remove(m.blocks["walk"].contents[0], to=back.inp)))
    r = m.run(until=50)
    assert moves(r)[2][3]["from"] == "b"


def test_no_location():
    with pytest.raises(SimError, match=r"walk: .*#0 has no location"):
        line_model(Move("walk", to="b"), source_place=None).run(until=50)


def test_no_route():
    with pytest.raises(SimError, match="walk: .*no route from a to b"):
        line_model(Move("walk", to="b"), paths=False).run(until=50)


def test_to_callable_returns_no_place():
    with pytest.raises(SimError, match="walk: to returned 'lobby', which is not a place"):
        line_model(Move("walk", to=lambda e: "lobby")).run(until=50)
    with pytest.raises(SimError, match="walk: to returned 7"):
        line_model(Move("walk", to=lambda e: 7)).run(until=50)


@pytest.mark.parametrize("speed", [0, -1, math.nan])
def test_bad_speed(speed):
    with pytest.raises(ValueError, match="walk: speed"):
        Move("walk", to="b", speed=speed)
    with pytest.raises(SimError, match="walk"):
        line_model(Move("walk", to="b", speed=lambda e, t: speed)).run(until=50)


def test_zero_length_and_infinite_speed():
    r = line_model(Move("stay", to="a"), Move("flash", to="c", speed=math.inf)).run(until=50)
    assert [(d["length"], d["time"]) for *_, d in moves(r)] == [(0.0, 0.0), (20.0, 0.0)]
    assert times(r, "destroy", "sink") == [1.0]


def test_what_the_model_must_have():
    m = Model()
    src, walk, sink = m.add(Source("src", 1)), m.add(Move("walk", to="b")), m.add(Sink("sink"))
    m.connect(src.out, walk.inp), m.connect(walk.out, sink.inp)
    with pytest.raises(SimError, match="walk: a Move needs a space"):
        m.run(until=5)
    with pytest.raises(SimError, match="walk: has no `to`, and sink, the block after it, has no place"):
        line_model(Move("walk")).run(until=5)
    with pytest.raises(SimError, match="walk: no place 'lobby'"):
        line_model(Move("walk", to="lobby")).run(until=5)
    with pytest.raises(ValueError, match="walk: via must be one of"):
        Move("walk", via="teleport")


def test_params_in_the_header():
    g = line_model(Move("walk", to="b", speed=3, via="straight")).run(until=5).meta["graph"]
    walk = next(b for b in g["blocks"] if b["id"] == "walk")
    assert (walk["type"], walk["to"], walk["speed"], walk["via"]) == ("Move", "b", 3, "straight")
