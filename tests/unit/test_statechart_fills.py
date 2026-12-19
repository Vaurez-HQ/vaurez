"""A state's fill reaches the trace header, for the replay (statecharts, stage 2)."""
import pytest

from vz import Agent, Model, final, state, statechart, transition
from vz.modelfile import load


def header(*charts):
    attrs = {f"c{i}": c for i, c in enumerate(charts)}
    m = Model()
    m.population("pop", type("T", (Agent,), attrs), size=1)
    return m.run(until=1).meta["graph"]


def test_every_chart_with_a_fill_gives_each_leaf_its_fill_or_its_nearest_ancestors_in_declaration_order():
    plain = statechart(initial="X", states=[state("X")])
    filled = statechart(initial="A", states=[
        state("A", fill="#111111"), state("B", initial="B1", fill="#222222"), state("B1", parent="B"),
        state("B2", parent="B", fill="#333333"), state("C"), final("F", fill="#444444")],
        transitions=[transition("A", "B", timeout=1.0)])
    second = statechart(initial="P", states=[state("P", fill="#555555")])
    g = header(plain, filled, second)
    assert g["statechart_fills"] == {"T": [
        {"chart": "c1", "fills": {"A": "#111111", "B1": "#222222", "B2": "#333333", "F": "#444444"}},
        {"chart": "c2", "fills": {"P": "#555555"}}]}


def test_no_fill_no_key():
    assert "statechart_fills" not in header(statechart(initial="X", states=[state("X")]))


def test_a_fill_is_a_string():
    with pytest.raises(ValueError, match="state A: fill must be a colour string"):
        statechart(initial="A", states=[state("A", fill=3)])


def test_the_file_passes_its_fills_and_the_rows_stay_as_they_were():
    g = load("examples/dogfood/bass.vz.json").run(until=1).meta["graph"]
    assert g["statechart_fills"] == {"Person": [{"chart": "adoption", "fills": {"Potential": "#8ab4f8", "Adopter": "#f28b82"}}]}


def test_a_population_name_is_a_python_identifier_so_population_dot_chart_splits_safely():
    from vz.modelfile import problems
    doc = {"vz_model": 1, "populations": [{"name": "a.b", "agent": "T"}], "agents": [{"name": "T"}]}
    assert any(p["where"] == "populations[0].name" for p in problems(doc))
    with pytest.raises(ValueError, match="population name must be a Python identifier"):
        Model().population("a.b", type("T", (Agent,), {}))
