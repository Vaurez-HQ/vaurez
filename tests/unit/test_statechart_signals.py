"""Statecharts: condition, message, and arrival triggers, send, on_message, and Main's statecharts
(statecharts, stage 1). Each trace is worked out by hand."""
import pytest

from helpers import events
from test_statechart_timed import states
from vz import Agent, Model, SimError, event, param, state, statechart, transition, var
from vz.space import Space


def test_a_condition_fires_after_the_action_that_makes_it_true():
    class Tank(Agent):
        level = var(0)
        fill = event("add", every=1.0)
        sc = statechart(initial="Low", states=[state("Low"), state("High")],
                        transitions=[transition("Low", "High", condition=lambda self: self.level >= 3)])

        def add(self):
            self.level += 1

    m = Model()
    m.population("pop", Tank, size=1)
    r = m.run(until=10)
    # level 1 at 0, 2 at 1, 3 at 2: the attr row of the state comes right after the level's
    got = [(t, d) for t, k, d in events(r, ("t", "kind", "data")) if k == "attr"][:4]
    assert got == [(0.0, '{"level": 1}'), (1.0, '{"level": 2}'), (2.0, '{"level": 3}'), (2.0, '{"sc": "High"}')]


def test_conditions_are_checked_on_entry_and_again_until_none_fires():
    class Chain(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B"), state("C")], transitions=[
            transition("A", "B", condition=lambda self: True), transition("B", "C", condition=lambda self: True)])

    m = Model()
    m.population("pop", Chain, size=2)
    r = m.run(until=1)
    # both are made in the run's start, then each round checks every agent in creation order
    assert states(r, "sc") == [(0.0, 0, "A"), (0.0, 1, "A"), (0.0, 0, "B"), (0.0, 1, "B"), (0.0, 0, "C"),
                               (0.0, 1, "C")]


def test_a_condition_loop_is_an_error_naming_the_agents():
    class Loop(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B")], transitions=[
            transition("A", "B", condition=lambda self: True), transition("B", "A", condition=lambda self: True)])

    m = Model()
    m.population("pop", Loop, size=1)
    with pytest.raises(SimError, match=r"still firing after 1000 rounds at t=0: Loop#0"):
        m.run(until=1)


class Worker(Agent):
    sc = statechart(initial="Idle", states=[state("Idle"), state("Busy")], transitions=[
        transition("Idle", "Busy", message="go"),
        transition("Busy", "Idle", message=lambda self, msg: isinstance(msg, dict) and msg.get("stop"))])
    got = var("", traced=False)

    def on_message(self, msg, sender):
        self.got += f"{msg}:{sender!r};"


def test_send_to_a_population_delivers_after_the_action_in_creation_order_then_on_message():
    m = Model()
    m.population("pop", Worker, size=2)

    def go(main):
        main.send("go", main.pop)
        main.emit({"sent": True})

    m.event("go", go, at=1.0)
    m.event("stop", lambda main: main.send({"stop": True}, next(iter(main.pop))), at=2.0)
    r = m.run(until=5)
    rows = [(t, k, e, d) for t, k, e, d in events(r, ("t", "kind", "entity", "data")) if t > 0]
    assert rows == [(1.0, "custom", None, '{"sent": true}'), (1.0, "attr", 0, '{"sc": "Busy"}'),
                    (1.0, "attr", 1, '{"sc": "Busy"}'), (2.0, "attr", 0, '{"sc": "Idle"}')]
    assert [a.got for a in m.main.pop] == ["go:main;{'stop': True}:main;", "go:main;"]


def test_a_message_is_consumed_only_by_a_transition_that_fires():
    class Picky(Agent):
        open = var(False)
        sc = statechart(initial="A", states=[state("A"), state("B"), state("C")], transitions=[
            transition("A", "B", message="x", guard=lambda self: self.open),
            transition("A", "C", message="x")])

    m = Model()
    m.population("pop", Picky, size=1)
    m.event("x", lambda main: main.send("x", main.pop), at=1.0)
    r = m.run(until=5)
    assert states(r, "sc") == [(0.0, 0, "A"), (1.0, 0, "C")]


