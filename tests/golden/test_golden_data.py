"""Data elements as trace rows, hand-computed (charts and data, stage 1)."""
from helpers import events
from vz import Agent, Model, output, statistics

# Main samples n into a Data Set at 1 and 3; an event at 1.5 sets n to 3 and adds 0.5 to a
# Histogram Data; a bot made at the start adds 2 to its Statistics; its Output (7) comes at the end.
EXPECTED = [
    (0, 0.0, "var", None, None, None, '{"name": "n", "value": 0}'),
    (1, 0.0, "create", 0, None, None, '{"attrs": {}, "population": "bots", "type": "Bot"}'),
    (2, 0.0, "custom", None, None, None, '{"data": "s", "owner": 0, "v": 2}'),
    (3, 1.0, "custom", None, None, None, '{"data": "d", "v": 0, "x": 1.0}'),
    (4, 1.5, "var", None, None, None, '{"name": "n", "value": 3}'),
    (5, 1.5, "custom", None, None, None, '{"data": "h", "v": 0.5}'),
    (6, 3.0, "custom", None, None, None, '{"data": "d", "v": 3, "x": 3.0}'),
    (7, 4.0, "custom", None, None, None, '{"data": "o", "owner": 0, "v": 7}'),
]


class Bot(Agent):
    s = statistics()
    o = output(value=lambda self: 7)

    def on_startup(self):
        self.s.add(2)


def test_data_golden_trace():
    m = Model(seed=0)
    m.var("n", 0)
    m.dataset("d", value=lambda main: main.n, every=2.0, first=1.0)
    m.histogram_data("h", bins=2, low=0, high=1)
    m.population("bots", Bot, size=1)
    m.event("set", lambda main: (setattr(main, "n", 3), main.h.add(0.5)), at=1.5)
    result = m.run(until=4.0)
    assert events(result, ("seq", "t", "kind", "entity", "block", "port", "data")) == EXPECTED
