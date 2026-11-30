"""Batch and Unbatch on their own: closing by size, close callable, and timeout (stale timers),
permanent batches, entity factory and on_batch, blocking, remove(), nesting, pass-through,
member order, params, reset."""
import pytest

from helpers import at, chain, rows
from vz import Entity, Model, SimError, dist, traced
from vz.blocks import Batch, Delay, Seize, Sink, Source, Unbatch
from vz.resources import ResourcePool


class Pallet(Entity):
    weight = traced(0)


def line(*blocks, n=3, ia=1.0, until=30, reps=1, seed=0):
    m = Model(seed=seed)
    chain(m, Source("src", ia, limit=n), *blocks, Sink("k"))
    return m.run(until=until, replications=reps)


def batches(r, b="b"):
    import json
    return [(t, e, json.loads(d)["members"]) for t, k, e, blk, p, d in rows(r, ("create",)) if blk == b]


# Batch validation

def test_batch_needs_a_rule_and_an_int_size():
    with pytest.raises(ValueError, match="at least one of size, close, or timeout"):
        Batch("b")
    for bad in (0, 2.0, "3"):
        with pytest.raises(ValueError, match="size must be an int >= 1"):
            Batch("b", bad)


# closing rules

def test_size_closes_and_members_keep_arrival_order():
    # ids are global: the batch closed at 2.0 takes id 2, so the next arrivals are 3, 4, 6
    r = line(Batch("b", 2), Unbatch("u"), n=5)
    assert batches(r) == [(2.0, 2, [0, 1]), (4.0, 5, [3, 4])]
    assert [e for t, k, e, blk, *_ in rows(r, ("destroy",)) if blk == "k"] == [0, 1, 3, 4]


def test_close_callable_with_and_without_rng():
    r = line(Batch("b", close=lambda ms, b: sum(m.id for m in ms) >= 3), Unbatch("u"), n=5)
    assert [m for _, _, m in batches(r)] == [[0, 1, 2], [4], [6]]
    r = line(Batch("b", close=lambda ms, b, rng: len(ms) == 2), Unbatch("u"), n=4)
    assert [m for _, _, m in batches(r)] == [[0, 1], [3, 4]]


def test_timeout_closes_a_partial_batch_counted_from_the_first_member():
    r = line(Batch("b", 3, timeout=1.5), Unbatch("u"), n=2)
    assert batches(r) == [(2.5, 2, [0, 1])]


def test_a_stale_timeout_does_not_close_the_next_batch():
    # [0, 1] closes by size at 2.0; its timer (due 3.5) must not cut the next batch [3, 4] short
    r = line(Batch("b", 2, timeout=2.5), Unbatch("u"), n=4)
    assert batches(r) == [(2.0, 2, [0, 1]), (4.0, 5, [3, 4])]


def test_timeout_forms():
    a = line(Batch("b", 10, timeout=dist.uniform(1, 3)), Unbatch("u"), n=4, seed=2)
    b = line(Batch("b", 10, timeout=lambda e, t, rng: rng.uniform(1, 3)), Unbatch("u"), n=4, seed=2)
    assert batches(a) == batches(b)
    r = line(Batch("b", 10, timeout=lambda first, t: 0.5 + first.id), Unbatch("u"), n=3, ia=2.0)
    # 0 alone (timer 0.5); then 2 arrives at 4.0 with a 2.5 timer, and 3 joins at 6.0 before it fires
    assert [(t, m) for t, _, m in batches(r)] == [(2.5, [0]), (6.5, [2, 3])]


def test_size_one_batches_every_entity():
    r = line(Batch("b", 1), Unbatch("u"), n=2)
    assert [m for _, _, m in batches(r)] == [[0], [2]]


# permanent, factory, on_batch

def test_permanent_destroys_members_and_the_batch_is_a_new_entity():
    r = line(Batch("b", 2, permanent=True), n=2)
    assert rows(r, ("destroy",))[:2] == [(2.0, "destroy", 0, "b", None, '{"into": 2}'),
                                         (2.0, "destroy", 1, "b", None, '{"into": 2}')]
    assert batches(r) == [(2.0, 2, [])]
    assert (2.0, "destroy", 2, "k", None, None) in rows(r)


