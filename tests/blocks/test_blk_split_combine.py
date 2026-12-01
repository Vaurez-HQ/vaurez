"""Split and Combine on their own: clone creation and attributes, ports, blocking, the default
release rule in both arrival orders, clones that end elsewhere, need(), late clones, orphans,
two families at once, remove() of originals and clones, errors, params, reset."""
import pytest

from helpers import at, chain, rows
from vz import Entity, Model, SimError, traced
from vz.blocks import Combine, Delay, SelectOutput, Seize, Sink, Source, Split
from vz.resources import ResourcePool


class Part(Entity):
    color = traced("red")


def family(orig=5.0, branches=(3.0, 7.0), n=1, ia=1.0, need=None, clone=None, entity=Entity, branch_kw=None):
    """Split(len(branches)): original -> Delay orig -> Combine; clone i -> Delay branches[i] -> Combine."""
    m = Model()
    src = m.add(Source("src", ia, limit=n, entity=entity))
    sp = m.add(Split("split", len(branches), clone=clone))
    od = m.add(Delay("od", orig))
    cb = m.add(Combine("cb", need=need))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: (e.id - e.clone_of.id - 1), n=len(branches)))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, od.inp)
    m.connect(od.out, cb.inp)
    m.connect(sp.clones_out, sel.inp)
    for i, dt in enumerate(branches):
        d = m.add(Delay(f"c{i}", dt, **(branch_kw or {}).get(i, {})))
        m.connect(sel.outs[i], d.inp)
        m.connect(d.out, cb.inp)
    m.connect(cb.out, m.add(Sink("k")).inp)
    return m, sp, cb


def leaves(m, port, cb):
    """Wire `port` to cb through a router that always sends it away instead: statically the original
    can reach cb (so cb pairs with the Split), but at run time it ends elsewhere."""
    r = m.add(SelectOutput(f"route{len(m.blocks)}", choose=lambda e, b: 1, n=2))
    m.connect(port, r.inp)
    m.connect(r.outs[0], cb.inp)
    m.connect(r.outs[1], m.add(Sink(f"away{len(m.blocks)}")).inp)


def at_cb(r, kinds=("destroy", "exit")):
    return [(t, k, e, d) for t, k, e, b, p, d in rows(r, kinds) if b == "cb"]


# Split

def test_split_validation():
    for bad in (-1, 1.5, "2", True):
        with pytest.raises(ValueError, match="copies must be an int >= 0 or a callable"):
            Split("s", bad)


def test_split_creates_clones_with_copied_attrs_and_sends_by_port():
    m, sp, cb = family(entity=lambda: Part(color="blue"))
    r = m.run(until=20)
    assert [x for x in rows(r) if x[3] == "split"] == [
        (1.0, "enter", 0, "split", "inp", None),
        (1.0, "create", 1, "split", None, '{"attrs": {"color": "blue"}, "clone_of": 0, "type": "Part"}'),
        (1.0, "create", 2, "split", None, '{"attrs": {"color": "blue"}, "clone_of": 0, "type": "Part"}'),
        (1.0, "exit", 0, "split", "out", None),
        (1.0, "exit", 1, "split", "clones_out", None),
        (1.0, "exit", 2, "split", "clones_out", None),
    ]


def test_clone_callable_with_index_and_rng():
    m, sp, cb = family(entity=Part, clone=lambda o, i, rng: Part(color=f"c{i}"))
    r = m.run(until=20)
    assert [x[5] for x in rows(r, ("create",)) if x[3] == "split"] == [
        '{"attrs": {"color": "c0"}, "clone_of": 0, "type": "Part"}',
        '{"attrs": {"color": "c1"}, "clone_of": 0, "type": "Part"}']


def test_clone_factory_must_return_an_entity():
    m, sp, cb = family(clone=lambda o, i: "nope")
    with pytest.raises(SimError, match="not an Entity"):
        m.run(until=20)


def test_split_links_original_and_clones():
    seen = {}
    m, sp, cb = family()
    m.blocks["od"].on_enter = lambda e, b: seen.update(orig=[c.id for c in e.clones])
    m.blocks["c0"].on_enter = lambda e, b: seen.update(clone_of=e.clone_of.id)
    m.run(until=20)
    assert seen == {"orig": [1, 2], "clone_of": 0}


