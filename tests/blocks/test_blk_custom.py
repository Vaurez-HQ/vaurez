"""Custom on its own: ports, the per-entity process and its port argument, send results,
request/release, start processes, emit, remove() mid-process, errors, params, reset."""
import pytest

from helpers import at, chain, rows
from vz import Model, SimError
from vz.blocks import Custom, Delay, Sink, Source
from vz.resources import ResourcePool


def pass_on(block, e, port):
    yield block.send(e)


def test_validation_and_port_names():
    with pytest.raises(ValueError, match="must be >= 0"):
        Custom("c", pass_on, inputs=-1)
    c = Custom("c", pass_on)
    assert ([p.name for p in c.inputs], [p.name for p in c.outputs]) == (["inp"], ["out"])
    c = Custom("c", pass_on, inputs=2, outputs=3)
    assert ([p.name for p in c.inputs], [p.name for p in c.outputs]) == (["in0", "in1"], ["out0", "out1", "out2"])
    c = Custom("c", None, inputs=0, outputs=0)
    assert (c.inputs, c.outputs) == ([], [])


def test_process_gets_block_entity_and_entry_port_and_can_wait():
    seen = []

    def proc(block, e, port):
        seen.append((e.id, port.name, block.now))
        yield block.env.timeout(2.0)
        yield block.send(e, 0 if port.name == "in0" else 1)

    m = Model()
    c = m.add(Custom("c", proc, inputs=2, outputs=2))
    a, b = m.add(Source("a", 1.0, limit=1)), m.add(Source("b", 1.5, limit=1))
    m.connect(a.out, c.in0)
    m.connect(b.out, c.in1)
    m.connect(c.out0, m.add(Sink("k0")).inp)
    m.connect(c.out1, m.add(Sink("k1")).inp)
    r = m.run(until=10)
    assert seen == [(0, "in0", 1.0), (1, "in1", 1.5)]
    assert [(t, e, p) for t, k, e, blk, p, d in rows(r, ("exit",)) if blk == "c"] == [(3.0, 0, "out0"), (3.5, 1, "out1")]


def test_send_event_value_is_true_or_false_on_drop():
    results = []

    def proc(block, e, port):
        ok = yield block.send(e)
        results.append(ok)

    m = Model()
    chain(m, Source("src", 1.0, limit=2), Custom("c", proc),
          Delay("d", 5.0, capacity=1, on_full="drop"), Sink("k"))
    m.run(until=10)
    assert results == [True, False]


def test_request_and_release_go_through_the_dispatcher():
    def proc(block, e, port):
        units = yield block.request(e, block.model.pools["p"])
        assert [u.pool.id for u in units] == ["p"]
        yield block.env.timeout(2.0)
        block.release(e)
        yield block.send(e)

    m = Model()
    m.add(ResourcePool("p", 1))
    chain(m, Source("src", 1.0, limit=2), Custom("c", proc), Sink("k"))
    r = m.run(until=10)
    assert [(t, k, e) for t, k, e, *_ in rows(r, ("seize", "release"))] == [
        (1.0, "seize", 0), (3.0, "release", 0), (3.0, "seize", 1), (5.0, "release", 1)]


def test_request_two_pools_with_priority_and_partial_release():
    def proc(block, e, port):
        a, b = block.model.pools["a"], block.model.pools["b"]
        units = yield block.request(e, [a, b], priority=1)
        block.release(e, [u for u in units if u.pool is a])
        assert [u.pool.id for u in e.held] == ["b"]
        block.release(e)
        yield block.send(e)

    m = Model()
    m.add(ResourcePool("a", 1)), m.add(ResourcePool("b", 1))
    chain(m, Source("src", 1.0, limit=1), Custom("c", proc), Sink("k"))
    assert len(rows(m.run(until=5), ("release",))) == 2


def test_request_of_a_pool_not_in_the_model_raises():
    def proc(block, e, port):
        yield block.request(e, ResourcePool("ghost", 1))

    m = Model()
    chain(m, Source("src", 1.0, limit=1), Custom("c", proc), Sink("k"))
    with pytest.raises(SimError, match="was not added"):
        m.run(until=5)


