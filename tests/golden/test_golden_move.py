import json

from helpers import events
from vz import Model
from vz.blocks import Move, Sink, Source
from vz.space import Space

# Hand-computed: a is (0, 0), b is (6, 8), one straight path of length 10; at speed 2 the walk takes 5.
EXPECTED = [
    (0, 1.0, "create", 0, "src", None),
    (1, 1.0, "exit", 0, "src", "out"),
    (2, 1.0, "enter", 0, "walk", "inp"),
    (3, 1.0, "move", 0, "walk", None),
    (4, 6.0, "exit", 0, "walk", "out"),
    (5, 6.0, "enter", 0, "sink", "inp"),
    (6, 6.0, "destroy", 0, "sink", None),
]


def test_move_golden_trace():
    m = Model(seed=0)
    sp = m.space = Space()
    a, b = sp.point("a", 0, 0), sp.point("b", 6, 8)
    sp.path(a, b)
    src, walk, sink = m.add(Source("src", 1.0, limit=1, place=a)), m.add(Move("walk", to=b, speed=2)), m.add(Sink("sink"))
    m.connect(src.out, walk.inp), m.connect(walk.out, sink.inp)
    result = m.run(until=10)
    assert events(result) == EXPECTED
    data = [json.loads(r["data"]) for r in result.trace.to_pylist() if r["kind"] == "move"]
    assert data == [{"from": "a", "to": "b", "paths": ["p1"], "length": 10.0, "time": 5.0}]