def test_split_holds_the_original_while_its_target_is_full():
    m = Model()
    sp = m.add(Split("split", 1))
    chain(m, Source("src", 1.0, limit=2), sp, Delay("d", 10.0, capacity=1), Sink("k"))
    m.connect(sp.clones_out, m.add(Sink("ck")).inp)
    r = m.run(until=30)
    # entity 2 (second original) is split at 2.0; its clone leaves, it waits in Split until 11.0
    assert (2.0, "block", 2, "split", "out", '{"to": "d"}') in rows(r)
    assert (11.0, "exit", 2, "split", "out", None) in rows(r)
    assert r.stats[("block", "split", "mean_time")].mean == pytest.approx((0 + 9 + 0 + 0) / 4)


# Combine: default rule

def test_combine_releases_when_the_last_clone_arrives():
    m, sp, cb = family(orig=5.0, branches=(3.0, 7.0))
    r = m.run(until=20)
    assert at_cb(r) == [(8.0, "destroy", 1, '{"combined_into": 0}'), (8.0, "destroy", 2, '{"combined_into": 0}'),
                        (8.0, "exit", 0, None)]


def test_combine_releases_when_the_original_arrives_last():
    m, sp, cb = family(orig=9.0, branches=(3.0, 7.0))
    assert at_cb(m.run(until=20))[-1] == (10.0, "exit", 0, None)


def test_a_clone_that_ends_elsewhere_no_longer_counts():
    drop = {1: {"accept": lambda e, b: False, "on_full": "drop"}}
    m, sp, cb = family(orig=5.0, branches=(3.0, 7.0), branch_kw=drop)
    r = m.run(until=20)
    assert (1.0, "drop", 2, "c1", "inp", '{"from": "sel"}') in rows(r)
    assert at_cb(r)[-1] == (6.0, "exit", 0, None)


def test_removing_a_waiting_clone_releases_a_waiting_original():
    m, sp, cb = family(orig=2.0, branches=(3.0, 9.0))
    c1 = m.blocks["c1"]
    at(m, 5.0, lambda: c1.remove(c1.contents[0]))  # clone 2 dies at 5.0; original and clone 1 wait
    assert at_cb(m.run(until=20))[-1] == (5.0, "exit", 0, None)


# Combine: need, late clones, orphans

def test_need_releases_early_and_late_clones_pass_through():
    seen = []
    m, sp, cb = family(orig=5.0, branches=(3.0, 7.0),
                       need=lambda o, arrived, rng: (seen.append([c.id for c in arrived]), len(arrived) >= 1)[1])
    r = m.run(until=20)
    assert seen == [[1]]
    assert at_cb(r) == [(6.0, "destroy", 1, '{"combined_into": 0}'), (6.0, "exit", 0, None), (8.0, "exit", 2, None)]


def test_orphans_waiting_and_arriving_late():
    m = Model()
    src, sp = m.add(Source("src", 1.0, limit=1)), m.add(Split("split", 2))
    cb = m.add(Combine("cb"))
    gone = m.add(Delay("gone", 4.0))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, gone.inp)
    leaves(m, gone.out, cb)  # the original never comes to cb
    sel = m.add(SelectOutput("sel", choose=lambda e, b: e.id - 1, n=2))
    m.connect(sp.clones_out, sel.inp)
    for i, dt in enumerate((1.0, 9.0)):
        d = m.add(Delay(f"c{i}", dt))
        m.connect(sel.outs[i], d.inp)
        m.connect(d.out, cb.inp)
    m.connect(cb.out, m.add(Sink("k")).inp)
    r = m.run(until=20)
    orphan = '{"clone_of": 0, "reason": "orphan"}'
    # clone 1 waits from 2.0 and is destroyed when the original ends at 5.0; clone 2 on arrival at 10.0
    assert at_cb(r, ("destroy",)) == [(5.0, "destroy", 1, orphan), (10.0, "destroy", 2, orphan)]
    assert r.stats[("block", "cb", "mean_contents")].mean == pytest.approx(3.0 / 20)


