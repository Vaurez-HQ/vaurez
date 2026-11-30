import pytest

from helpers import at, events
from vz import Entity, Model, traced
from vz.blocks import Batch, Delay, Sink, Source, Unbatch
from vz.core.trace import Recorder
from vz.invariants import InvariantError, check

COLS = ("t", "kind", "entity", "block", "port", "data")
NEW = '{"attrs": {}, "type": "Entity"}'


def line(*blocks, n=3, ia=1.0, entity=Entity):
    m = Model()
    chain = [m.add(Source("src", ia, limit=n, entity=entity)), *(m.add(b) for b in blocks), m.add(Sink("sink"))]
    for a, b in zip(chain, chain[1:]):
        m.connect(a.out, b.inp)
    return m


def test_batch_unbatch_golden():
    r = line(Batch("b", 3), Delay("d", 1.0), Unbatch("u")).run(until=10)
    assert events(r, COLS) == [
        (1.0, "create", 0, "src", None, NEW), (1.0, "exit", 0, "src", "out", None), (1.0, "enter", 0, "b", "inp", None),
        (2.0, "create", 1, "src", None, NEW), (2.0, "exit", 1, "src", "out", None), (2.0, "enter", 1, "b", "inp", None),
        (3.0, "create", 2, "src", None, NEW), (3.0, "exit", 2, "src", "out", None), (3.0, "enter", 2, "b", "inp", None),
        (3.0, "batch", 0, "b", None, '{"into": 3}'),
        (3.0, "batch", 1, "b", None, '{"into": 3}'),
        (3.0, "batch", 2, "b", None, '{"into": 3}'),
        (3.0, "create", 3, "b", None, '{"attrs": {}, "members": [0, 1, 2], "type": "Entity"}'),
        (3.0, "exit", 3, "b", "out", None), (3.0, "enter", 3, "d", "inp", None),
        (4.0, "exit", 3, "d", "out", None), (4.0, "enter", 3, "u", "inp", None),
        (4.0, "unbatch", 0, "u", None, '{"from": 3}'),
        (4.0, "unbatch", 1, "u", None, '{"from": 3}'),
        (4.0, "unbatch", 2, "u", None, '{"from": 3}'),
        (4.0, "destroy", 3, "u", None, '{"unbatched": 3}'),
        (4.0, "exit", 0, "u", "out", None), (4.0, "enter", 0, "sink", "inp", None), (4.0, "destroy", 0, "sink", None, None),
        (4.0, "exit", 1, "u", "out", None), (4.0, "enter", 1, "sink", "inp", None), (4.0, "destroy", 1, "sink", None, None),
        (4.0, "exit", 2, "u", "out", None), (4.0, "enter", 2, "sink", "inp", None), (4.0, "destroy", 2, "sink", None, None),
    ]


def test_batch_timeout_releases_partial_batch():
    r = line(Batch("b", 3, timeout=1.5), Unbatch("u"), n=2).run(until=10)
    assert (2.5, "create", 2, "b", None, '{"attrs": {}, "members": [0, 1], "type": "Entity"}') in events(r, COLS)


def test_close_callable():
    r = line(Batch("b", close=lambda members, blk: len(members) == 2), Unbatch("u"), n=4).run(until=10)
    creates = [(t, d) for (t, k, e, b, p, d) in events(r, COLS) if k == "create" and b == "b"]
    assert [t for t, _ in creates] == [2.0, 4.0]


def test_permanent_destroys_members():
    r = line(Batch("b", 2, permanent=True), n=2).run(until=10)
    ev = events(r, COLS)
    assert (2.0, "destroy", 0, "b", None, '{"into": 2}') in ev
    assert (2.0, "destroy", 1, "b", None, '{"into": 2}') in ev
    assert (2.0, "create", 2, "b", None, '{"attrs": {}, "members": [], "type": "Entity"}') in ev
    assert r.stats[("system", "", "throughput")].mean == 1 / 10


class Box(Entity):
    weight = traced(1)


def test_on_batch_sets_weight_sum():
    def sum_weights(batch, members):
        batch.weight = sum(m.weight for m in members)
    r = line(Batch("b", 3, entity=Box, on_batch=sum_weights), Unbatch("u"), entity=Box).run(until=10)
    assert (3.0, "attr", 3, "b", None, '{"weight": 3}') in events(r, COLS)


def test_nested_batches_unbatch_one_level():
    r = line(Batch("b1", 2), Batch("b2", 2), Unbatch("u1"), Unbatch("u2"), n=4).run(until=10)
    ev = events(r, COLS)
    # inner batches 2 (members 0,1) and 5 (members 3,4) go into outer batch 6
    assert (4.0, "create", 6, "b2", None, '{"attrs": {}, "members": [2, 5], "type": "Entity"}') in ev
    assert [(e, d) for (_, k, e, b, _, d) in ev if k == "unbatch" and b == "u1"] == [(2, '{"from": 6}'), (5, '{"from": 6}')]
    assert [e for (_, k, e, b, _, _) in ev if k == "unbatch" and b == "u2"] == [0, 1, 3, 4]
    assert [e for (_, k, e, b, _, _) in ev if k == "destroy" and b == "sink"] == [0, 1, 3, 4]


def test_mean_in_batches_and_conservation_with_members_inside():
    m = line(Batch("b", 2), Delay("d", 4.0), Unbatch("u"), n=2)
    r = m.run(until=5)  # at t=5 members 0 and 1 are still inside batch 2 in d
    st = r.stats
    assert st[("system", "", "mean_in_batches")].mean == pytest.approx(2 * 3 / 5)
    assert st[("system", "", "destroyed")].mean == 0


def table(rows, blocks=("a", "b")):
    rec = Recorder()
    for i, (t, kind, e, b, data) in enumerate(rows):
        rec.add(0, i, t, kind, e, b, None, None, None, data)
    graph = {"blocks": [{"id": x, "capacity": None} for x in blocks], "connections": []}
    return rec.table({"until": 10, "warmup": 0.0, "replications": 1, "graph": graph})


BATCHED = [(1, "create", 0, "a", None), (1, "batch", 0, "a", {"into": 1}), (1, "create", 1, "a", None)]


def test_invariants_accept_members_inside_batches():
    check(table(BATCHED))
    check(table(BATCHED + [(2, "attr", 0, None, None)]))  # attr changes are not movement (F31)


@pytest.mark.parametrize("extra, msg", [
    ([(2, "exit", 0, "a", None)], "inside a batch"),
    ([(2, "unbatch", 0, "b", {"from": 1})], "unbatch"),
    ([(2, "exit", 1, "a", None), (2, "enter", 1, "b", None), (2, "destroy", 1, "b", None)], "members"),
    ([(2, "batch", 1, "b", {"into": 0})], "batch"),
])
def test_invariants_catch_batch_violations(extra, msg):
    with pytest.raises(InvariantError, match=msg):
        check(table(BATCHED + extra))


def test_batch_with_members_at_sink_raises():
    from vz import SimError
    with pytest.raises(SimError, match="unbatch first"):
        line(Batch("b", 2), n=2).run(until=10)
