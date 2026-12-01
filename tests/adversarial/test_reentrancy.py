"""Part D: hooks and processes that act on the model from inside movement. Ledger: docs/adversarial/findings.md."""
import pytest

from helpers import chain
from vz import Entity, Model, SimError
from vz.blocks import (Batch, Combine, Custom, Delay, Hold, Queue, SelectOutput, Service, Sink, Source, Split,
                       Unbatch, Wait)
from vz.resources import ResourcePool


def remove_self(e, b):
    b.remove(e)


def lost(r):
    return r.stats[("system", "", "dropped")].mean


@pytest.mark.xfail(strict=True, reason="D05: remove() from on_enter crashes (KeyError, list.remove, self-interrupt)")
@pytest.mark.parametrize("make", ["delay", "select", "service", "hold"])
def test_remove_from_on_enter(make):
    m = Model()
    p = m.add(ResourcePool("p", 1))
    blk = {"delay": lambda: Delay("x", 2, on_enter=remove_self),
           "select": lambda: SelectOutput("x", probs=[1.0], on_enter=remove_self),
           "service": lambda: Service("x", p, 2, on_enter=remove_self),
           "hold": lambda: Hold("x", on_enter=remove_self)}[make]()
    chain(m, Source("s", 1, limit=3), blk, Sink("k"))
    assert lost(m.run(20)) == 3


def test_remove_from_on_enter_of_a_queue():
    r = chain_run(Source("s", 1, limit=3), Queue("q", on_enter=remove_self), Delay("d", 2, capacity=1), Sink("k"))
    assert lost(r) == 3


@pytest.mark.xfail(strict=True, reason="D05: on_exit removing the entity from the block it just entered crashes")
def test_remove_downstream_from_on_exit():
    m = Model()
    s, a, b, k = chain(m, Source("s", 1, limit=3), Delay("a", 1), Delay("b", 2), Sink("k"))
    a.on_exit = lambda e, blk: b.remove(e)
    assert lost(m.run(20)) == 3


@pytest.mark.xfail(strict=True, reason="D05: on_at_head removing the head crashes the queue pump")
def test_remove_from_on_at_head():
    r = chain_run(Source("s", 1, limit=3), Queue("q", on_at_head=remove_self), Delay("d", 2, capacity=1), Sink("k"))
    assert lost(r) == 3


@pytest.mark.xfail(strict=True, reason="D05: on_blocked removing the blocked entity interrupts its own process")
def test_remove_from_on_blocked():
    m = Model()
    s, d, d2, k = chain(m, Source("s", 1, limit=3), Delay("d", 1), Delay("d2", 5, capacity=1), Sink("k"))
    d.on_blocked = lambda e, sb, db: sb.remove(e)
    m.run(20)


def test_on_blocked_opening_the_gate_lets_it_through():
    m = Model()
    s, h, k = chain(m, Source("s", 1, limit=3), Hold("h", open=False), Sink("k"))
    s.on_blocked = lambda e, sb, db: h.open()
    assert m.run(20).stats[("block", "k", "entries")].mean == 3


def test_signal_from_on_enter():
    m = Model()
    w = Wait("w", condition=lambda e, b: len(b.contents) >= 2)
    chain(m, Source("s", 1, limit=6), Delay("d", 0.5, on_enter=lambda e, b: b.model.signal()), w, Sink("k"))
    assert m.run(20).stats[("block", "k", "entries")].mean == 5  # the last one waits for a partner


def test_close_and_open_from_on_exit():
    m = Model()
    s, h, d, k = chain(m, Source("s", 0, limit=5), Hold("h"), Delay("d", 1), Sink("k"))
    h.on_exit = lambda e, b: (b.close(), b.open())
    assert m.run(20).stats[("block", "k", "entries")].mean == 5


def test_send_from_on_enter_of_a_queue():
    """Defined: the entity leaves before the queue's pump sees it."""
    r = chain_run(Source("s", 1, limit=3), Queue("q", on_enter=lambda e, b: b.out.send(e)), Delay("d", 2), Sink("k"))
    assert r.stats[("block", "k", "entries")].mean == 3


