import pytest

from helpers import events
from vz import Entity, Model, traced
from vz.blocks import Combine, Delay, SelectOutput, Sink, Source, Split
from vz.core.trace import Recorder
from vz.invariants import InvariantError, check

COLS = ("t", "kind", "entity", "block", "data")


def fork_join(orig_delay=5.0, branch=(3.0, 7.0), branch_kw=({}, {}), need=None, entity=Entity, clone=None):
    """Split(2): original -> Delay -> Combine; clone i -> Delay branch[i] -> Combine."""
    m = Model()
    src = m.add(Source("src", 1.0, limit=1, entity=entity))
    sp = m.add(Split("split", 2, clone=clone))
    od = m.add(Delay("od", orig_delay))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: e.id - e.clone_of.id - 1, n=2))
    cb = m.add(Combine("combine", need=need))
    k = m.add(Sink("sink"))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, od.inp)
    m.connect(od.out, cb.inp)
    m.connect(sp.clones_out, sel.inp)
    for i, (dt, kw) in enumerate(zip(branch, branch_kw)):
        d = m.add(Delay(f"c{i}", dt, **kw))
        m.connect(sel.outs[i], d.inp)
        m.connect(d.out, cb.inp)
    m.connect(cb.out, k.inp)
    return m


def test_fork_join_releases_at_max_branch_time():
    ev = events(fork_join().run(until=20), COLS)
    assert (1.0, "create", 1, "split", '{"attrs": {}, "clone_of": 0, "type": "Entity"}') in ev
    assert (1.0, "create", 2, "split", '{"attrs": {}, "clone_of": 0, "type": "Entity"}') in ev
    assert [x for x in ev if x[0] == 8.0] == [
        (8.0, "exit", 2, "c1", None), (8.0, "enter", 2, "combine", None),
        (8.0, "destroy", 1, "combine", '{"combined_into": 0}'),
        (8.0, "destroy", 2, "combine", '{"combined_into": 0}'),
        (8.0, "exit", 0, "combine", None), (8.0, "enter", 0, "sink", None), (8.0, "destroy", 0, "sink", None),
    ]


def test_dropped_clone_no_longer_counts():
    drop = {"accept": lambda e, b: False, "on_full": "drop"}
    ev = events(fork_join(branch_kw=({}, drop)).run(until=20), COLS)
    assert (1.0, "drop", 2, "c1", '{"from": "sel"}') in ev
    assert (6.0, "exit", 0, "combine", None) in ev  # clone 1 arrived at 4, original at 6


def test_clone_destroyed_elsewhere_releases_waiting_original():
    m = Model()
    src = m.add(Source("src", 1.0, limit=1))
    sp = m.add(Split("split", 2))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: e.id - 1, n=2))
    cb = m.add(Combine("combine"))
    a, b = m.add(Delay("a", 3.0)), m.add(Delay("b", 7.0))
    k, elsewhere = m.add(Sink("sink")), m.add(Sink("elsewhere"))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, cb.inp)
    m.connect(sp.clones_out, sel.inp)
    m.connect(sel.outs[0], a.inp)
    m.connect(sel.outs[1], b.inp)
    m.connect(a.out, cb.inp)
    m.connect(b.out, elsewhere.inp)
    m.connect(cb.out, k.inp)
    ev = events(m.run(until=20), COLS)
    assert (8.0, "destroy", 2, "elsewhere", None) in ev
    assert (8.0, "exit", 0, "combine", None) in ev


def test_need_releases_on_first_clone():
    r = fork_join(need=lambda o, arrived: len(arrived) >= 1).run(until=20)
    ev = events(r, COLS)
    assert (6.0, "exit", 0, "combine", None) in ev
    assert (4.0, "destroy", 1, "combine", '{"combined_into": 0}') not in ev
    assert (6.0, "destroy", 1, "combine", '{"combined_into": 0}') in ev
    # the late clone is no longer counted and passes straight through
    assert (8.0, "exit", 2, "combine", None) in ev


def test_plain_entity_passes_through_combine():
    m = Model()
    src = m.add(Source("src", 1.0, limit=2))
    cb = m.add(Combine("combine"))
    m.connect(src.out, cb.inp)
    m.connect(cb.out, m.add(Sink("sink")).inp)
    ev = events(m.run(until=5), COLS)
    assert [e for (t, k, e, b, d) in ev if k == "destroy"] == [0, 1]


class Part(Entity):
    color = traced("red")


def test_clones_copy_traced_attrs_or_use_clone_callable():
    ev = events(fork_join(entity=lambda: Part(color="blue")).run(until=20), COLS)
    assert (1.0, "create", 1, "split", '{"attrs": {"color": "blue"}, "clone_of": 0, "type": "Part"}') in ev
    ev = events(fork_join(entity=Part, clone=lambda o, i: Part(color=f"c{i}")).run(until=20), COLS)
    assert (1.0, "create", 2, "split", '{"attrs": {"color": "c1"}, "clone_of": 0, "type": "Part"}') in ev


def test_invariant_clone_of_must_exist():
    rec = Recorder()
    rec.add(0, 0, 1.0, "create", 1, "a", None, None, None, {"clone_of": 0})
    t = rec.table({"until": 10, "warmup": 0.0, "replications": 1,
                   "graph": {"blocks": [{"id": "a", "capacity": None}], "connections": []}})
    with pytest.raises(InvariantError, match="clone"):
        check(t)


def orphan_model(orig_delay):
    """Original -> Delay orig_delay -> router -> Sink (never reaches Combine, though the router's unused
    out0 makes Combine reachable, so it pairs with the Split); clones -> Delay 3 / 7 -> Combine."""
    m = Model()
    src = m.add(Source("src", 1.0, limit=1))
    sp = m.add(Split("split", 2))
    od = m.add(Delay("od", orig_delay))
    gone = m.add(Sink("gone"))
    sel = m.add(SelectOutput("sel", choose=lambda e, b: e.id - e.clone_of.id - 1, n=2))
    cb = m.add(Combine("combine"))
    k = m.add(Sink("sink"))
    m.connect(src.out, sp.inp)
    m.connect(sp.out, od.inp)
    route = m.add(SelectOutput("route", choose=lambda e, b: 1, n=2))
    m.connect(od.out, route.inp)
    m.connect(route.outs[1], gone.inp)
    m.connect(sp.clones_out, sel.inp)
    for i, dt in enumerate((3.0, 7.0)):
        d = m.add(Delay(f"c{i}", dt))
        m.connect(sel.outs[i], d.inp)
        m.connect(d.out, cb.inp)
    m.connect(route.outs[0], cb.inp)
    m.connect(cb.out, k.inp)
    return m


def test_clone_arriving_after_original_ended_is_destroyed_as_orphan():
    ev = events(orphan_model(0.5).run(until=20), COLS)  # original destroyed at 1.5
    orphan = '{"clone_of": 0, "reason": "orphan"}'
    assert (4.0, "destroy", 1, "combine", orphan) in ev
    assert (8.0, "destroy", 2, "combine", orphan) in ev


def test_waiting_clone_is_destroyed_when_its_original_ends():
    ev = events(orphan_model(5.0).run(until=20), COLS)  # clone 1 waits from 4, original ends at 6
    orphan = '{"clone_of": 0, "reason": "orphan"}'
    assert [x for x in ev if x[0] == 6.0 and x[1] == "destroy"] == [
        (6.0, "destroy", 0, "gone", None), (6.0, "destroy", 1, "combine", orphan)]
    assert (8.0, "destroy", 2, "combine", orphan) in ev
