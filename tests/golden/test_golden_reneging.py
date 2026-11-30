from helpers import events
from vz import Model
from vz.blocks import Delay, Queue, Sink, Source

# Hand-computed: entity 1 waits behind entity 0 (Delay 10, one at a time) and reneges at 2 + 3.
EXPECTED = [
    (0, 1.0, "create", 0, "src", None, '{"attrs": {}, "type": "Entity"}'),
    (1, 1.0, "exit", 0, "src", "out", None),
    (2, 1.0, "enter", 0, "q", "inp", None),
    (3, 1.0, "exit", 0, "q", "out", None),
    (4, 1.0, "enter", 0, "d", "inp", None),
    (5, 2.0, "create", 1, "src", None, '{"attrs": {}, "type": "Entity"}'),
    (6, 2.0, "exit", 1, "src", "out", None),
    (7, 2.0, "enter", 1, "q", "inp", None),
    (8, 2.0, "block", 1, "q", "out", '{"to": "d"}'),
    (9, 5.0, "unblock", 1, "q", "out", '{"to": "d", "withdrawn": true}'),
    (10, 5.0, "exit", 1, "q", "timeout_out", '{"reason": "timeout"}'),
    (11, 5.0, "enter", 1, "reneged", "inp", None),
    (12, 5.0, "destroy", 1, "reneged", None, None),
    (13, 11.0, "exit", 0, "d", "out", None),
    (14, 11.0, "enter", 0, "sink", "inp", None),
    (15, 11.0, "destroy", 0, "sink", None, None),
]


def test_reneging_golden_trace():
    m = Model()
    src = m.add(Source("src", 1.0, limit=2))
    q = m.add(Queue("q", timeout=3.0))
    d = m.add(Delay("d", 10.0, capacity=1))
    m.connect(src.out, q.inp)
    m.connect(q.out, d.inp)
    m.connect(d.out, m.add(Sink("sink")).inp)
    m.connect(q.timeout_out, m.add(Sink("reneged")).inp)
    assert events(m.run(until=12), ("seq", "t", "kind", "entity", "block", "port", "data")) == EXPECTED