def test_permanent_batch_refuses_a_member_holding_units():
    m = Model()
    p = m.add(ResourcePool("p", 2))
    chain(m, Source("src", 1.0, limit=2), Seize("sz", p), Batch("b", 2, permanent=True), Sink("k"))
    with pytest.raises(SimError, match="destroyed in a permanent batch while holding"):
        m.run(until=10)


def test_entity_factory_and_on_batch():
    seen = []

    def weigh(batch, members):
        seen.append([m.id for m in members])
        batch.weight = 10 * len(members)

    r = line(Batch("b", 2, entity=Pallet, on_batch=weigh), Unbatch("u"), n=2)
    assert seen == [[0, 1]]
    assert (2.0, "attr", 2, "b", None, '{"weight": 20}') in rows(r)
    assert '"type": "Pallet"' in rows(r, ("create",))[2][5]


# blocking and capacity

def test_a_closed_batch_waits_inside_while_downstream_is_full():
    r = line(Batch("b", 1), Delay("d", 5.0, capacity=1), Unbatch("u"), n=2)
    # batch 3 (holding entity 2) closes at 2.0 and waits until d frees at 6.0
    assert (2.0, "block", 3, "b", "out", '{"to": "d"}') in rows(r)
    assert (6.0, "enter", 3, "d", "inp", None) in rows(r)


def test_capacity_counts_waiting_members():
    r = line(Batch("b", 3, capacity=2, on_full="drop"), Unbatch("u"), n=3)
    assert (3.0, "drop", 2, "b", "inp", '{"from": "src"}') in rows(r)


# remove()

def test_remove_a_waiting_member_shrinks_the_batch():
    m = Model()
    b = Batch("b", 3, timeout=10.0)
    chain(m, Source("src", 1.0, limit=3), b, Unbatch("u"), Sink("k"))
    at(m, 2.5, lambda: b.remove(next(e for e in b.contents if e.id == 0)))
    r = m.run(until=30)
    assert (2.5, "drop", 0, "b", None, '{"reason": "removed"}') in rows(r)
    assert batches(r) == [(11.0, 3, [1, 2])]  # never reaches 3; the timer from entity 0 still closes it


def test_dropping_a_batch_with_members_raises():
    m = Model()
    b = Batch("b", 1)
    chain(m, Source("src", 1.0, limit=1), b, Delay("d", 5.0), Unbatch("u"), Sink("k"))
    d = m.blocks["d"]
    at(m, 2.0, lambda: d.remove(d.contents[0]))
    with pytest.raises(SimError, match="with members inside; unbatch first"):
        m.run(until=10)


# Unbatch

def test_unbatch_passes_a_plain_entity_through():
    r = line(Unbatch("u"), n=1)
    assert rows(r)[2:5] == [(1.0, "enter", 0, "u", "inp", None), (1.0, "exit", 0, "u", "out", None),
                            (1.0, "enter", 0, "k", "inp", None)]


def test_unbatch_is_one_level_per_block():
    r = line(Batch("b", 2), Batch("bb", 1), Unbatch("u1"), Unbatch("u2"), n=2)
    unb = [(e, blk) for t, k, e, blk, *_ in rows(r, ("unbatch",))]
    assert unb == [(2, "u1"), (0, "u2"), (1, "u2")]


def test_unbatched_members_queue_in_unbatch_when_downstream_is_full():
    r = line(Batch("b", 2), Unbatch("u"), Delay("d", 5.0, capacity=1), n=2)
    assert (2.0, "block", 1, "u", "out", '{"to": "d"}') in rows(r)
    assert [(t, e) for t, k, e, blk, *_ in rows(r, ("enter",)) if blk == "d"] == [(2.0, 0), (7.0, 1)]


