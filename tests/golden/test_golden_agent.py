"""An agent's whole life as trace rows, hand-computed (agent layer, stage 1)."""
from helpers import events
from vz import Agent, Model, param, var
from vz.space import Space

# a is (0, 0), b is (6, 8): 10 apart. The agent is made at t=1 at a, walks to b at speed 2
# (5 time units), counts its arrival in a traced var, and removes itself on arrival.
EXPECTED = [
    (0, 0.0, "var", None, None, None, '{"name": "arrivals", "value": 0}'),
    (1, 1.0, "create", 0, None, None,
     '{"at": "a", "attrs": {"done": false, "speed": 2}, "population": "walkers", "type": "Walker"}'),
    (2, 1.0, "move", 0, None, None, '{"from": "a", "length": 10.0, "paths": [], "time": 5.0, "to": "b"}'),
    (3, 6.0, "attr", 0, None, None, '{"done": true}'),
    (4, 6.0, "var", None, None, None, '{"name": "arrivals", "value": 1}'),
    (5, 6.0, "destroy", 0, None, None, None),
]


class Walker(Agent):
    speed = param(1.0)
    done = var(False)

    def on_startup(self):
        self.move_to("b")

    def on_arrival(self):
        self.done = True
        self.main.arrivals += 1
        self.main.walkers.remove(self)


def test_agent_golden_trace():
    m = Model(seed=0)
    sp = m.space = Space()
    sp.point("a", 0, 0)
    sp.point("b", 6, 8)
    m.var("arrivals", 0)
    m.population("walkers", Walker)
    m.event("make", lambda main: main.walkers.add(at="a", speed=2), at=1.0)
    result = m.run(until=10)
    assert events(result, ("seq", "t", "kind", "entity", "block", "port", "data")) == EXPECTED
