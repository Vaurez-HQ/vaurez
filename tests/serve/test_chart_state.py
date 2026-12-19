"""The replay state of statecharts: per population and chart, the count in each leaf state, and
each agent's leaf (statecharts, stage 2)."""
import copy
import json

from vz import Agent, Model, final, state, statechart, transition
from vz.serve.state import Index, apply, new_state


class Cell(Agent):
    sc = statechart(initial="A", states=[state("A"), state("B", initial="B1"), state("B1", parent="B"),
                                         final("Gone", on_enter=lambda self: self.population.remove(self))],
                    transitions=[transition("A", "B", timeout=1.0), transition("B", "Gone", timeout=2.0)])


def table():
    m = Model()
    m.population("cells", Cell, size=2)
    m.event("more", lambda main: main.cells.add(), at=1.5)
    return m.run(until=10).trace


def state_at(tbl, t):
    snap, rest = Index(tbl, 0).state_at(t)
    s = copy.deepcopy(snap)
    for r in rest:
        apply(s, r)
    return s


def test_counts_by_leaf_and_each_agents_leaf_over_time():
    tbl = table()
    s = state_at(tbl, 0)
    assert s["charts"] == {"cells": {"sc": {"A": 2, "B1": 0, "Gone": 0}}}
    assert s["chart_of"] == {"0": {"sc": "A"}, "1": {"sc": "A"}}
    s = state_at(tbl, 1.5)
    assert s["charts"]["cells"]["sc"] == {"A": 1, "B1": 2, "Gone": 0}
    s = state_at(tbl, 3.0)  # 0 and 1 reached Gone and were removed; 2 is in B1
    assert s["charts"]["cells"]["sc"] == {"A": 0, "B1": 1, "Gone": 0}
    assert s["chart_of"] == {"2": {"sc": "B1"}}


def test_a_trace_without_statecharts_has_no_chart_parts(hospital):
    s = new_state(json.loads(hospital.schema.metadata[b"vz"]))
    assert "charts" not in s and "chart_of" not in s


def test_state_levels_and_the_series_count_each_leaf_over_time():
    from vz.serve.series import series
    from vz.stats import state_levels
    tbl = table()
    lv = state_levels(tbl, "cells", "sc")
    assert lv["A"] == [(0.0, 0), (0.0, 1), (0.0, 2), (1.0, 1), (1.0, 0), (1.5, 1), (2.5, 0)]
    assert lv["Gone"] == [(0.0, 0), (3.0, 1), (3.0, 0), (3.0, 1), (3.0, 0), (4.5, 1), (4.5, 0)]
    s = series(tbl, 0, 0, 10, 11)
    assert s["states"]["cells"]["sc"]["B1"] == [0, 2, 2, 1, 1, 0, 0, 0, 0, 0, 0]
    assert set(s["states"]["cells"]["sc"]) == {"A", "B1", "Gone"}


def test_agent_history_gives_each_charts_states_apart_from_the_values():
    from vz.serve.series import agent_history
    h = agent_history(table(), 0, 2)
    assert h["charts"] == {"sc": [[1.5, "A"], [2.5, "B1"], [4.5, "Gone"]]}
    assert "sc" not in h["attrs"] and all(name != "sc" for _, name, _ in h["changes"])