def test_remove_a_member_waiting_in_unbatch():
    m = Model()
    u = Unbatch("u")
    chain(m, Source("src", 1.0, limit=2), Batch("b", 2), u, Delay("d", 5.0, capacity=1), Sink("k"))
    at(m, 3.0, lambda: u.remove(u.contents[0]))
    r = m.run(until=30)
    assert rows(r, ("drop",)) == [(3.0, "drop", 1, "u", None, '{"reason": "removed"}')]


def test_mean_in_batches_stat():
    st = line(Batch("b", 2), Delay("d", 4.0), Unbatch("u"), n=2, until=10).stats
    # members 0 and 1 are inside the batch from 2.0 to 6.0
    assert st[("system", "", "mean_in_batches")].mean == pytest.approx(0.8)


# params and reset

def test_params_and_replication_reset():
    r = line(Batch("b", 2, timeout=5.0, permanent=False, entity=Pallet), Unbatch("u"), n=4, reps=2)
    b = next(x for x in r.meta["graph"]["blocks"] if x["id"] == "b")
    assert (b["size"], b["timeout"], b["permanent"], b["entity"].endswith("Pallet")) == (2, 5.0, False, True)
    assert rows(r, rep=0) == rows(r, rep=1)


def test_a_timeout_with_every_member_removed_closes_nothing():
    m = Model()
    b = Batch("b", 3, timeout=5.0)
    chain(m, Source("src", 1.0, limit=1), b, Unbatch("u"), Sink("k"))
    at(m, 2.0, lambda: b.remove(b.contents[0]))
    assert batches(m.run(until=20)) == []



# mutation-testing kills (phase 1.5.4)

def test_exact_batch_and_unbatch_rows_and_params():
    r = line(Batch("b", 2, close=None, on_batch=None), Unbatch("u"), n=2)
    assert (2.0, "create", 2, "b", None, '{"attrs": {}, "members": [0, 1], "type": "Entity"}') in rows(r)
    assert (2.0, "destroy", 2, "u", None, '{"unbatched": 2}') in rows(r)
    b = next(x for x in r.meta["graph"]["blocks"] if x["id"] == "b")
    assert set(b) >= {"size", "close", "timeout", "permanent", "entity", "on_batch"}


def test_close_gets_the_block_and_the_rng_and_members_can_change_attrs_while_batched():
    seen = []
    r = line(Batch("b", close=lambda ms, b, rng: (seen.append((b.id, rng is b.model.rng)), len(ms) == 2)[1],
                   on_batch=lambda batch, ms: [setattr(m, "color", "x") for m in ms]),
             Unbatch("u"), n=2, ent=None) if False else None
    m = Model()
    b = Batch("b", close=lambda ms, b, rng: (seen.append((b.id, rng is b.model.rng)), len(ms) == 2)[1],
              on_batch=lambda batch, ms: [setattr(x, "color", "x") for x in ms])
    chain(m, Source("src", 1.0, limit=2, entity=Pallet), b, Unbatch("u"), Sink("k"))
    r = m.run(until=10)
    assert set(seen) == {("b", True)}
    pallet_attr = [x for x in rows(r, ("attr",))]
    assert pallet_attr == []  # Pallet has weight only; color is not traced


def test_a_batched_member_attr_change_is_recorded_without_a_block():
    class P(Entity):
        tag = traced("")
    m = Model()
    chain(m, Source("src", 1.0, limit=2, entity=P),
          Batch("b", 2, on_batch=lambda batch, ms: [setattr(x, "tag", "in") for x in ms]), Unbatch("u"), Sink("k"))
    r = m.run(until=10)
    assert (2.0, "attr", 0, None, None, '{"tag": "in"}') in rows(r)


def test_unbatch_leaves_the_batch_empty():
    got = []
    m = Model()
    u = Unbatch("u", on_exit=lambda e, blk: got.append(e.id))
    chain(m, Source("src", 1.0, limit=2), Batch("b", 2, on_batch=lambda batch, ms: got.append(batch)), u, Sink("k"))
    m.run(until=10)
    assert got[0].members == [] and got[0].block is None
