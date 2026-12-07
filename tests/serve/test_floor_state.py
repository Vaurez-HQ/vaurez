"""The floor part of the replay state: where each entity stands and walks, row by row."""
import copy
import runpy
from pathlib import Path

import pytest

from vz import Model
from vz.blocks import Batch, Delay, Move, Queue, Sink, Source, Split, Unbatch
from vz.serve.state import Index, apply, new_state
from vz.space import Space

ROOT = Path(__file__).parents[2]
META = {"graph": {"blocks": [{"id": "src", "place": "door"}, {"id": "walk"}, {"id": "q", "place": "line"},
                             {"id": "room", "place": "ward"}, {"id": "plain"}],
                  "space": {"places": [{"id": "door", "kind": "point"}, {"id": "line", "kind": "line"},
                                       {"id": "ward", "kind": "area"}]}}}


def play(rows):
    s = new_state(META)
    for i, (t, kind, e, b, *data) in enumerate(rows):
        apply(s, (i, t, kind, e, b, None, None, None, data[0] if data else None))
    return s["floor"]


def created(e, b="src", **data):
    return (0, "create", e, b, {"type": "Job", "attrs": {"n": e}, **data})


def test_static_facts_and_no_floor_without_a_space():
    f = new_state(META)["floor"]
    assert f["of"] == {"src": "door", "q": "line", "room": "ward"} and f["lines"] == ["line"]
    assert "floor" not in new_state({"graph": {"blocks": []}})


def test_created_at_its_place_with_the_lowest_free_slot():
    f = play([created(0), created(1), created(2), (1, "exit", 1, "src"), (1, "drop", 1, "src"), created(3)])
    assert f["at"] == {"0": "door", "2": "door", "3": "door"}
    assert f["slot"] == {"0": 0, "2": 2, "3": 1} and f["used"]["door"] == {"0": "0", "2": "2", "1": "3"}
    assert f["ent"]["0"] == ["Job", {"n": 0}, 0, 0] and "1" not in f["ent"]


def test_attr_rows_update_the_entity():
    f = play([created(0), (1, "attr", 0, "src", {"n": 9, "colour": "red"})])
    assert f["ent"]["0"] == ["Job", {"n": 9, "colour": "red"}, 0, 0]


def test_a_walk_reserves_its_slot_and_ends_at_the_exit():
    walk = {"from": "door", "to": "ward", "paths": ["p1"], "length": 10.0, "time": 5.0}
    rows = [created(0), (1, "exit", 0, "src"), (1, "enter", 0, "walk"), (1, "move", 0, "walk", walk)]
    f = play(rows)
    assert f["at"] == {"0": "ward"} and f["key"] == {"0": 6.0} and f["slot"] == {"0": 0}
    assert f["walk"]["0"] == [1, 5.0, "door", "ward", ["p1"], "walk", None, 0] and f["used"]["door"] == {}
    f = play(rows + [(6, "exit", 0, "walk"), (6, "enter", 0, "room")])
    assert f["walk"] == {} and f["at"] == {"0": "ward"} and f["slot"] == {"0": 0} and f["key"] == {"0": 6.0}


def test_a_walk_cut_short_stays_where_it_stopped_and_frees_its_slot():
    walk = {"from": "door", "to": "ward", "paths": ["p1"], "length": 10.0, "time": 5.0}
    f = play([created(0), (1, "exit", 0, "src"), (1, "enter", 0, "walk"), (1, "move", 0, "walk", walk),
              (3, "exit", 0, "walk"), (3, "enter", 0, "plain")])
    assert f["walk"]["0"][6] == 3 and f["at"] == {} and f["slot"] == {} and f["used"]["ward"] == {}
    back = {"from": {"path": "p1", "at": 4.0}, "to": "door", "paths": ["p1"], "length": 4.0, "time": 2.0}
    f = play([created(0), (1, "exit", 0, "src"), (1, "enter", 0, "walk"), (1, "move", 0, "walk", walk),
              (3, "exit", 0, "walk"), (3, "enter", 0, "walk"), (3, "move", 0, "walk", back)])
    assert f["walk"]["0"][:4] == [3, 2.0, {"path": "p1", "at": 4.0}, "door"] and f["at"] == {"0": "door"}


def test_an_entity_knows_when_it_was_created_and_entered_its_block():
    f = play([(2, "create", 0, "src", {"type": "Job", "attrs": {}}), (5, "exit", 0, "src"), (5, "enter", 0, "plain"), (7, "block", 0, "plain")])
    assert f["ent"]["0"][2:] == [2, 5]