def test_custom_removes_entities_everywhere():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    s = m.add(Source("s", 0.3, limit=40))
    q, sv, d, w, h = (m.add(x) for x in (Queue("q"), Service("sv", p, 1.5, capacity=2), Delay("d", 1, capacity=1),
                                          Wait("w", condition=lambda e, b: e.id % 3 == 0), Hold("h")))
    sp, cb = m.add(Split("sp", 2)), m.add(Combine("cb"))
    for a, b in ((s.out, q.inp), (q.out, sv.inp), (sv.out, sp.inp), (sp.out, cb.inp), (sp.clones_out, d.inp),
                 (d.out, cb.inp), (cb.out, w.inp), (w.out, h.inp), (h.out, m.add(Sink("k")).inp)):
        m.connect(a, b)

    def killer(blk):
        i = 0
        while True:
            yield blk.env.timeout(0.7)
            i += 1
            for b in (q, sv, d, w, cb):
                if b.contents:
                    b.remove(b.contents[i % len(b.contents)])
    m.add(Custom("killer", None, inputs=0, outputs=0, start=killer))
    m.run(100)  # invariants via conftest


def test_custom_removes_unbatched_member_while_blocked():
    m = Model()
    s, b, u, d, k = chain(m, Source("s", 1, limit=4), Batch("b", 2), Unbatch("u"), Delay("d", 5, capacity=1), Sink("k"))

    def killer(blk):
        yield blk.env.timeout(2.5)  # the batch of 2 opened at t=2; one member waits behind d
        u.remove(u.contents[-1])
    m.add(Custom("killer", None, inputs=0, outputs=0, start=killer))
    assert lost(m.run(30)) == 1


@pytest.mark.xfail(strict=True, reason="D10: sending an entity twice fails with a raw list.remove ValueError")
def test_custom_sending_twice_is_a_clear_error():
    def proc(b, e, port):
        b.send(e)
        yield b.send(e)
    with pytest.raises(SimError, match="c: "):
        chain_run(Source("s", 1, limit=1), Custom("c", proc), Sink("k"))


@pytest.mark.xfail(strict=True, reason="D10: sending another block's entity fails with a raw ValueError")
def test_custom_sending_a_foreign_entity_is_a_clear_error():
    m = Model()
    d = Delay("d", 100)

    def proc(b, e, port):
        yield b.env.timeout(0.5)
        yield b.send(d.contents[0])
    s, so = m.add(Source("s", 1, limit=2)), m.add(SelectOutput("so", choose=lambda e, b: e.id % 2, n=2))
    m.add(d)
    c = m.add(Custom("c", proc))
    m.connect(s.out, so.inp)
    m.connect(so.outs[0], d.inp)
    m.connect(so.outs[1], c.inp)
    m.connect(d.out, m.add(Sink("k2")).inp)
    m.connect(c.out, m.add(Sink("k")).inp)
    with pytest.raises(SimError, match="c: "):
        m.run(20)


@pytest.mark.xfail(strict=True, reason="D11: a factory returning a live entity corrupts the trace")
def test_factory_returning_a_live_entity_is_refused():
    shared = Entity()
    m = Model()
    chain(m, Source("s", 1, limit=2, entity=lambda: shared), Delay("d", 5), Sink("k"))
    with pytest.raises(SimError, match="s: "):
        m.run(20)


def test_custom_process_that_never_sends_keeps_the_entity():
    r = chain_run(Source("s", 1, limit=3), Custom("c", lambda b, e, p: iter(())), Sink("k"))
    assert r.stats[("block", "c", "entries")].mean == 3
    assert r.stats[("block", "k", "entries")].mean == 0


@pytest.mark.xfail(strict=True, reason="D19: a process that is not a generator fails with a cryptic TypeError")
@pytest.mark.parametrize("proc", [lambda b, e, p: None, lambda b, e, p: iter([5])])
def test_bad_custom_process_is_a_clear_error(proc):
    with pytest.raises(SimError, match="c: "):
        chain_run(Source("s", 1, limit=1), Custom("c", proc), Sink("k"))


def chain_run(*blocks, until=20):
    m = Model()
    chain(m, *blocks)
    return m.run(until)
