"""Where an entity is: stamped when it is created, when it enters a placed block, never by an unplaced one."""
import pytest

from vz import Model
from vz.blocks import Batch, Delay, Queue, Sink, Source, Split, Unbatch
from vz.core.errors import SimError
from vz.resources import ResourcePool
from vz.space import Space


def floor(m):
    sp = m.space = Space()
    return sp, sp.point("door", 0, 0), sp.point("desk", 5, 0), sp.area("ward", 10, 0, 4, 4)


def chain(m, *blocks):
    for b in blocks:
        m.add(b)
    for a, b in zip(blocks, blocks[1:]):
        m.connect(a.out, b.inp)


def seen():
    log = []
    return log, lambda e, b: log.append((b.id, e.at))


def test_created_at_its_source_place_and_stamped_on_entering():
    m = Model()
    sp, door, desk, ward = floor(m)
    log, note = seen()
    chain(m, Source("src", 1, limit=1, place=door, on_exit=note), Delay("plain", 1, on_enter=note),
          Queue("q", place=desk, on_enter=note), Delay("d", 1, place="ward", on_enter=note), Sink("out", on_enter=note))
    m.run(until=10)
    assert log == [("src", "door"), ("plain", "door"), ("q", "desk"), ("d", "ward"), ("out", "ward")]


def test_no_place_no_location():
    m = Model()
    log, note = seen()
    chain(m, Source("src", 1, limit=1), Sink("out", on_enter=note))
    m.run(until=5)
    assert log == [("out", None)]


def test_clone_starts_where_its_original_is():
    m = Model()
    sp, door, desk, ward = floor(m)
    log, note = seen()
    src, split = m.add(Source("src", 1, limit=1, place=door)), m.add(Split("split", copies=1))
    a, b = m.add(Sink("a", on_enter=note)), m.add(Sink("b", on_enter=note))
    m.connect(src.out, split.inp), m.connect(split.out, a.inp), m.connect(split.clones_out, b.inp)
    m.run(until=5)
    assert sorted(log) == [("a", "door"), ("b", "door")]


def test_batch_starts_at_the_batch_block_or_its_first_member():
    for place, want in (("desk", "desk"), (None, "door")):
        m = Model()
        floor(m)
        log, note = seen()
        chain(m, Source("src", 1, limit=2, place="door"), Batch("batch", 2, place=place), Sink("out", on_enter=note))
        try:
            m.run(until=5)
        except SimError:
            pass  # a batch with members cannot reach a Sink; the hook has run by then
        assert log == [("out", want)]


def test_unbatched_members_come_out_where_the_batch_is():
    m = Model()
    floor(m)
    log, note = seen()
    chain(m, Source("src", 1, limit=2, place="door"), Batch("batch", 2), Delay("carry", 1, place="desk"),
          Unbatch("unbatch"), Sink("out", on_enter=note))
    m.run(until=10)
    assert log == [("out", "desk"), ("out", "desk")]


def test_header_has_place_and_space_only_when_set():
    m = Model()
    floor(m)
    m.add(ResourcePool("staff", 2, place="ward"))
    chain(m, Source("src", 1, limit=1, place="door"), Sink("out"))
    g = m.run(until=3).meta["graph"]
    assert g["space"]["places"][0] == {"id": "door", "kind": "point", "x": 0, "y": 0}
    assert g["blocks"][0]["place"] == "door" and "place" not in g["blocks"][1]
    assert g["pools"][0]["place"] == "ward"
    plain = Model()
    plain.add(ResourcePool("staff", 2))
    chain(plain, Source("src", 1, limit=1), Sink("out"))
    g = plain.run(until=3).meta["graph"]
    assert "space" not in g and all("place" not in x for x in g["blocks"] + g["pools"])


def test_unknown_place_is_refused():
    m = Model()
    floor(m)
    chain(m, Source("src", 1, place="lobby"), Sink("out"))
    with pytest.raises(SimError, match="src: no place 'lobby' in the model's space"):
        m.run(until=3)
    m2 = Model()
    floor(m2)
    m2.add(ResourcePool("staff", 1, place="lobby"))
    chain(m2, Source("src", 1), Sink("out"))
    with pytest.raises(SimError, match="staff: no place 'lobby'"):
        m2.run(until=3)


def test_place_without_a_space_is_refused():
    m = Model()
    chain(m, Source("src", 1, place="door"), Sink("out"))
    with pytest.raises(SimError, match="src: has a place, but the model has no space"):
        m.run(until=3)


def test_a_place_is_a_place_or_its_id():
    with pytest.raises(ValueError, match="place"):
        Source("src", 1, place=3)
