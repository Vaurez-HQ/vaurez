"""Statecharts in the model file: the same rows as Python, every problem by element and field,
warnings that do not stop a build, and problems() never raising (statecharts, stage 1)."""
import copy
import json

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vz import Agent, Model, branch, final, param, state, statechart, transition, var
from vz.modelfile import ModelFileError, build, describe, problems
from vz.space import Space

DOC = {
    "vz_model": 1, "seed": 4,
    "space": {"places": [{"id": "home", "kind": "point", "x": 0, "y": 0},
                         {"id": "shop", "kind": "point", "x": 30, "y": 40}], "speed": 10},
    "vars": [{"name": "done", "initial": 0}],
    "events": [{"name": "ring", "trigger": "cyclic", "first": 1, "every": 4, "action": "self.send('ring', self.people)"}],
    "populations": [{"name": "people", "agent": "Person", "size": 3, "init": {"at": "home"}}],
    "statecharts": [{"name": "phase", "initial": "Calm", "x": 10, "y": 10,
                     "states": [{"name": "Calm"}, {"name": "Busy"}],
                     "transitions": [{"from": "Calm", "to": "Busy", "trigger": "condition",
                                      "condition": {"code": "self.done >= 2"}}]}],
    "agents": [{
        "name": "Person",
        "params": [{"name": "patience", "default": 2.5}],
        "vars": [{"name": "rings", "initial": 0}],
        "statecharts": [{
            "name": "life", "initial": "Home",
            "states": [
                {"name": "Home", "x": 40, "y": 60, "w": 140, "h": 50, "fill": "#8ab4f8"},
                {"name": "Out", "initial": "Walking", "on_enter": "self.move_to('shop')"},
                {"name": "Walking", "parent": "Out"},
                {"name": "Shopping", "parent": "Out", "on_exit": "self.main.done += 1"},
                {"name": "Pick", "kind": "branch"},
                {"name": "Again"},
                {"name": "Gone", "kind": "final", "on_enter": "self.population.remove(self)"},
            ],
            "transitions": [
                {"name": "called", "from": "Home", "to": "Out", "trigger": "message",
                 "message": {"code": "msg == 'ring' and self.rings >= 1"}},
                {"name": "count", "from": "Home", "to": "Home", "trigger": "message", "message": "ring",
                 "internal": True, "action": "self.rings += 1"},
                {"name": "there", "from": "Walking", "to": "Shopping", "trigger": "arrival"},
                {"name": "paid", "from": "Shopping", "to": "Pick", "trigger": "timeout",
                 "timeout": {"code": "self.patience"}},
                {"from": "Pick", "to": "Again", "condition": {"code": "self.id == 0"}},
                {"from": "Pick", "to": "Gone", "default": True},
                {"from": "Again", "to": "Home", "trigger": "rate", "rate": 0.5, "guard": {"code": "self.now > 0"},
                 "action": ["self.jump_to('home')", "self.rings = 0"]},
            ]}],
    }],
}


class Person(Agent):
    patience = param(2.5)
    rings = var(0)
    life = statechart(initial="Home", states=[
        state("Home"), state("Out", initial="Walking", on_enter=lambda self: self.move_to("shop")),
        state("Walking", parent="Out"),
        state("Shopping", parent="Out", on_exit=lambda self: setattr(self.main, "done", self.main.done + 1)),
        branch("Pick"), state("Again"), final("Gone", on_enter=lambda self: self.population.remove(self)),
    ], transitions=[
        transition("Home", "Out", message=lambda self, msg: msg == "ring" and self.rings >= 1, name="called"),
        transition("Home", "Home", message="ring", internal=True, action=lambda self: setattr(self, "rings", self.rings + 1),
                   name="count"),
        transition("Walking", "Shopping", arrival=True, name="there"),
        transition("Shopping", "Pick", timeout=lambda self: self.patience, name="paid"),
        transition("Pick", "Again", condition=lambda self: self.id == 0),
        transition("Pick", "Gone", default=True),
        transition("Again", "Home", rate=0.5, guard=lambda self: self.now > 0,
                   action=lambda self: (self.jump_to("home"), setattr(self, "rings", 0))),
    ])


