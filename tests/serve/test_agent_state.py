"""The replay state of agents: populations, places and points, walks with no block (agent layer, stage 2)."""
import copy
import json

from vz import Agent, Model, var
from vz.serve.series import agent_history, series
from vz.serve.state import Index, apply, new_state
from vz.space import Space


class Bot(Agent):
    n = var(0)

    def on_startup(self):
        self.move_to("b")

    def on_arrival(self):
        self.n += 1
        if self.n == 1:
            self.move_to((9.0, 9.0))
        else:
            self.main.bots.remove(self)


def model():
    m = Model(seed=1)
    sp = m.space = Space(speed=1.0)
    sp.point("a", 0, 0)
    sp.point("b", 3, 4)
    m.population("bots", Bot)
    m.event("make", lambda main: main.bots.add(at="a"), at=1.0)
    m.event("make2", lambda main: main.bots.add(at=(1.0, 1.0)), at=2.0)
    return m


def state_at(table, t):
    idx = Index(table, 0)
    snap, rest = idx.state_at(t)
    s = copy.deepcopy(snap)
    for r in rest:
        apply(s, r)
    return s


def test_agents_are_tracked_by_population_and_kept_out_of_where():
    table = model().run(until=30).trace
    s = state_at(table, 2.5)
    assert s["agents"] == {"0": "bots", "1": "bots"}
    assert s["where"] == {}
    assert state_at(table, 30)["agents"] == {}


def test_an_agent_stands_at_a_place_or_a_point_and_walks_with_no_block():
    table = model().run(until=30).trace
    f = state_at(table, 1.0)["floor"]
    assert f["ent"]["0"][4] == "bots" and f["walk"]["0"][3] == "b" and f["walk"]["0"][5] is None
    assert f["at"]["0"] == "b"  # its slot is taken as the walk starts, as for a Move block
    f = state_at(table, 2.0)["floor"]
    assert f["walk"]["1"][2] == {"x": 1.0, "y": 1.0} and f["at"]["1"] == "b" and "1" not in f["pos"]
    f = state_at(table, 6.5)["floor"]  # agent 0 reached b at 6, now walks to the point (9, 9)
    assert "0" not in f["at"] and f["pos"]["0"] == {"x": 9.0, "y": 9.0}
    f = state_at(table, 30)["floor"]
    assert f["ent"] == {} and f["walk"] == {} and f["pos"] == {} and f["at"] == {}


def test_a_trace_without_populations_has_no_agent_parts(hospital):
    s = new_state(json.loads(hospital.schema.metadata[b"vz"]))
    assert "agents" not in s and "pos" not in s.get("floor", {})


def test_series_has_the_size_of_each_population():
    table = model().run(until=30).trace
    s = series(table, 0, 0, 30, 31)
    assert s["populations"]["bots"][:4] == [0, 1, 2, 2]
    assert s["populations"]["bots"][-1] == 0


def test_agent_history_gives_type_population_values_changes_and_times():
    table = model().run(until=30).trace
    h = agent_history(table, 0, 0)
    assert h == {"type": "Bot", "population": "bots", "created": 1.0, "removed": h["removed"], "attrs": {"n": 0},
                 "changes": [[6.0, "n", 1], [h["changes"][1][0], "n", 2]], "walks": 2}
    assert h["removed"] == h["changes"][1][0]
    assert agent_history(table, 0, 99) is None
