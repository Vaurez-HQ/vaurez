"""Agent statecharts with timed triggers: timeout, rate, guards, composite exit and entry order,
cancel on exit, same-time order, internal, final, branch, removal (statecharts, stage 1). Each
trace is worked out by hand."""
import json

import pytest

from helpers import events
from vz import Agent, Model, SimError, branch, final, param, state, statechart, transition, var


def run(cls, until, size=1, seed=0, **kw):
    m = Model(seed=seed)
    m.population("pop", cls, size=size)
    return m, m.run(until=until, **kw)


def states(result, chart, rep=0):
    """(t, entity, state) of every row that names a state of `chart`: create rows and attr rows."""
    out = []
    for t, kind, e, data in events(result, ("t", "kind", "entity", "data"), rep):
        d = json.loads(data) if data else {}
        if kind == "create" and chart in d.get("attrs", {}):
            out.append((t, e, d["attrs"][chart]))
        elif kind == "attr" and chart in d:
            out.append((t, e, d[chart]))
    return out


class Light(Agent):
    light = statechart(initial="Red", states=[state("Red"), state("Green")], transitions=[
        transition("Red", "Green", timeout=2.0), transition("Green", "Red", timeout=lambda self: self.green)])
    green = param(3.0)


def test_timeout_cycle_and_the_first_state_is_in_the_create_row():
    _, r = run(Light, 11)
    rows = events(r, ("t", "kind", "entity", "data"))
    assert rows[0] == (0.0, "create", 0, '{"attrs": {"green": 3.0, "light": "Red"}, "population": "pop", "type": "Light"}')
    assert states(r, "light") == [(0.0, 0, "Red"), (2.0, 0, "Green"), (5.0, 0, "Red"), (7.0, 0, "Green"),
                                  (10.0, 0, "Red")]


def test_state_and_in_state_read_the_leaf_and_its_ancestors():
    seen = []

    class Box(Agent):
        sc = statechart(initial="Out", states=[state("Out"), state("In", initial="A"), state("A", parent="In")],
                        transitions=[transition("Out", "In", timeout=1.0)])

        def on_startup(self):
            self.after(2.0, lambda: seen.append((self.sc.state, self.sc.in_state("In"), self.sc.in_state("A"),
                                                  self.sc.in_state("Out"))))

    run(Box, 5)
    assert seen == [("A", True, True, False)]


def log_chart(log):
    def act(what):
        return lambda self: log.append((self.now, what))

    return statechart(initial="A", states=[
        state("A", on_enter=act("enter A"), on_exit=act("exit A")),
        state("B", initial="B1", on_enter=act("enter B"), on_exit=act("exit B")),
        state("B1", parent="B", on_enter=act("enter B1"), on_exit=act("exit B1")),
        state("B2", parent="B", on_enter=act("enter B2"), on_exit=act("exit B2")),
    ], transitions=[
        transition("A", "B", timeout=1.0, action=act("A->B")),
        transition("B1", "B2", timeout=1.0, action=act("B1->B2")),
        transition("B", "A", timeout=1.5, action=act("B->A")),
    ])


def test_exit_action_entry_order_across_a_composite_and_a_transition_from_it_leaves_any_child():
    log = []

    class Thing(Agent):
        sc = log_chart(log)

        def on_startup(self):
            log.append((self.now, "on_startup"))

    _, r = run(Thing, 2.6)
    assert log == [(0.0, "enter A"), (0.0, "on_startup"),
                   (1.0, "exit A"), (1.0, "A->B"), (1.0, "enter B"), (1.0, "enter B1"),
                   (2.0, "exit B1"), (2.0, "B1->B2"), (2.0, "enter B2"),
                   (2.5, "exit B2"), (2.5, "exit B"), (2.5, "B->A"), (2.5, "enter A")]
    assert states(r, "sc") == [(0.0, 0, "A"), (1.0, 0, "B1"), (2.0, 0, "B2"), (2.5, 0, "A")]


def test_leaving_a_state_cancels_what_was_scheduled_for_it_and_its_children():
    class Quick(Agent):
        sc = statechart(initial="B", states=[state("A"), state("B", initial="B1"), state("B1", parent="B"),
                                             state("B2", parent="B")],
                        transitions=[transition("B1", "B2", timeout=1.0), transition("B", "A", timeout=0.5)])

    _, r = run(Quick, 10)
    assert states(r, "sc") == [(0.0, 0, "B1"), (0.5, 0, "A")]


