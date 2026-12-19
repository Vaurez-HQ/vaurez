"""A statechart's whole run as trace rows, hand-computed (statecharts, stage 1)."""
from helpers import events
from vz import Agent, Model, branch, final, state, statechart, transition, var

# A lamp starts Off. "on" (sent by main at 1 and at 4) turns it On, and entering On counts. Two
# time units later it reaches a branch: back to Off while it has been on fewer than 2 times, else
# to Done, a final state. The state's row comes before the entry action's rows.
EXPECTED = [
    (0, 0.0, "create", 0, '{"attrs": {"count": 0, "sc": "Off"}, "population": "lamps", "type": "Lamp"}'),
    (1, 1.0, "attr", 0, '{"sc": "On"}'),
    (2, 1.0, "attr", 0, '{"count": 1}'),
    (3, 3.0, "attr", 0, '{"sc": "Off"}'),
    (4, 4.0, "attr", 0, '{"sc": "On"}'),
    (5, 4.0, "attr", 0, '{"count": 2}'),
    (6, 6.0, "attr", 0, '{"sc": "Done"}'),
]


class Lamp(Agent):
    count = var(0)
    sc = statechart(initial="Off", states=[
        state("Off"), state("On", on_enter=lambda self: setattr(self, "count", self.count + 1)),
        branch("Again"), final("Done")], transitions=[
        transition("Off", "On", message="on"),
        transition("On", "Again", timeout=2.0),
        transition("Again", "Off", condition=lambda self: self.count < 2),
        transition("Again", "Done", default=True)])


def test_statechart_golden_trace():
    m = Model(seed=0)
    m.population("lamps", Lamp, size=1)
    for t in (1.0, 4.0, 8.0):  # the "on" at 8 finds it Done: nothing takes it
        m.event(f"on{int(t)}", lambda main: main.send("on", main.lamps), at=t)
    result = m.run(until=10)
    assert events(result, ("seq", "t", "kind", "entity", "data")) == EXPECTED
    assert result.meta["graph"]["statecharts"] == {"Lamp": {"sc": ["Off", "On", "Done"]}}