def python_model():
    m = Model(seed=4)
    sp = m.space = Space(speed=10)
    sp.point("home", 0, 0)
    sp.point("shop", 30, 40)
    m.var("done", 0)
    m.event("ring", lambda main: main.send("ring", main.people), every=4, first=1)
    m.population("people", Person, size=3, init={"at": "home"})
    m.statechart("phase", initial="Calm", states=[state("Calm"), state("Busy")],
                 transitions=[transition("Calm", "Busy", condition=lambda main: main.done >= 2)])
    return m


def rows(m):
    return m.run(until=40, replications=2).trace.to_pylist()


def test_the_file_gives_the_rows_python_gives():
    assert problems(DOC) == []
    got = rows(build(DOC))
    assert got == rows(python_model())
    kinds = {r["kind"] for r in got}
    assert {"attr", "custom", "destroy", "move", "var"} <= kinds


def doc_with(change):
    d = copy.deepcopy(DOC)
    change(d)
    return d


def chart(d):
    return d["agents"][0]["statecharts"][0]


def where(found):
    return {(p["where"], p["message"]) for p in found}


@pytest.mark.parametrize("change,want", [
    (lambda d: chart(d)["transitions"][2].update(to="Nowhere"),
     ("agents.Person.statecharts.life.transitions.there.to", "no state 'Nowhere'")),
    (lambda d: chart(d).pop("initial"), ("agents.Person.statecharts.life.initial", "no initial state")),
    (lambda d: chart(d).update(initial="Pick"), ("agents.Person.statecharts.life.initial", "'Pick' is a branch")),
    (lambda d: chart(d)["transitions"][3].update(rate=1.0),
     ("agents.Person.statecharts.life.transitions.paid", "two triggers: timeout and rate; give one")),
    (lambda d: chart(d)["transitions"][4].update(trigger="timeout", timeout=1),
     ("agents.Person.statecharts.life.transitions[4]",
      "a transition out of branch Pick takes no trigger, only a condition or default")),
    (lambda d: chart(d)["transitions"].append({"from": "Gone", "to": "Home", "trigger": "timeout", "timeout": 1}),
     ("agents.Person.statecharts.life.transitions[7].from", "no transition leaves final state Gone")),
    (lambda d: chart(d).update(name="rings"),
     ("agents.Person.statecharts.rings", "duplicate name 'rings' in agent type Person")),
    (lambda d: d["statecharts"][0].update(name="done"),
     ("statecharts.done", "duplicate name 'done'; names are unique across main's elements, blocks, and pools")),
    (lambda d: chart(d)["states"][1].update(initial="Gone"),
     ("agents.Person.statecharts.life.states.Out.initial", "'Gone' is not a child of Out")),
    (lambda d: chart(d)["states"][2].update(parent="Pick"),
     ("agents.Person.statecharts.life.states.Walking.parent", "Pick is a branch; a parent must be a state")),
    (lambda d: chart(d)["transitions"][1].update(to="Out"),
     ("agents.Person.statecharts.life.transitions.count", "an internal transition goes from a state to itself")),
    (lambda d: chart(d)["transitions"][5].update(default=False, condition={"code": "True"}) or
     chart(d)["transitions"][4].update(condition=None),
     ("agents.Person.statecharts.life.transitions[4].condition", 'must be {"code": "<python expression>"}')),
    (lambda d: chart(d)["transitions"][0].update(trigger="when"),
     ("agents.Person.statecharts.life.transitions.called.trigger",
      "must be one of timeout, rate, condition, message, arrival")),
    (lambda d: chart(d)["transitions"][3].update(timeout=-1),
     ("agents.Person.statecharts.life.transitions.paid.timeout", 'must be a number >= 0 or {"code": "<python expression>"}')),
    (lambda d: d["statecharts"][0]["transitions"].append({"from": "Calm", "to": "Busy", "trigger": "arrival"}),
     ("statecharts.phase.transitions[1].trigger", "main does not move, so it has no arrival trigger")),
    (lambda d: chart(d)["states"].append({"name": "Home"}),
     ("agents.Person.statecharts.life.states.Home", "two states named 'Home'")),
    (lambda d: chart(d)["states"][0].update(kind="box"),
     ("agents.Person.statecharts.life.states.Home.kind", "must be one of state, branch, final")),
    (lambda d: chart(d)["states"][0].update(colour="red"),
     ("agents.Person.statecharts.life.states.Home.colour",
      "unknown key for a state; allowed: name, kind, parent, initial, on_enter, on_exit, x, y, w, h, fill")),
])
def test_problems_name_the_chart_and_the_field(change, want):
    assert want in where(problems(doc_with(change)))