def test_messages_between_agents_and_to_a_random_one_and_to_one_removed_first():
    class Talker(Agent):
        sc = statechart(initial="Quiet", states=[state("Quiet"), state("Told")], transitions=[
            transition("Quiet", "Told", message="hi", action=lambda self: self.send("hi", self.population.random()))])

    m = Model(seed=2)
    m.population("pop", Talker, size=5)
    m.event("start", lambda main: main.send("hi", main.pop.random()), at=1.0)
    r = m.run(until=2)
    told = states(r, "sc")[5:]
    assert told and all(t == 1.0 and s == "Told" for t, _, s in told)
    assert len({e for _, e, _ in told}) == len(told)

    m = Model()
    m.population("pop", Talker, size=1)

    def send_then_remove(main):
        a = next(iter(main.pop))
        main.send("hi", a)
        main.pop.remove(a)

    m.event("x", send_then_remove, at=1.0)
    assert [k for (k,) in events(m.run(until=2), ("kind",))] == ["create", "destroy"]


def test_send_needs_an_agent_main_or_population():
    m = Model()
    m.event("x", lambda main: main.send("hi", None), at=1.0)
    with pytest.raises(SimError, match="send needs an agent, main, or a population, got None"):
        m.run(until=2)


def test_arrival_fires_after_on_arrival():
    log = []

    class Walker(Agent):
        sc = statechart(initial="Going", states=[state("Going"), state("There", on_enter=lambda self: log.append("There"))],
                        transitions=[transition("Going", "There", arrival=True)])

        def on_startup(self):
            self.move_to("b")

        def on_arrival(self):
            log.append("on_arrival")

    m = Model()
    sp = m.space = Space()
    sp.point("a", 0, 0)
    sp.point("b", 3, 4)
    m.population("pop", Walker, size=1, init={"at": "a"})
    r = m.run(until=10)
    assert states(r, "sc") == [(0.0, 0, "Going"), (5.0, 0, "There")]
    assert log == ["on_arrival", "There"]


def test_main_statechart_records_custom_rows_and_takes_conditions_and_messages():
    class Caller(Agent):
        def on_startup(self):
            self.after(3.0, self.send, "wake", self.main)

    m = Model()
    m.var("n", 0)
    m.population("pop", Caller, size=1)
    m.event("tick", lambda main: setattr(main, "n", main.n + 1), every=1.0, first=1.0)
    m.statechart("phase", initial="Day", states=[state("Day"), state("Night"), state("Up")], transitions=[
        transition("Day", "Night", condition=lambda main: main.n >= 2),
        transition("Night", "Up", message="wake")])
    r = m.run(until=5)
    rows = [(t, d) for t, k, d in events(r, ("t", "kind", "data")) if k == "custom"]
    assert rows == [(0.0, '{"state": "Day", "statechart": "phase"}'), (2.0, '{"state": "Night", "statechart": "phase"}'),
                    (3.0, '{"state": "Up", "statechart": "phase"}')]
    assert m.main.phase.state == "Up"


def test_main_statechart_names_and_no_arrival():
    m = Model()
    m.param("phase", 1)
    with pytest.raises(ValueError, match="duplicate name 'phase'"):
        m.statechart("phase", initial="A", states=[state("A")])
    with pytest.raises(ValueError, match="main does not move"):
        m.statechart("walk", initial="A", states=[state("A"), state("B")],
                     transitions=[transition("A", "B", arrival=True)])


def test_zero_time_loops_that_record_nothing_are_errors_not_hangs():
    class Spin(Agent):
        sc = statechart(initial="A", states=[state("A")],
                        transitions=[transition("A", "A", internal=True, timeout=0.0)])

    m = Model()
    m.population("pop", Spin, size=1)
    with pytest.raises(SimError, match="internal transition A->A has timeout 0.0 at t=0: it would fire for ever"):
        m.run(until=1)

    class Echo(Agent):
        def on_message(self, msg, sender):
            self.send(msg, sender)

    m = Model()
    m.population("pop", Echo, size=2)
    m.event("go", lambda main: next(iter(main.pop)).send("ping", main.pop), at=1.0)
    with pytest.raises(SimError, match="1,000,000 messages delivered at t=1.0 without time advancing"):
        m.run(until=2)


def test_the_condition_round_limit_counts_rounds_after_each_message_not_over_all_of_them():
    class Ready(Agent):
        ready = var(False)
        sc = statechart(initial="Wait", states=[state("Wait"), state("Go")],
                        transitions=[transition("Wait", "Go", condition=lambda self: self.ready)])

        def on_message(self, msg, sender):
            self.ready = True

    m = Model()
    m.population("people", Ready, size=1500)
    m.event("go", lambda main: main.send("go", main.people), at=1.0)
    r = m.run(until=2)
    assert sum(1 for _, s in [(t, d) for t, k, d in events(r, ("t", "kind", "data")) if k == "attr"]
               if s == '{"sc": "Go"}') == 1500