def test_start_runs_once_per_replication_and_emit_records_custom_rows():
    starts = []

    def start(block):
        starts.append(block.model.rep)
        yield block.env.timeout(1.0)
        block.model.emit({"tick": 1}, block=block)

    m = Model()
    m.add(Custom("clock", None, inputs=0, outputs=0, start=start))
    r = m.run(until=5, replications=2)
    assert starts == [0, 1]
    assert rows(r, ("custom",)) == [(1.0, "custom", None, "clock", None, '{"tick": 1}')]


def test_remove_mid_process_interrupts_it_and_cancels_its_request():
    log = []

    def proc(block, e, port):
        try:
            yield block.request(e, block.model.pools["p"])
            yield block.env.timeout(5.0)
            log.append(("done", e.id))
            block.release(e)
            yield block.send(e)
        finally:
            log.append(("finally", e.id))

    m = Model()
    m.add(ResourcePool("p", 1))
    c = Custom("c", proc)
    chain(m, Source("src", 1.0, limit=2), c, Sink("k"))
    at(m, 2.5, lambda: c.remove(next(e for e in c.contents if e.id == 1)))  # waiting for the unit
    r = m.run(until=20)
    assert ("done", 1) not in log and ("finally", 1) in log
    assert [e for t, k, e, *_ in rows(r, ("seize",))] == [0]


def test_a_process_error_propagates():
    def proc(block, e, port):
        yield block.env.timeout(1.0)
        raise RuntimeError("model bug")

    m = Model()
    chain(m, Source("src", 1.0, limit=1), Custom("c", proc), Sink("k"))
    with pytest.raises(RuntimeError, match="model bug"):
        m.run(until=5)


def test_an_entity_never_sent_stays_inside():
    def keep(block, e, port):
        yield block.env.timeout(0)

    m = Model()
    chain(m, Source("src", 1.0, limit=2), Custom("c", keep), Sink("k"))
    st = m.run(until=5).stats
    assert st[("block", "c", "mean_contents")].mean == pytest.approx((4 + 3) / 5)


def test_params_and_reset():
    m = Model()
    chain(m, Source("src", 1.0, limit=2), Custom("c", pass_on), Sink("k"))
    r = m.run(until=5, replications=2)
    c = next(b for b in r.meta["graph"]["blocks"] if b["id"] == "c")
    assert (c["inputs"], c["outputs"], c["process"].endswith("pass_on")) == (1, 1, True)
    assert rows(r, rep=0) == rows(r, rep=1)


def test_an_interrupt_other_than_removal_propagates():
    import simpy
    procs = {}

    def proc(block, e, port):
        procs["p"] = block.env.active_process
        yield block.env.timeout(10.0)

    def poke(block):
        yield block.env.timeout(2.0)
        procs["p"].interrupt("boom")

    m = Model()
    chain(m, Source("src", 1.0, limit=1), Custom("c", proc), Sink("k"))
    m.add(Custom("poker", None, inputs=0, outputs=0, start=poke))
    with pytest.raises(simpy.Interrupt):
        m.run(until=5)


def test_an_entity_can_remove_itself_from_inside_its_process():
    def proc(block, e, port):
        yield block.env.timeout(1.0)
        block.remove(e, to=block.model.blocks["side"].inp)

    m = Model()
    m.add(Sink("side"))
    chain(m, Source("src", 1.0, limit=1), Custom("c", proc), Sink("k"))
    r = m.run(until=5)
    assert (2.0, "enter", 0, "side", "inp", None) in rows(r)



# mutation-testing kills (phase 1.5.4)

def test_request_passes_alternatives_priority_preempt_and_block():
    from vz.blocks import Service

    def urgent(block, e, port):
        a, b = block.model.pools["a"], block.model.pools["b"]
        yield block.request(e, alternatives=[a, b], priority=5, preempt=True)
        block.release(e)
        yield block.send(e)

    m = Model()
    a, b = m.add(ResourcePool("a", 1)), m.add(ResourcePool("b", 1))
    chain(m, Source("lo", 1.0, limit=2), Service("svc", alternatives=[a, b], delay=10.0, on_preempted="resume"), Sink("k0"))
    chain(m, Source("hi", 3.0, limit=1), Custom("c", urgent), Sink("k1"))
    r = m.run(until=30)
    assert (3.0, "preempt", 0, "svc", None, '{"by": 2}') in rows(r)
    assert (3.0, "seize", 2, "c", None, None) in rows(r)