def test_same_time_inner_before_outer_even_when_the_outer_was_scheduled_first():
    class Nest(Agent):
        sc = statechart(initial="B", states=[state("A"), state("B", initial="B1"), state("B1", parent="B"),
                                             state("B2", parent="B"), state("B3", parent="B")],
                        transitions=[transition("B", "A", timeout=2.0), transition("B1", "B2", timeout=1.0),
                                     transition("B2", "B3", timeout=1.0)])

    _, r = run(Nest, 10)
    # at t=2 B2->B3 (inner) fires first; B->A is still due, since B was not left, and fires after it
    assert states(r, "sc") == [(0.0, 0, "B1"), (1.0, 0, "B2"), (2.0, 0, "B3"), (2.0, 0, "A")]


def test_same_time_from_one_state_the_first_declared_wins_and_the_other_is_cancelled():
    class Two(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B"), state("C")],
                        transitions=[transition("A", "C", timeout=1.0), transition("A", "B", timeout=1.0)])

    _, r = run(Two, 10)
    assert states(r, "sc") == [(0.0, 0, "A"), (1.0, 0, "C")]


def test_rate_draws_from_the_replication_rng_and_rate_zero_never_fires():
    class Flip(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B"), state("Z")],
                        transitions=[transition("A", "B", rate=2.0), transition("B", "A", rate=1.0),
                                     transition("A", "Z", rate=0.0)])

    _, r1 = run(Flip, 20, seed=3)
    _, r2 = run(Flip, 20, seed=3)
    got = states(r1, "sc")
    assert got == states(r2, "sc") and len(got) > 10
    assert {s for _, _, s in got} == {"A", "B"}
    # the gaps are the rng's expovariate draws, in order: A's two transitions draw on entry (rate 0 draws nothing)
    import random
    rng = random.Random("3:0")
    t, expect, at = 0.0, [(0.0, 0, "A")], "A"
    while True:
        t += rng.expovariate(2.0 if at == "A" else 1.0)
        if t >= 20:
            break
        at = "B" if at == "A" else "A"
        expect.append((t, 0, at))
    assert got == expect


def test_a_false_guard_spends_a_timeout_and_redraws_a_rate():
    class Guarded(Agent):
        ok = var(False)
        sc = statechart(initial="A", states=[state("A"), state("B"), state("C")], transitions=[
            transition("A", "B", timeout=1.0, guard=lambda self: self.ok),
            transition("A", "C", rate=1.0, guard=lambda self: self.now > 5)])

        def on_startup(self):
            self.after(2.0, setattr, self, "ok", True)

    _, r = run(Guarded, 50, seed=1)
    got = states(r, "sc")
    assert got[0] == (0.0, 0, "A")
    assert got[1][2] == "C" and got[1][0] > 5  # the timeout at 1 was spent; the rate kept drawing until after 5


def test_internal_transition_runs_its_action_and_is_scheduled_again_without_leaving():
    log = []

    class Ticker(Agent):
        n = var(0)
        sc = statechart(initial="A", states=[state("A", on_enter=lambda self: log.append("enter"),
                                                   on_exit=lambda self: log.append("exit"))],
                        transitions=[transition("A", "A", timeout=1.5, internal=True,
                                                action=lambda self: setattr(self, "n", self.n + 1))])

    _, r = run(Ticker, 5)
    assert log == ["enter"]
    assert [(t, d) for t, k, d in events(r, ("t", "kind", "data")) if k == "attr"] == [
        (1.5, '{"n": 1}'), (3.0, '{"n": 2}'), (4.5, '{"n": 3}')]


def test_final_state_ends_the_chart_and_keeps_the_agent():
    class Once(Agent):
        sc = statechart(initial="A", states=[state("A"), final("F", on_enter=lambda self: self.emit_done())],
                        transitions=[transition("A", "F", timeout=1.0)])

        def emit_done(self):
            self.model.emit({"done": self.sc.state})

    m, r = run(Once, 5)
    assert states(r, "sc") == [(0.0, 0, "A"), (1.0, 0, "F")]
    assert ("custom", '{"done": "F"}') in events(r, ("kind", "data"))
    assert len(m.main.pop) == 1


