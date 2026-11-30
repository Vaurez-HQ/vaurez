import pytest

from helpers import at, events
from vz import Model, SimError
from vz.blocks import Custom, Sink, Source, Wait
from vz.resources import ResourcePool

COLS = ("t", "kind", "entity", "block", "port", "resource", "data")


def run_custom(process, n=2, outputs=1, pools=(), **kw):
    m = Model()
    for p in pools:
        m.add(p)
    src = m.add(Source("src", 1.0, limit=n))
    c = m.add(Custom("custom", process, outputs=outputs, **kw))
    m.connect(src.out, c.inp)
    for i, p in enumerate(c.outputs):
        m.connect(p, m.add(Sink(f"k{i}")).inp)
    return m, c


def test_wait_emit_and_route_by_id():
    def proc(block, e, port):
        yield block.env.timeout(2)
        block.model.emit({"hello": e.id}, entity=e)
        yield block.send(e, 1 if e.id % 2 else 0)
    m, c = run_custom(proc, outputs=2)
    ev = events(m.run(until=10), COLS)
    assert (3.0, "custom", 0, "custom", None, None, '{"hello": 0}') in ev
    assert [(t, e, b) for (t, k, e, b, *_) in ev if k == "destroy"] == [(3.0, 0, "k0"), (4.0, 1, "k1")]
    assert c.out0 is c.outputs[0] and not hasattr(c, "out")


def test_seize_hold_release():
    pool = ResourcePool("pool", 1)

    def proc(block, e, port):
        yield block.request(e, pool)
        yield block.env.timeout(3)
        block.release(e)
        yield block.send(e)
    m, _ = run_custom(proc, pools=[pool])
    ev = [(t, k, e, b, r) for (t, k, e, b, p, r, d) in events(m.run(until=10), COLS) if k in ("seize", "release")]
    assert ev == [(1.0, "seize", 0, "custom", "pool"), (4.0, "release", 0, "custom", "pool"),
                  (4.0, "seize", 1, "custom", "pool"), (7.0, "release", 1, "custom", "pool")]


def test_request_of_pool_not_in_model_raises():
    pool = ResourcePool("pool", 1)

    def proc(block, e, port):
        yield block.request(e, pool)
    m, _ = run_custom(proc)
    with pytest.raises(SimError, match="not added"):
        m.run(until=10)


def test_start_background_signals():
    def ticker(block):
        while True:
            yield block.env.timeout(5)
            block.model.signal()
    m = Model()
    src = m.add(Source("src", 1.0, limit=3))
    w = m.add(Wait("w", condition=lambda e, b: b.now >= 10))
    m.add(Custom("ticker", None, inputs=0, outputs=0, start=ticker))
    m.connect(src.out, w.inp)
    m.connect(w.out, m.add(Sink("sink")).inp)
    ev = events(m.run(until=20), COLS)
    assert [(t, e) for (t, k, e, *_) in ev if k == "destroy"] == [(10.0, 0), (10.0, 1), (10.0, 2)]


def test_remove_from_inside_process_body():
    def proc(block, e, port):
        yield block.env.timeout(1)
        block.remove(e)
    m, _ = run_custom(proc, n=1)
    ev = events(m.run(until=10), COLS)
    assert ev[-2:] == [(2.0, "exit", 0, "custom", None, None, None),
                       (2.0, "drop", 0, "custom", None, None, '{"reason": "removed"}')]


def test_remove_from_outside_interrupts_process():
    def proc(block, e, port):
        yield block.env.timeout(5)
        yield block.send(e)
    m, c = run_custom(proc, n=1)
    at(m, 3.0, lambda: c.remove(c.contents[0]))
    ev = events(m.run(until=10), COLS)
    assert [k for (_, k, *_) in ev if k == "destroy"] == []
    assert ev[-1][:2] == (3.0, "drop")


def test_multiple_ports_named():
    c = Custom("c", lambda b, e, p: iter(()), inputs=2, outputs=3)
    assert [p.name for p in c.inputs] == ["in0", "in1"] and c.in1 is c.inputs[1]
    assert [p.name for p in c.outputs] == ["out0", "out1", "out2"]
