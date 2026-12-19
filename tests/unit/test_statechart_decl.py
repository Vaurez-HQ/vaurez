"""Statechart declarations: what is refused when a chart is declared (statecharts, stage 1)."""
import pytest

import vz
from vz import branch, final, state, statechart, transition


def chart(states, transitions=(), initial="A"):
    return statechart(initial=initial, states=states, transitions=list(transitions), name="sc")


def refused(match, states, transitions=(), initial="A"):
    with pytest.raises(ValueError, match=match):
        chart(states, transitions, initial)


def test_exported_from_vz():
    assert {"statechart", "state", "transition", "branch", "final"} <= set(vz.__all__)


def test_a_good_chart_knows_its_leaves_and_first_leaf():
    c = chart([state("A"), state("B", initial="B1"), state("B1", parent="B"), state("B2", parent="B"), final("F")],
              [transition("A", "B", timeout=1), transition("B", "F", rate=2.0), transition("B1", "B2", message="go")])
    assert c.leaves == ["A", "B1", "B2", "F"]
    assert c.first_leaf == "A"
    assert chart([state("B", initial="B1"), state("B1", parent="B")], initial="B").first_leaf == "B1"


def test_unknown_state_in_initial_parent_or_transition():
    refused("initial 'X' is not a state", [state("A")], initial="X")
    refused("no initial", [state("A")], initial=None)
    refused("parent 'P' is not a state", [state("A", parent="P")])
    refused("transition A->X: no state 'X'", [state("A")], [transition("A", "X", timeout=1)])


def test_names_are_unique_and_states_are_declared_with_the_helpers():
    refused("two states named 'A'", [state("A"), state("A")])
    refused("must be a non-empty string", [state("")])
    refused("states must be made with", [{"name": "A"}])


def test_exactly_one_trigger():
    refused("two triggers", [state("A"), state("B")], [transition("A", "B", timeout=1, rate=2)])
    refused("needs a trigger", [state("A"), state("B")], [transition("A", "B")])


def test_numbers_are_checked():
    refused("timeout must be", [state("A"), state("B")], [transition("A", "B", timeout=-1)])
    refused("rate must be", [state("A"), state("B")], [transition("A", "B", rate="x")])
    refused("condition must be a callable", [state("A"), state("B")], [transition("A", "B", condition=True)])


def test_branch_rules():
    ok = chart([state("A"), branch("Y"), state("B"), state("C")],
               [transition("A", "Y", timeout=1), transition("Y", "B", condition=lambda s: True),
                transition("Y", "C", default=True)])
    assert "Y" not in ok.leaves
    refused("a transition out of branch Y takes no trigger", [state("A"), branch("Y"), state("B")],
            [transition("A", "Y", timeout=1), transition("Y", "B", timeout=1)])
    refused("needs a condition or default", [state("A"), branch("Y"), state("B")],
            [transition("A", "Y", timeout=1), transition("Y", "B")])
    refused("default must be the last", [state("A"), branch("Y"), state("B"), state("C")],
            [transition("A", "Y", timeout=1), transition("Y", "B", default=True),
             transition("Y", "C", condition=lambda s: True)])
    refused("branch Y has no transition out", [state("A"), branch("Y")], [transition("A", "Y", timeout=1)])
    refused("default only goes out of a branch", [state("A"), state("B")], [transition("A", "B", default=True)])
    refused("initial 'Y' is a branch", [branch("Y"), state("B")], [transition("Y", "B", default=True)], initial="Y")


def test_final_and_internal_and_composite_rules():
    refused("no transition leaves final state F", [state("A"), final("F")], [transition("F", "A", timeout=1)])
    refused("internal transition A->B: source and target must be the same", [state("A"), state("B")],
            [transition("A", "B", timeout=1, internal=True)])
    refused("composite state B needs an initial", [state("A"), state("B"), state("B1", parent="B")])
    refused("initial 'Z' of B is not a child of B", [state("A"), state("B", initial="Z"), state("B1", parent="B"),
                                                      state("Z")])
    refused("state A has no children", [state("A", initial="A")])
    refused("parent of A must be a state", [state("A", parent="Y"), branch("Y")])
    refused("parent loop", [state("A", parent="B", initial="B"), state("B", parent="A", initial="A")])


def test_a_chart_named_apart_from_its_attribute_is_refused():
    with pytest.raises(TypeError, match="statechart 's' is assigned to 'sir'"):
        class P(vz.Agent):
            sir = statechart(initial="A", states=[state("A")], name="s")
    shared = statechart(initial="A", states=[state("A")])

    class Q(vz.Agent):
        one = shared

    with pytest.raises(TypeError, match="statechart 'one' is assigned to 'two'"):
        class R(vz.Agent):
            two = shared
