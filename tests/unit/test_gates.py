import pytest

from helpers import at, events
from vz import Model
from vz.blocks import Hold, Sink, Source, Wait
from vz.core.trace import Recorder
from vz.invariants import InvariantError, check

COLS = ("t", "kind", "entity", "block", "port", "data")


def three_sources(m, gate):
    """Entities 0, 1, 2 arrive at t=1, 2, 3 from separate sources, so all can block at once."""
    for i in range(3):
        s = m.add(Source(f"s{i}", float(i + 1), limit=1))
        m.connect(s.out, gate.inp)


class OpensAt5(Hold):
    def _start(self):
        super()._start()

        def later():
            yield self.env.timeout(5)
            self.open()
        self.env.process(later())


def test_hold_closed_then_opened_golden():
    m = Model()
    h = m.add(OpensAt5("h", open=False))
    three_sources(m, h)
    m.connect(h.out, m.add(Sink("sink")).inp)
    ev = events(m.run(until=10), COLS)
    assert ev[0] == (0.0, "gate", None, "h", None, '{"open": false}')
    assert (2.0, "block", 1, "s1", "out", '{"to": "h"}') in ev
    tail = [x for x in ev if x[0] == 5.0]
    assert tail[0] == (5.0, "gate", None, "h", None, '{"open": true}')
    assert [e for (_, k, e, b, *_) in tail if k == "destroy"] == [0, 1, 2]


def test_hold_condition_follows_signal():
    flag = {"open": False}
    m = Model()
    h = m.add(Hold("h", condition=lambda b: flag["open"]))
    three_sources(m, h)
    m.connect(h.out, m.add(Sink("sink")).inp)

    def go():
        flag["open"] = True
        m.signal()
    at(m, 2.5, go)
    ev = events(m.run(until=10), COLS)
    assert ev[0] == (0.0, "gate", None, "h", None, '{"open": false}')
    assert [(t, e) for (t, k, e, b, *_) in ev if k == "destroy"] == [(2.5, 0), (2.5, 1), (3.0, 2)]


def test_hold_rejects_on_full():
    with pytest.raises(ValueError):
        Hold("h", on_full="drop")


def wait_line(n=3, **kw):
    m = Model()
    src = m.add(Source("src", 1.0, limit=n))
    w = m.add(Wait("w", **kw))
    m.connect(src.out, w.inp)
    m.connect(w.out, m.add(Sink("sink")).inp)
    return m, w


def destroys(r):
    return [(t, e) for (t, k, e, b, *_) in events(r, COLS) if k == "destroy"]


def test_wait_free_all():
    m, w = wait_line()
    at(m, 4.0, w.free_all)
    assert destroys(m.run(until=10)) == [(4.0, 0), (4.0, 1), (4.0, 2)]


def test_wait_free_one():
    m, w = wait_line()
    at(m, 4.0, lambda: w.free(w.contents[1]))
    assert destroys(m.run(until=10)) == [(4.0, 1)]


def test_wait_condition_with_signal():
    flag = {"go": False}
    m, w = wait_line(condition=lambda e, b: flag["go"])

    def go():
        flag["go"] = True
        m.signal()
    at(m, 2.5, go)
    assert destroys(m.run(until=10)) == [(2.5, 0), (2.5, 1), (3.0, 2)]


def test_wait_timeout_through_timeout_out():
    m = Model()
    src = m.add(Source("src", 1.0, limit=1))
    w = m.add(Wait("w", timeout=2.0))
    m.connect(src.out, w.inp)
    m.connect(w.out, m.add(Sink("sink")).inp)
    m.connect(w.timeout_out, m.add(Sink("late")).inp)
    ev = events(m.run(until=10), COLS)
    assert (3.0, "exit", 0, "w", "timeout_out", '{"reason": "timeout"}') in ev
    assert (3.0, "destroy", 0, "late", None, None) in ev


def test_fraction_open():
    m = Model()
    h = m.add(OpensAt5("h", open=False))
    three_sources(m, h)
    m.connect(h.out, m.add(Sink("sink")).inp)
    assert m.run(until=10).stats[("block", "h", "fraction_open")].mean == 0.5


def test_gate_only_for_hold():
    rec = Recorder()
    rec.add(0, 0, 0.0, "gate", None, "a", None, None, None, {"open": True})
    t = rec.table({"until": 10, "warmup": 0.0, "replications": 1,
                   "graph": {"blocks": [{"id": "a", "capacity": None}], "connections": []}})
    with pytest.raises(InvariantError, match="gate"):
        check(t)
