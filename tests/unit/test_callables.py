import pytest

from vz import Entity, Model, dist
from vz.blocks import Batch, Combine, Delay, Hold, Queue, SelectOutput, Sink, Source, Split, Unbatch, Wait
from vz.core.callables import takes_rng
from vz.resources import ResourcePool


def test_takes_rng_by_required_positional_arity():
    assert not takes_rng(lambda e, t: 0, 2)
    assert takes_rng(lambda e, t, rng: 0, 2)
    assert not takes_rng(lambda e, t, k=1: 0, 2)  # defaults never receive the rng
    assert not takes_rng(lambda *a: 0, 2)
    assert not takes_rng(Entity, 0)  # classes never receive it
    assert not takes_rng(max, 2)
    assert takes_rng(lambda rng: Entity(), 0)


def run_line(*blocks, n=3, until=20, **src_kw):
    m = Model(seed=5)
    src = m.add(Source("src", 1.0, limit=n, **src_kw))
    prev = src.out
    for b in blocks:
        m.add(b)
        m.connect(prev, b.inp)
        prev = b.out if hasattr(b, "out") else b.outs[0]
    m.connect(prev, m.add(Sink("sink")).inp)
    return m, m.run(until=until)


def test_every_callable_site_can_take_the_rng():
    seen = []
    ok = lambda rng: seen.append(rng.__class__.__name__ == "Random")
    blocks = [
        Delay("d", lambda e, t, rng: (ok(rng), rng.uniform(0.1, 0.2))[1]),
        SelectOutput("sel", choose=lambda e, b, rng: (ok(rng), 0)[1], n=1),
        Queue("q", discipline=lambda es, q, rng: (ok(rng), es[0])[1]),
        Wait("w", condition=lambda e, b, rng: (ok(rng), True)[1]),
        Hold("h", condition=lambda b, rng: (ok(rng), True)[1]),
        Delay("acc", 0.0, accept=lambda e, b, rng: (ok(rng), True)[1]),
        Batch("b", close=lambda ms, b, rng: (ok(rng), True)[1]),
        Unbatch("u"),
    ]
    run_line(*blocks, entity=lambda rng: (ok(rng), Entity())[1])
    assert len(seen) > 10 and all(seen)


def test_unit_attrs_split_clone_combine_need_and_on_full_take_the_rng():
    seen = []
    m = Model(seed=5)
    pool = m.add(ResourcePool("p", 2, unit_attrs=lambda i, rng: (seen.append("attrs"), {"skill": rng.random()})[1]))
    src = m.add(Source("src", 1.0, limit=2))
    sp = m.add(Split("sp", 1, clone=lambda o, i, rng: (seen.append("clone"), Entity())[1]))
    full = m.add(Delay("full", 0.0, accept=lambda e, b: False,
                       on_full=lambda e, b, rng: (seen.append("on_full"), "drop")[1]))
    cb = m.add(Combine("cb", need=lambda o, arrived, rng: (seen.append("need"), True)[1]))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, cb.inp)
    m.connect(sp.clones_out, full.inp)
    m.connect(full.out, cb.inp)
    m.connect(cb.out, m.add(Sink("k")).inp)
    m.run(until=10)
    assert {"attrs", "clone", "on_full", "need"} <= set(seen)
    assert all(isinstance(u.skill, float) for u in pool.units)


def test_rng_argument_reproduces_the_closure_over_model_rng():
    def build(sampler):
        m = Model(seed=9)
        src = m.add(Source("src", sampler(m)))
        m.connect(src.out, m.add(Sink("k")).inp)
        return m.run(until=50).trace

    old = build(lambda m: (lambda e, t: m.rng.expovariate(1.0)))
    new = build(lambda m: (lambda e, t, rng: rng.expovariate(1.0)))
    assert old.equals(new)