def test_a_line_keeps_order_by_key_and_takes_no_slot():
    f = play([created(0), created(1), (2, "exit", 1, "src"), (2, "enter", 1, "q"), (3, "exit", 0, "src"), (3, "enter", 0, "q")])
    assert f["at"] == {"0": "line", "1": "line"} and f["key"] == {"1": 2, "0": 3} and f["slot"] == {}


def test_entering_an_unplaced_block_changes_nothing_and_a_jump_moves_it():
    f = play([created(0), (1, "exit", 0, "src"), (1, "enter", 0, "plain")])
    assert f["at"] == {"0": "door"} and f["slot"] == {"0": 0}
    f = play([created(0), (1, "exit", 0, "src"), (1, "enter", 0, "room")])
    assert f["at"] == {"0": "ward"} and f["used"]["door"] == {} and f["used"]["ward"] == {"0": "0"}


def test_a_clone_a_batch_and_unbatched_members():
    f = play([created(0), (1, "create", 1, "plain", {"type": "Job", "attrs": {}, "clone_of": 0})])
    assert f["at"] == {"0": "door", "1": "door"} and f["slot"] == {"0": 0, "1": 1}
    rows = [created(0), created(1), (1, "exit", 0, "src"), (1, "enter", 0, "plain"), (1, "exit", 1, "src"), (1, "enter", 1, "plain"),
            (2, "batch", 0, "plain", {"into": 2}), (2, "batch", 1, "plain", {"into": 2}),
            (2, "create", 2, "plain", {"type": "Box", "attrs": {}, "members": [0, 1]})]
    f = play(rows)
    assert f["at"] == {"2": "door"} and f["slot"] == {"2": 2} or f["slot"] == {"2": 0}
    f = play(rows + [(3, "exit", 2, "plain"), (3, "enter", 2, "room"), (4, "unbatch", 0, "room", {"from": 2}),
                     (4, "unbatch", 1, "room", {"from": 2}), (4, "destroy", 2, "room", {"unbatched": 2})])
    assert f["at"] == {"0": "ward", "1": "ward"} and sorted(f["slot"].values()) == [1, 2] and "2" not in f["ent"]


def floor_trace():
    return runpy.run_path(str(ROOT / "examples/dogfood/hospital_floor.py"))["model"].run(until=600, replications=1).trace


@pytest.fixture(scope="module")
def index():
    return Index(floor_trace(), rep=0, every=997)


@pytest.mark.parametrize("t", [12.0, 37.5, 180.0, 333.3, 599.0])
def test_snapshot_plus_rows_equals_linear_replay(index, t):
    linear = new_state(index.meta)
    for r in index.rows:
        if r[1] > t:
            break
        apply(linear, r)
    snap, rest = index.state_at(t)
    s = copy.deepcopy(snap)
    for r in rest:
        apply(s, r)
    assert s == linear and s["floor"]["ent"]


def test_slots_are_consistent_all_the_way(index):
    s = new_state(index.meta)
    for r in index.rows:
        apply(s, r)
        f = s["floor"]
        held = {(f["at"][k], str(i)): k for k, i in f["slot"].items()}
        assert held == {(p, i): k for p, used in f["used"].items() for i, k in used.items()}
        assert set(f["at"]) == set(f["key"]) and set(f["slot"]) <= set(f["at"])
        assert all(k in s["where"] or k in f["ent"] for k in f["at"])
    assert not [k for k in s["floor"]["at"] if k not in s["floor"]["ent"]]


def test_real_blocks_agree_with_the_engine_on_where_things_end():
    """Clones, batches, and walks through the real blocks: at the end, the replay's place for every
    standing entity is the engine's `entity.at`."""
    m = Model(seed=4)
    sp = m.space = Space()
    for i, id in enumerate("abcd"):
        sp.point(id, 5 * i, 0)
    sp.path("a", "b"), sp.path("b", "c"), sp.path("c", "d")
    blocks = [Source("src", 1.0, limit=7, place="a"), Move("m1", to="b", speed=2), Split("split", 1), Batch("batch", 2),
              Move("m2", to="c", speed=1), Unbatch("unbatch"), Queue("q", place="d"), Delay("hold", 100, capacity=1), Sink("sink")]
    for b in blocks:
        m.add(b)
    for x, y in zip(blocks, blocks[1:]):
        m.connect(x.out, y.inp)
    extra = m.add(Sink("clones"))
    m.connect(blocks[2].clones_out, extra.inp)
    idx = Index(m.run(until=40).trace, rep=0)
    s = new_state(idx.meta)
    for r in idx.rows:
        apply(s, r)
    live = {str(e.id): e.at for b in m.blocks.values() for e in b.contents}
    assert live and {k: s["floor"]["at"].get(k) for k in live} == live
