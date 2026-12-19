"""Events (once, cyclic, rate, manual), restart and reset, and after (agent layer, stage 1)."""
import pytest

from vz import Agent, Model, SimError, event, param, var


def times(m, until, **trigger):
    got = []
    m.event("e", lambda main: got.append(main.now), **trigger)
    m.run(until=until)
    return got


def test_once_fires_at_its_time():
    assert times(Model(), 10, at=3.5) == [3.5]


def test_cyclic_fires_at_first_then_every():
    assert times(Model(), 4.5, every=1.0, first=0.5) == [0.5, 1.5, 2.5, 3.5]
    assert times(Model(), 3, every=1.0) == [0.0, 1.0, 2.0]


def test_rate_gaps_come_from_the_replication_rng():
    a, b = times(Model(seed=4), 50, rate=2.0), times(Model(seed=4), 50, rate=2.0)
    assert a == b and len(a) > 20 and a == sorted(a)
    assert times(Model(seed=5), 50, rate=2.0) != a


def test_manual_fires_only_when_restarted():
    m = Model()
    got = []
    m.event("alarm", lambda main: got.append(main.now))
    m.event("arm", lambda main: main.events.alarm.restart(5.0), at=1.0)
    m.run(until=20)
    assert got == [6.0]


def test_numbers_may_be_callables_of_main():
    m = Model()
    m.param("k", 3.0)
    assert times(m, 10, every=lambda main: main.k) == [0.0, 3.0, 6.0, 9.0]


def test_reset_stops_and_active_says_so_and_restart_resumes_the_cycle():
    m = Model()
    got, seen = [], []
    m.event("tick", lambda main: got.append(main.now), every=1.0)

    def stop(main):
        main.events.tick.reset()
        seen.append(main.events.tick.active)

    m.event("stop", stop, at=2.5)
    m.event("again", lambda main: main.events.tick.restart(0.25), at=5.0)
    m.run(until=7)
    assert seen == [False]
    assert got == [0.0, 1.0, 2.0, 5.25, 6.25]


def test_restart_without_delay_needs_one_for_once_and_manual():
    m = Model()
    m.event("alarm", lambda main: None)
    m.event("arm", lambda main: main.events.alarm.restart(), at=1.0)
    with pytest.raises(SimError, match="event alarm: restart needs a delay"):
        m.run(until=2)


def test_trigger_arguments_are_checked():
    with pytest.raises(ValueError, match="give one of at, every, or rate"):
        Model().event("e", lambda main: None, at=1, every=2)
    with pytest.raises(ValueError, match="every must be a number above 0"):
        Model().event("e", lambda main: None, every=0)
    with pytest.raises(ValueError, match="first goes with every"):
        Model().event("e", lambda main: None, first=1)
    m = Model()
    m.event("e", lambda main: None, every=lambda main: -1)
    with pytest.raises(SimError, match="event e: every is -1"):
        m.run(until=5)


def test_an_action_must_not_yield():
    def gen(main):
        yield 1
    m = Model()
    m.event("e", gen, at=0)
    with pytest.raises(SimError, match="must not yield"):
        m.run(until=1)


class Ticker(Agent):
    period = param(1.0)
    ticks = var(0)
    tick = event("step", every=lambda self: self.period, first=lambda self: self.period)

    def step(self):
        self.ticks += 1
        if self.ticks == 3:
            self.main.box.remove(self)


def test_agent_events_start_at_creation_and_stop_at_removal():
    m = Model()
    m.population("box", Ticker)
    log = []

    def add(main):
        a = main.box.add(period=0.5)
        log.append(a)

    m.event("go", add, at=2.0)
    m.run(until=10)
    a = log[0]
    assert a.ticks == 3 and not a.tick.active
    assert a.__dict__["_gone"]


def test_after_runs_later_and_cancel_stops_it():
    m = Model()
    got = []

    def go(main):
        main.after(2.0, got.append, "a")
        c = main.after(3.0, got.append, "b")
        main.after(1.0, c.cancel)

    m.event("go", go, at=0)
    m.run(until=10)
    assert got == ["a"]


class Caller(Agent):
    def on_startup(self):
        self.after(5.0, self.ring)

    def ring(self):
        self.main.rings.append(self.id)


def test_calls_scheduled_by_an_agent_are_cancelled_when_it_is_removed():
    m = Model()
    m.var("rings", [], traced=False)
    m.population("cs", Caller)
    kept = []

    def go(main):
        a, b = main.cs.add(), main.cs.add()
        main.cs.remove(a)
        kept.append(main.rings)

    m.event("go", go, at=0)
    m.run(until=10)
    assert kept[0] == [1]


class Faulty(Agent):
    def on_startup(self):
        self.after(1.0, self.boom)

    def boom(self):
        return 1 / 0


def test_a_failing_function_names_the_agent_type_the_function_and_the_time():
    m = Model()
    m.population("fs", Faulty)
    m.event("go", lambda main: main.fs.add(), at=2.0)
    with pytest.raises(ZeroDivisionError) as info:
        m.run(until=5)
    assert info.value.__notes__[-1] == "vz: raised in agent type 'Faulty' (Faulty#0), function 'boom' at t=3.0 (replication 0)"


def test_a_failing_lambda_event_names_main_and_the_event():
    m = Model()
    m.event("tick", lambda main: 1 / 0, at=1.5)
    with pytest.raises(ZeroDivisionError) as info:
        m.run(until=5)
    assert info.value.__notes__[-1] == "vz: raised in main, event tick at t=1.5 (replication 0)"


def test_a_failing_main_function_is_named():
    m = Model()

    def spawn(main):
        raise ValueError("no")

    m.function(spawn)
    m.event("tick", lambda main: main.spawn(), at=1.0)
    with pytest.raises(ValueError) as info:
        m.run(until=5)
    assert info.value.__notes__[-1] == "vz: raised in main, function 'spawn' at t=1.0 (replication 0)"
