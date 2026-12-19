"""Agents moving in space: move_to, on_arrival, jump_to, stop (agent layer, stage 1)."""
import json

import pytest

from helpers import rows
from vz import Agent, Model, SimError, param, var
from vz.space import Space


def floor():
    sp = Space(speed=2.0)
    sp.point("a", 0, 0)
    sp.point("b", 6, 8)  # 10 from a
    sp.point("c", 6, 0)
    sp.path("a", "c", id="ac")
    sp.path("c", "b", id="cb")
    return sp


class Walker(Agent):
    speed = param(5.0)
    arrived = var(0)

    def on_arrival(self):
        self.arrived += 1
        self.main.log.append((self.id, self.now, self.at))


def model(cls=Walker, space=True):
    m = Model()
    if space:
        m.space = floor()
    m.var("log", [], traced=False)
    m.population("ws", cls)
    return m


def moves(r):
    return [(t, e, b, json.loads(d)) for t, k, e, b, p, d in rows(r, ("move",))]


def test_move_to_a_place_takes_length_over_the_agents_speed_and_runs_on_arrival():
    m = model()
    m.event("go", lambda main: main.ws.add(at="a").move_to("b"), at=1.0)
    r = m.run(until=10)
    assert moves(r) == [(1.0, 0, None, {"from": "a", "to": "b", "paths": [], "length": 10.0, "time": 2.0})]
    assert m.main.log == [(0, 3.0, "b")]


def test_speed_argument_wins_then_the_space_speed_without_a_speed_param():
    class Plain(Agent):
        def on_arrival(self):
            self.main.log.append(self.now)
    m = model(Plain)

    def go(main):
        main.ws.add(at="a").move_to("b")
        main.ws.add(at="a").move_to("b", speed=10)

    m.event("go", go, at=0)
    m.run(until=10)
    assert sorted(m.main.log) == [1.0, 5.0]


def test_via_paths_walks_the_route_and_a_point_is_reached_straight():
    m = model()

    def go(main):
        main.ws.add(at="a").move_to("b", via="paths")
        main.ws.add(at=(1, 1)).move_to((4, 5))

    m.event("go", go, at=0)
    r = m.run(until=10)
    assert [d for *_, d in moves(r)] == [
        {"from": "a", "to": "b", "paths": ["ac", "cb"], "length": 14.0, "time": 2.8},
        {"from": {"x": 1.0, "y": 1.0}, "to": {"x": 4.0, "y": 5.0}, "paths": [], "length": 5.0, "time": 1.0}]
    assert m.main.log == [(1, 1.0, ("xy", 4.0, 5.0)), (0, 2.8, "b")]


def test_a_new_move_during_a_walk_replaces_it_from_the_point_reached():
    m = model()

    def go(main):
        w = main.ws.add(at="a")
        w.move_to("b")  # 10 long, 2 time units
        main.after(1.0, w.move_to, "c")

    m.event("go", go, at=0)
    r = m.run(until=10)
    second = moves(r)[1]
    assert second[0] == 1.0 and second[3]["from"] == {"x": 3.0, "y": 4.0} and second[3]["to"] == "c"
    assert m.main.log == [(0, 2.0, "c")]  # one arrival: the first walk never ended


def test_jump_to_takes_no_time_and_does_not_arrive():
    m = model()

    def go(main):
        w = main.ws.add(at="a")
        w.jump_to("b")
        main.log.append(w.at)

    m.event("go", go, at=0)
    r = m.run(until=1)
    assert [d for *_, d in moves(r)] == [{"from": "a", "to": "b", "paths": [], "length": 10.0, "time": 0.0}]
    assert m.main.log == ["b"]


def test_stop_stays_at_the_point_reached_and_says_so_in_a_move_row():
    m = model()
    seen = []

    def go(main):
        w = main.ws.add(at="a")
        w.move_to("b")
        seen.append(w.moving)
        main.after(0.5, lambda: (w.stop(), seen.append((w.moving, w.at))))

    m.event("go", go, at=0)
    r = m.run(until=10)
    assert seen == [True, (False, ("xy", 1.5, 2.0))]
    assert moves(r)[1][3] == {"from": {"x": 1.5, "y": 2.0}, "to": {"x": 1.5, "y": 2.0}, "paths": [], "length": 0.0,
                             "time": 0.0}
    assert m.main.log == []


def test_removal_mid_walk_cancels_the_arrival():
    m = model()

    def go(main):
        w = main.ws.add(at="a")
        w.move_to("b")
        main.after(1.0, main.ws.remove, w)

    m.event("go", go, at=0)
    m.run(until=10)
    assert m.main.log == []


def test_moving_needs_a_space_and_a_location():
    m = model(space=False)
    m.event("go", lambda main: main.ws.add().move_to("b"), at=0)
    with pytest.raises(SimError, match="Walker: move_to needs a space"):
        m.run(until=1)
    m = model()
    m.event("go", lambda main: main.ws.add().move_to("b"), at=0)
    with pytest.raises(SimError, match="Walker#0 has no location to walk from"):
        m.run(until=1)
    m = model()
    m.event("go", lambda main: main.ws.add(at="a").move_to((1, 2), via="paths"), at=0)
    with pytest.raises(SimError, match="via paths goes to a place"):
        m.run(until=1)


def test_on_arrival_may_walk_on_and_remove_itself():
    class Leg(Agent):
        legs = var(["c", "b"], traced=False)

        def on_startup(self):
            self.move_to(self.legs.pop(0))

        def on_arrival(self):
            if self.legs:
                self.move_to(self.legs.pop(0))
            else:
                self.main.ws.remove(self)
    m = model(Leg)
    m.event("go", lambda main: main.ws.add(at="a"), at=0)
    r = m.run(until=20)
    assert [(t, d["to"]) for t, e, b, d in moves(r)] == [(0.0, "c"), (3.0, "b")]
    assert [t for t, *_ in rows(r, ("destroy",))] == [7.0]


def test_agent_walks_add_no_block_stats():
    from vz.stats import per_rep
    m = model()
    m.event("go", lambda main: main.ws.add(at="a").move_to("b"), at=0)
    keys = per_rep(m.run(until=10).trace)[0]
    assert not [k for k in keys if k[1] is None or k[2] in ("mean_distance", "mean_speed")]