def test_remove_an_entity_whose_process_already_ended():
    def keep(block, e, port):
        yield block.env.timeout(0)

    m = Model()
    c = Custom("c", keep)
    chain(m, Source("src", 1.0, limit=1), c, Sink("k"))
    at(m, 3.0, lambda: c.remove(c.contents[0]))
    r = m.run(until=5)
    assert (3.0, "drop", 0, "c", None, '{"reason": "removed"}') in rows(r)
    assert c._procs == {}


def test_params_include_start():
    m = Model()
    m.add(Custom("c", None, inputs=0, outputs=0, start=None))
    g = m.run(until=1).meta["graph"]["blocks"][0]
    assert set(g) >= {"process", "start", "inputs", "outputs"}


def test_default_request_does_not_preempt_and_finished_processes_are_forgotten():
    from vz.blocks import Service

    def ask(block, e, port):
        yield block.request(e, block.model.pools["p"], priority=9)
        block.release(e)
        yield block.send(e)

    m = Model()
    m.add(ResourcePool("p", 1))
    chain(m, Source("lo", 1.0, limit=1), Service("svc", m.pools["p"], 10.0, on_preempted="resume"), Sink("k0"))
    c = Custom("c", ask)
    chain(m, Source("hi", 2.0, limit=1), c, Sink("k1"))
    r = m.run(until=30)
    assert not rows(r, ("preempt",))
    assert c._procs == {}


def test_request_where():
    def proc(block, e, port):
        units = yield block.request(e, block.model.pools["p"], where=lambda u, e: u.index == 1)
        assert [u.index for u in units] == [1]
        block.release(e)
        yield block.send(e)

    m = Model()
    m.add(ResourcePool("p", 2))
    chain(m, Source("src", 1.0, limit=1), Custom("c", proc), Sink("k"))
    assert [u for _, u in rows(m.run(until=5), ("seize",), cols=("kind", "unit"))] == [1]


# create (F30)

def test_create_makes_a_root_entity_and_sends_it():
    from vz import Entity
    sent = []

    def order(block, e, port):
        ok = yield block.create(lambda: Entity(kind="po"), 1)
        sent.append(ok)
        yield block.send(e)

    m = Model()
    c = Custom("c", order, outputs=2)
    chain(m, Source("src", 1.0, limit=1), c, Sink("k"))
    m.connect(c.out1, m.add(Sink("po")).inp)
    r = m.run(until=5)
    assert [x for x in rows(r) if x[2] == 1] == [
        (1.0, "create", 1, "c", None, '{"attrs": {}, "type": "Entity"}'),
        (1.0, "exit", 1, "c", "out1", None), (1.0, "enter", 1, "po", "inp", None),
        (1.0, "destroy", 1, "po", None, None)]
    assert sent == [True]
    assert r.stats[("system", "", "created")].mean == 2


def test_create_from_a_start_process_with_an_rng_factory_and_blocking():
    from vz import Entity
    from vz.blocks import Delay

    def clock(block):
        for _ in range(2):
            yield block.env.timeout(1.0)
            yield block.create(lambda rng: Entity(r=rng.random()))

    m = Model()
    gen = Custom("gen", None, inputs=0, outputs=1, start=clock)
    m.add(gen)
    m.connect(gen.out, m.add(Delay("d", 5.0, capacity=1)).inp)
    m.connect(m.blocks["d"].out, m.add(Sink("k")).inp)
    r = m.run(until=10)
    assert (2.0, "block", 1, "gen", "out", '{"to": "d"}') in rows(r)
    assert [(t, e) for t, k, e, b, *_ in rows(r, ("enter",)) if b == "d"] == [(1.0, 0), (6.0, 1)]
