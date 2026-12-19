"""Agents, populations, and Main's elements in a model file (agent layer, stage 1)."""
import copy

import pytest
from mf import rows
from vz import Agent, Model, event, param, var
from vz.modelfile import ModelFileError, build, describe, problems
from vz.space import Space

DOC = {
    "vz_model": 1,
    "name": "shuttle",
    "seed": 5,
    "space": {"places": [{"id": "home", "kind": "point", "x": 0, "y": 0},
                         {"id": "shop", "kind": "point", "x": 30, "y": 40}],
              "origin": [100, 50], "scale": 4},
    "params": [{"name": "rate", "default": 0.5, "x": 10, "y": 10}],
    "vars": [{"name": "trips", "initial": 0}, {"name": "log", "initial": [], "traced": False}],
    "functions": [{"name": "spawn", "args": "where", "body": ["self.log.append(where)", "return self.people.add(at=where)"]}],
    "events": [{"name": "arrive", "trigger": "rate", "rate": {"code": "self.rate"}, "action": "self.spawn('home')"},
               {"name": "count", "trigger": "cyclic", "first": 1, "every": 5, "action": "self.emit({'n': len(self.people)})"}],
    "populations": [{"name": "people", "agent": "Person", "size": 2, "init": {"speed": {"code": "lambda i: 5 + i"}, "at": "home"}}],
    "agents": [{
        "name": "Person",
        "params": [{"name": "speed", "default": 10}],
        "vars": [{"name": "legs", "initial": 0}, {"name": "seen", "initial": [], "traced": False}],
        "functions": [{"name": "go", "args": "to", "body": "self.legs += 1\nself.move_to(to)"}],
        "events": [{"name": "nap", "trigger": "once", "at": 2, "action": "self.seen.append(self.now)"}],
        "on_startup": "self.go('shop')",
        "on_arrival": ["if self.at == 'shop':", "    self.go('home')", "else:", "    self.main.trips += 1",
                       "    self.main.people.remove(self)"],
    }],
}


class Person(Agent):
    speed = param(10)
    legs = var(0)
    seen = var([], traced=False)
    nap = event(lambda self: self.seen.append(self.now), at=2)

    def go(self, to):
        self.legs += 1
        self.move_to(to)

    def on_startup(self):
        self.go("shop")

    def on_arrival(self):
        if self.at == "shop":
            self.go("home")
        else:
            self.main.trips += 1
            self.main.people.remove(self)


def python_twin():
    m = Model(seed=5)
    sp = m.space = Space()
    sp.point("home", 0, 0)
    sp.point("shop", 30, 40)
    m.param("rate", 0.5)
    m.var("trips", 0)
    m.var("log", [], traced=False)

    def spawn(main, where):
        main.log.append(where)
        return main.people.add(at=where)

    m.function(spawn)
    m.event("arrive", lambda main: main.spawn("home"), rate=lambda main: main.rate)
    m.event("count", lambda main: main.emit({"n": len(main.people)}), every=5, first=1)
    m.population("people", Person, size=2, init={"speed": lambda i: 5 + i, "at": "home"})
    return m


def test_the_file_and_the_python_give_the_same_rows():
    got, want = rows(build(DOC), 200), rows(python_twin(), 200)
    assert got == want
    assert sum(r["kind"] == "destroy" for r in got) > 50


def test_a_good_document_has_no_problems_and_builds_main():
    assert problems(DOC) == []
    m = build(DOC)
    assert set(m.params) == {"rate"} and set(m.untraced) == {"log"} and set(m.populations) == {"people"}
    assert m.populations["people"].agent.__name__ == "Person"


def doc_with(change):
    d = copy.deepcopy(DOC)
    change(d)
    return d


def where(change):
    return {p["where"] for p in problems(doc_with(change))}


@pytest.mark.parametrize("change, want", [
    (lambda d: d["params"].append({"name": "rate", "default": 1}), {"params.rate"}),
    (lambda d: d["params"].append({"name": "trips", "default": 1}), {"vars.trips"}),
    (lambda d: d["params"].append({"name": "now", "default": 1}), {"params.now.name"}),
    (lambda d: d["params"][0].update(colour=1), {"params.rate.colour"}),
    (lambda d: d["vars"].append({"name": "v", "initial": "x"}), {"vars.v.initial"}),
    (lambda d: d["events"][0].update(every=1), {"events.arrive.every"}),
    (lambda d: d["events"][0].pop("rate"), {"events.arrive.rate"}),
    (lambda d: d["events"][1].update(every=0), {"events.count.every"}),
    (lambda d: d["events"][1].update(trigger="sometimes"), {"events.count.trigger"}),
    (lambda d: d["functions"][0].update(args="a b"), {"functions.spawn.args"}),
    (lambda d: d["populations"][0].update(agent="Nobody"), {"populations.people.agent"}),
    (lambda d: d["populations"][0]["init"].update(colour=1), {"populations.people.init.colour"}),
    (lambda d: d["agents"][0]["params"].append({"name": "at", "default": 1}), {"agents.Person.params.at.name"}),
    (lambda d: d["agents"][0]["functions"].append({"name": "move_to", "body": ""}), {"agents.Person.functions.move_to.name"}),
    (lambda d: d["agents"][0].update(on_lunch="x"), {"agents.Person.on_lunch"}),
    (lambda d: d.update(entities=[{"name": "Person"}]), {"agents.Person", "populations.people.agent"}),
    (lambda d: d["space"].update(origin=[1]), {"space.origin"}),
])
def test_problems_name_the_element_and_field(change, want):
    assert where(change) == want


def test_a_population_of_an_entity_type_is_refused_by_name():
    d = doc_with(lambda d: (d.update(entities=[{"name": "Box"}]), d["populations"][0].update(agent="Box", init={})))
    assert [p["message"] for p in problems(d) if p["where"] == "populations.people.agent"] == [
        "'Box' is an entity type; a population holds an agent type"]


def test_a_syntax_error_in_a_body_names_the_element_and_line():
    d = doc_with(lambda d: d["agents"][0].update(on_arrival=["x = 1", "if :"]))
    with pytest.raises(ModelFileError) as info:
        build(d)
    assert info.value.problems == [{"where": "agents.Person.on_arrival", "message": "SyntaxError: invalid syntax (line 2)"}]


def test_a_failing_file_event_names_main_and_the_event():
    d = doc_with(lambda d: d["events"][1].update(action="1 / 0"))
    with pytest.raises(ZeroDivisionError) as info:
        build(d).run(until=10)
    assert info.value.__notes__[-1] == "vz: raised in main, event count at t=1 (replication 0)"


def test_describe_lists_the_elements():
    elements = describe()["elements"]
    assert set(elements) == {"param", "var", "function", "event", "population", "agent"}
    assert {"name": "trigger", "kind": "choice", "options": ["once", "cyclic", "rate", "manual"]} in elements["event"]


@pytest.mark.parametrize("change, want", [
    (lambda d: d["events"][0].update(trigger=["rate"]), "events.arrive.trigger"),
    (lambda d: d["events"][0].update(trigger={"x": 1}), "events.arrive.trigger"),
    (lambda d: d["populations"][0].update(agent=["Person"]), "populations.people.agent"),
    (lambda d: d["populations"][0].update(agent={"name": "Person"}), "populations.people.agent"),
])
def test_a_list_or_object_where_a_name_goes_is_a_problem_not_a_crash(change, want):
    assert want in where(change)