def test_an_unreachable_state_is_a_warning_that_does_not_stop_the_build():
    d = doc_with(lambda d: chart(d)["states"].append({"name": "Lost"}))
    found = problems(d)
    assert found == [{"where": "agents.Person.statecharts.life.states.Lost",
                      "message": "unreachable: no transition leads to it", "warning": True}]
    assert rows(build(d)) == rows(build(DOC))


def test_a_failing_entry_action_names_the_agent_and_the_state():
    d = doc_with(lambda d: chart(d)["states"][5].update(on_enter="1 / 0"))
    with pytest.raises(ZeroDivisionError) as ex:
        build(d).run(until=40)
    assert "agent type 'Person' (Person#0), statechart life, state Again on_enter at t=" in "".join(ex.value.__notes__)


def test_a_syntax_error_in_a_condition_names_the_transition():
    d = doc_with(lambda d: chart(d)["transitions"][4].update(condition={"code": "self.id =="}))
    with pytest.raises(ModelFileError, match=r"agents.Person.statecharts.life.transitions\[4\].condition: SyntaxError"):
        build(d)


def test_describe_lists_the_statechart_fields():
    d = describe()["statecharts"]
    assert d["kinds"] == ["state", "branch", "final"]
    assert d["triggers"] == ["timeout", "rate", "condition", "message", "arrival"]
    assert "fill" in d["state"] and "guard" in d["transition"]


json_values = st.recursive(st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=5),
                           lambda c: st.lists(c, max_size=3) | st.dictionaries(st.text(max_size=5), c, max_size=3),
                           max_leaves=8)
spots = st.sampled_from([
    lambda d, v: chart(d).update(states=v), lambda d, v: chart(d).update(transitions=v),
    lambda d, v: chart(d).update(initial=v), lambda d, v: chart(d)["states"][2].update(parent=v),
    lambda d, v: chart(d)["states"][1].update(initial=v), lambda d, v: chart(d)["states"].append(v),
    lambda d, v: chart(d)["transitions"].append(v), lambda d, v: chart(d)["transitions"][0].update(**{"from": v}),
    lambda d, v: chart(d)["transitions"][0].update(to=v), lambda d, v: chart(d)["transitions"][0].update(trigger=v),
    lambda d, v: chart(d)["transitions"][0].update(message=v), lambda d, v: chart(d)["transitions"][3].update(timeout=v),
    lambda d, v: chart(d)["transitions"][4].update(condition=v), lambda d, v: chart(d)["transitions"][4].update(default=v),
    lambda d, v: chart(d)["states"][0].update(kind=v), lambda d, v: chart(d)["states"][0].update(name=v),
    lambda d, v: d["agents"][0].update(statecharts=v), lambda d, v: d.update(statecharts=v),
    lambda d, v: chart(d).update(name=v), lambda d, v: chart(d)["transitions"][1].update(internal=v),
])


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(spot=spots, value=json_values)
def test_problems_never_raises_on_any_json_value(spot, value):
    d = copy.deepcopy(DOC)
    spot(d, value)
    found = problems(json.loads(json.dumps(d)))
    assert all(set(p) <= {"where", "message", "warning"} for p in found)


def test_on_message_in_the_file_takes_msg_and_sender():
    from vz.modelfile import ELEMENTS
    doc = {"vz_model": 1, "seed": 1,
           "events": [{"name": "hi", "trigger": "once", "at": 1, "action": "self.send('hi', self.people)"}],
           "populations": [{"name": "people", "agent": "P", "size": 2}],
           "agents": [{"name": "P", "vars": [{"name": "heard", "initial": ""}],
                       "on_message": "self.heard = f'{msg} from {sender!r}'"}]}
    assert problems(doc) == [] and "on_message" in ELEMENTS["agent"]
    rows = build(doc).run(until=2).trace.to_pylist()
    assert [r["data"] for r in rows if r["kind"] == "attr"] == ['{"heard": "hi from main"}'] * 2
    bad = copy.deepcopy(doc)
    bad["agents"][0]["on_message"] = 3
    assert {"where": "agents.P.on_message", "message": "must be Python: a string, or a list of lines"} in problems(bad)