def test_removing_a_waiting_original_orphans_its_waiting_clones():
    m, sp, cb = family(orig=1.0, branches=(3.0, 9.0))
    at(m, 5.0, lambda: cb.remove(cb.contents[0]))  # original (arrived 2.0); clone 1 waits since 4.0
    r = m.run(until=20)
    assert at_cb(r, ("drop", "destroy")) == [(5.0, "drop", 0, '{"reason": "removed"}'),
                                             (5.0, "destroy", 1, '{"clone_of": 0, "reason": "orphan"}'),
                                             (10.0, "destroy", 2, '{"clone_of": 0, "reason": "orphan"}')]


# Combine: other entities, families, errors

def test_plain_entities_pass_through():
    m = Model()
    chain(m, Source("src", 1.0, limit=2), Combine("cb"), Sink("k"))
    r = m.run(until=5)
    assert [(t, e) for t, k, e, b, *_ in rows(r, ("exit",)) if b == "cb"] == [(1.0, 0), (2.0, 1)]


def test_two_families_at_once_do_not_mix():
    m, sp, cb = family(orig=5.0, branches=(1.0,), n=2, ia=0.5)
    r = m.run(until=20)
    assert at_cb(r, ("destroy",)) == [(5.5, "destroy", 1, '{"combined_into": 0}'),
                                      (6.0, "destroy", 3, '{"combined_into": 2}')]


def test_a_clone_holding_units_cannot_be_combined():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    src, sp, cb = m.add(Source("src", 1.0, limit=1)), m.add(Split("split", 1)), m.add(Combine("cb"))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, cb.inp)
    sz = m.add(Seize("sz", p))
    m.connect(sp.clones_out, sz.inp)
    m.connect(sz.out, cb.inp)
    m.connect(cb.out, m.add(Sink("k")).inp)
    with pytest.raises(SimError, match="combined while holding"):
        m.run(until=5)


# params and reset

def test_params_and_replication_reset():
    need = lambda o, a: True
    m, sp, cb = family(need=need, n=2)
    r = m.run(until=30, replications=2)
    g = {b["id"]: b for b in r.meta["graph"]["blocks"]}
    assert (g["split"]["copies"], g["split"]["clone"], g["cb"]["need"] is not None) == (2, None, True)
    assert rows(r, rep=0) == rows(r, rep=1)


def test_two_waiting_clones_are_both_orphaned_when_the_original_ends():
    m = Model()
    src, sp, cb = m.add(Source("src", 1.0, limit=1)), m.add(Split("split", 2)), m.add(Combine("cb"))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, m.add(Delay("gone", 4.0)).inp)
    leaves(m, m.blocks["gone"].out, cb)
    m.connect(sp.clones_out, cb.inp)  # both clones wait at cb from 1.0
    m.connect(cb.out, m.add(Sink("k")).inp)
    r = m.run(until=10)
    assert [(t, e) for t, k, e, d in at_cb(r, ("destroy",))] == [(5.0, 1), (5.0, 2)]


def test_an_orphan_holding_units_raises():
    m = Model()
    p = m.add(ResourcePool("p", 1))
    src, sp, cb = m.add(Source("src", 1.0, limit=1)), m.add(Split("split", 1)), m.add(Combine("cb"))
    m.connect(src.out, sp.inp)
    leaves(m, sp.out, cb)  # the original ends at once
    sz = m.add(Seize("sz", p))
    m.connect(sp.clones_out, sz.inp)
    m.connect(sz.out, cb.inp)
    m.connect(cb.out, m.add(Sink("k")).inp)
    with pytest.raises(SimError, match="orphan .* destroyed while holding"):
        m.run(until=5)