def test_branch_picks_the_first_condition_that_holds_else_the_default_after_the_incoming_action():
    log = []

    class Fork(Agent):
        x = param(0)
        sc = statechart(initial="A", states=[state("A"), branch("Y"), state("Big"), state("Small")], transitions=[
            transition("A", "Y", timeout=1.0, action=lambda self: log.append(("in", self.x))),
            transition("Y", "Big", condition=lambda self: self.x > 5, action=lambda self: log.append("big")),
            transition("Y", "Small", default=True, action=lambda self: log.append("small"))])

    m = Model()
    m.population("pop", Fork, size=2, init={"x": lambda i: 10 * i})
    r = m.run(until=5)
    assert states(r, "sc") == [(0.0, 0, "A"), (0.0, 1, "A"), (1.0, 0, "Small"), (1.0, 1, "Big")]
    assert log == [("in", 0), "small", ("in", 10), "big"]


def test_a_branch_where_nothing_holds_is_an_error_naming_the_agent_and_the_branch():
    class Stuck(Agent):
        sc = statechart(initial="A", states=[state("A"), branch("Y"), state("B")], transitions=[
            transition("A", "Y", timeout=1.0), transition("Y", "B", condition=lambda self: False)])

    with pytest.raises(SimError, match=r"Stuck#0: statechart sc, branch Y: no transition out of it holds at t=1.0"):
        run(Stuck, 5)


def test_removal_during_a_firing_stops_it_and_removal_cancels_what_was_scheduled():
    log = []

    class Leaver(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B", on_enter=lambda self: self.leave()),
                                             state("C", on_enter=lambda self: log.append("C"))],
                        transitions=[transition("A", "B", timeout=1.0), transition("B", "C", timeout=0.0)])

        def leave(self):
            self.population.remove(self)

    _, r = run(Leaver, 5)
    assert [k for (k,) in events(r, ("kind",))] == ["create", "attr", "destroy"]
    assert log == []

    class Removed(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B")], transitions=[transition("A", "B", timeout=2.0)])

    m = Model()
    m.population("pop", Removed, size=1)
    m.event("rm", lambda main: main.pop.remove(next(iter(main.pop))), at=1.0)
    r = m.run(until=5)
    assert [k for (k,) in events(r, ("kind",))] == ["create", "destroy"]


def test_an_entry_action_that_raises_names_the_agent_and_the_state():
    class Bad(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B", on_enter=lambda self: 1 / 0)],
                        transitions=[transition("A", "B", timeout=1.0)])

    with pytest.raises(ZeroDivisionError) as ex:
        run(Bad, 5)
    assert "agent type 'Bad' (Bad#0), statechart sc, state B on_enter at t=1.0" in "".join(ex.value.__notes__)


def test_a_negative_timeout_worked_out_on_entry_is_an_error():
    class Neg(Agent):
        sc = statechart(initial="A", states=[state("A"), state("B")],
                        transitions=[transition("A", "B", timeout=lambda self: -1)])

    with pytest.raises(SimError, match="Neg#0: statechart sc, transition A->B: timeout is -1 at t=0;"):
        run(Neg, 5)


def test_chart_name_may_not_be_an_engine_name():
    with pytest.raises(TypeError, match="the engine uses this name"):
        class Clash(Agent):
            at = statechart(initial="A", states=[state("A")])


def test_a_branch_that_leads_back_to_itself_is_an_error_not_a_recursion():
    class Self(Agent):
        sc = statechart(initial="A", states=[state("A"), branch("Y")], transitions=[
            transition("A", "Y", timeout=1.0), transition("Y", "Y", default=True)])

    with pytest.raises(SimError, match=r"Self#0: statechart sc, branch Y: its transitions lead back to it at t=1.0"):
        run(Self, 5)

    class Pair(Agent):
        sc = statechart(initial="A", states=[state("A"), branch("Y"), branch("Z")], transitions=[
            transition("A", "Y", timeout=1.0), transition("Y", "Z", default=True), transition("Z", "Y", default=True)])

    with pytest.raises(SimError, match=r"Pair#0: statechart sc, branch Y: its transitions lead back to it"):
        run(Pair, 5)
