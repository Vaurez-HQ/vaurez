from helpers import events, golden_model

# Hand-computed: the source pauses while blocked, so entity 2 is created at 4.5, not 3.0.
EXPECTED = [
    (0, 1.0, "create", 0, "src", None),
    (1, 1.0, "exit", 0, "src", "out"),
    (2, 1.0, "enter", 0, "d", "inp"),
    (3, 2.0, "create", 1, "src", None),
    (4, 2.0, "block", 1, "src", "out"),
    (5, 3.5, "exit", 0, "d", "out"),
    (6, 3.5, "enter", 0, "sink", "inp"),
    (7, 3.5, "destroy", 0, "sink", None),
    (8, 3.5, "unblock", 1, "src", "out"),
    (9, 3.5, "exit", 1, "src", "out"),
    (10, 3.5, "enter", 1, "d", "inp"),
    (11, 4.5, "create", 2, "src", None),
    (12, 4.5, "block", 2, "src", "out"),
    (13, 6.0, "exit", 1, "d", "out"),
    (14, 6.0, "enter", 1, "sink", "inp"),
    (15, 6.0, "destroy", 1, "sink", None),
    (16, 6.0, "unblock", 2, "src", "out"),
    (17, 6.0, "exit", 2, "src", "out"),
    (18, 6.0, "enter", 2, "d", "inp"),
    (19, 8.5, "exit", 2, "d", "out"),
    (20, 8.5, "enter", 2, "sink", "inp"),
    (21, 8.5, "destroy", 2, "sink", None),
]


def test_blocking_golden_trace():
    assert events(golden_model().run(until=10)) == EXPECTED