def test_remove_a_waiting_clone_or_a_passing_entity_from_combine():
    m, sp, cb = family(orig=9.0, branches=(3.0, 1.0))
    at(m, 5.0, lambda: cb.remove(next(e for e in cb.contents if e.id == 1)))  # clone 1 waits since 4.0
    r = m.run(until=20)
    assert (5.0, "drop", 1, "cb", None, '{"reason": "removed"}') in rows(r)
    assert at_cb(r)[-1] == (10.0, "exit", 0, None)  # clone 2 arrived at 2.0, clone 1 no longer counts
    m = Model()
    cb = Combine("cb")
    chain(m, Source("src", 1.0, limit=1), cb, Delay("d", 10.0, capacity=1), Sink("k"))
    m.add(Source("s2", 2.0, limit=1))
    m.connect(m.blocks["s2"].out, cb.inp)
    at(m, 3.0, lambda: cb.remove(cb.contents[0]))  # a plain entity blocked on its way out
    assert (3.0, "drop", 1, "cb", None, '{"reason": "removed"}') in rows(m.run(until=20))



# mutation-testing kills (phase 1.5.4)

def test_clone_callable_gets_the_original_and_the_rng():
    seen = []
    m, sp, cb = family(entity=lambda: Part(color="blue"),
                       clone=lambda o, i, rng: (seen.append((o.color, rng is not None)), Part(color=o.color))[1])
    m.run(until=20)
    assert seen == [("blue", True), ("blue", True)]


def test_need_gets_the_original_and_the_rng():
    seen = []
    m, sp, cb = family(need=lambda o, arrived, rng: (seen.append((o.id, rng is not None)), True)[1])
    m.run(until=20)
    assert seen and all(s == (0, True) for s in seen)


def test_no_combine_state_is_left_after_orphans_and_families():
    m, sp, cb = family(orig=1.0, branches=(3.0, 9.0))
    at(m, 5.0, lambda: cb.remove(cb.contents[0]))
    m.run(until=20)
    assert cb._waiting == {}
    m = Model()
    src, sp2, cb2 = m.add(Source("src", 1.0, limit=1)), m.add(Split("split", 2)), m.add(Combine("cb"))
    m.connect(src.out, sp2.inp)
    m.connect(sp2.out, m.add(Delay("gone", 4.0)).inp)
    m.connect(m.blocks["gone"].out, m.add(Sink("away")).inp)
    m.connect(sp2.clones_out, cb2.inp)
    m.connect(cb2.out, m.add(Sink("k")).inp)
    m.run(until=10)
    assert cb2._waiting == {} and cb2.contents == []


def test_split_default_is_one_clone():
    m = Model()
    sp = m.add(Split("split"))
    chain(m, Source("src", 1.0, limit=1), sp, Sink("k"))
    m.connect(sp.clones_out, m.add(Sink("ck")).inp)
    assert len(rows(m.run(until=5), ("create",))) == 2


# copies as a count per entity (F23)

def counted(copies, n=3):
    m = Model()
    src = m.add(Source("src", 1.0, limit=n, entity=lambda: Part(color="x")))
    sp, cb = m.add(Split("split", copies)), m.add(Combine("cb"))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, cb.inp)
    m.connect(sp.clones_out, cb.inp)
    m.connect(cb.out, m.add(Sink("k")).inp)
    return m


def test_copies_zero_sends_only_the_original_through_combine():
    r = counted(0).run(until=10)
    assert not [x for x in rows(r, ("create",)) if x[3] == "split"]
    assert [(t, e) for t, k, e, b, *_ in rows(r, ("destroy",))] == [(1.0, 0), (2.0, 1), (3.0, 2)]


def test_copies_callable_per_entity_with_or_without_rng():
    def creates(r):
        return [e for t, k, e, b, p, d in rows(r, ("create",)) if b == "split"]

    r = counted(lambda e: e.id % 3).run(until=10)  # originals 0, 1, 3: 0, 1, 0 clones
    assert creates(r) == [2]
    seen = []
    r = counted(lambda e, rng: (seen.append(rng is not None), 1)[1], n=2).run(until=10)
    assert seen == [True, True] and len(creates(r)) == 2
    assert next(b for b in r.meta["graph"]["blocks"] if b["id"] == "split")["copies"] is not None


@pytest.mark.parametrize("bad", [-1, 1.5, None])
def test_copies_callable_must_return_an_int_at_least_zero(bad):
    with pytest.raises(SimError, match="copies returned"):
        counted(lambda e: bad).run(until=5)
