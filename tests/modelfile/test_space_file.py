"""The model file's `space`, the `place` of a block or pool, and Move: the static check and the build."""
import copy

import pytest

from mf import rows
from vz import Model, dist
from vz.blocks import Delay, Move, Queue, Sink, Source
from vz.core.errors import SimError
from vz.modelfile import build, problems
from vz.resources import ResourcePool
from vz.space import Space

SPACE = {"unit": "m", "speed": 1.4, "width": 60, "height": 40,
         "image": {"file": "ed-floor.png", "x": 0, "y": 0, "width": 60},
         "places": [{"id": "door", "kind": "point", "x": 2, "y": 20},
                    {"id": "desk_line", "kind": "line", "points": [[12, 20], [12, 30]], "spacing": 0.6},
                    {"id": "beds", "kind": "area", "x": 30, "y": 8, "w": 14, "h": 10,
                     "spots": [[32, 10], [36, 10]], "anchor": [31, 9]}],
         "paths": [{"id": "p1", "from": "door", "to": "desk_line"},
                   {"id": "p2", "from": "desk_line", "to": "beds", "points": [[22, 24]], "oneway": True}],
         "walls": [{"points": [[0, 0], [60, 0], [60, 40]]}]}

DOC = {"vz_model": 1, "seed": 3, "space": SPACE,
       "pools": [{"id": "nurses", "capacity": 2, "place": "beds"}],
       "blocks": [{"id": "arrivals", "type": "Source", "interarrival": {"dist": "expo", "args": [4.0]}, "place": "door"},
                  {"id": "to_desk", "type": "Move"},
                  {"id": "desk", "type": "Queue", "place": "desk_line"},
                  {"id": "check", "type": "Delay", "delay": 2, "capacity": 1},
                  {"id": "to_bed", "type": "Move", "to": "beds", "speed": {"dist": "uniform", "args": [1, 2]}},
                  {"id": "done", "type": "Sink"}],
       "connections": [{"from": a, "out": "out", "to": b, "in": "inp"} for a, b in
                       zip(["arrivals", "to_desk", "desk", "check", "to_bed"], ["to_desk", "desk", "check", "to_bed", "done"])]}


def said(change, base=DOC):
    doc = copy.deepcopy(base)
    change(doc)
    return {(p["where"], p["message"]) for p in problems(doc)}


def has(change, where, phrase, base=DOC):
    found = said(change, base)
    assert any(w == where and phrase in m for w, m in found), found


def test_the_document_is_clean():
    assert problems(DOC) == []


def set_space(key, value):
    return lambda d: d["space"].__setitem__(key, value)


def place(i, key, value):
    return lambda d: d["space"]["places"][i].__setitem__(key, value)


def path(i, key, value):
    return lambda d: d["space"]["paths"][i].__setitem__(key, value)


@pytest.mark.parametrize("change,where,phrase", [
    (lambda d: d.__setitem__("space", []), "space", "must be an object"),
    (set_space("colour", "red"), "space.colour", "unknown key"),
    (set_space("speed", 0), "space.speed", "above 0"),
    (set_space("unit", 3), "space.unit", "a string"),
    (set_space("width", -1), "space.width", "above 0"),
    (set_space("places", {}), "space.places", "must be a list"),
    (place(0, "id", None), "space.places[0].id", "identifier"),
    (place(1, "id", "door"), "space.places[1].id", "duplicate id 'door'"),
    (path(0, "id", "door"), "space.paths[0].id", "duplicate id 'door'"),
    (place(0, "kind", "blob"), "space.door.kind", "must be one of"),
    (place(0, "radius", 2), "space.door.radius", "unknown key"),
    (place(0, "x", "left"), "space.door.x", "a number"),
    (place(2, "w", 0), "space.beds.w", "above 0"),
    (place(1, "spacing", 0), "space.desk_line.spacing", "above 0"),
    (place(1, "points", [[12, 20]]), "space.desk_line.points", "at least 2 points"),
    (place(2, "spots", [[1, 1]]), "space.beds.spots", "outside"),
    (place(2, "anchor", [1]), "space.beds.anchor", "two numbers"),
    (path(0, "to", "lobby"), "space.p1.to", "no place 'lobby'"),
    (path(0, "to", "door"), "space.p1", "to itself"),
    (path(1, "points", [[1, "a"]]), "space.p2.points", "two numbers"),
    (path(1, "oneway", "yes"), "space.p2.oneway", "true or false"),
    (path(0, "width", 2), "space.p1.width", "unknown key"),
    (set_space("walls", [{"points": [[0, 0]]}]), "space.walls[0]", "at least 2 points"),
    (set_space("image", {"file": "../floor.png"}), "space.image.file", "no folders"),
    (set_space("image", {"file": "floor.exe"}), "space.image.file", "png, jpg, jpeg, webp, svg"),
    (set_space("image", {"file": "f.png", "width": 0}), "space.image.width", "above 0"),
    (set_space("image", {"file": "f.png", "zoom": 2}), "space.image.zoom", "unknown key"),
    (lambda d: d["blocks"][2].__setitem__("place", "lobby"), "desk.place", "no place 'lobby'"),
    (lambda d: d["pools"][0].__setitem__("place", 4), "nurses.place", "no place 4"),
    (lambda d: d["blocks"][4].__setitem__("to", "lobby"), "to_bed.to", "no place 'lobby'"),
    (lambda d: d["blocks"][4].__setitem__("via", "teleport"), "to_bed.via", "must be one of"),
    (lambda d: d["blocks"][2].pop("place"), "to_desk.to", "the block after it, has no place"),
    (lambda d: d["blocks"][0].pop("place"), "to_desk", "no location"),
    (lambda d: d["space"].__setitem__("paths", [SPACE["paths"][0]]), "to_bed.to", "no path reaches beds"),
])
def test_each_static_rule(change, where, phrase):
    has(change, where, phrase)


def test_no_space_in_the_document():
    def strip(d):
        del d["space"]
    found = said(strip)
    assert ("to_desk", "a Move needs a space: add `space` to the model") in found
    assert any(w == "desk.place" and "the model has no space" in m for w, m in found)


def test_what_a_placed_block_between_does():
    # the Source has no place, but the queue before the second Move does: only the first Move is a problem
    def change(d):
        d["blocks"][0].pop("place")
    wheres = {w for w, _ in said(change)}
    assert "to_desk" in wheres and "to_bed" not in wheres


def test_via_straight_needs_no_path():
    def change(d):
        d["space"]["paths"] = [SPACE["paths"][0]]
        d["blocks"][4]["via"] = "straight"
    assert said(change) == set()


def test_code_for_to_and_place_is_left_to_the_build():
    def change(d):
        d["blocks"][4]["to"] = {"code": "lambda e: 'beds'"}
    assert said(change) == set()


def python_twin() -> Model:
    m = Model(seed=3)
    sp = m.space = Space(speed=1.4, unit="m", width=60, height=40, image={"file": "ed-floor.png", "x": 0, "y": 0, "width": 60})
    door = sp.point("door", 2, 20)
    line = sp.line("desk_line", [(12, 20), (12, 30)], spacing=0.6)
    beds = sp.area("beds", 30, 8, 14, 10, spots=[(32, 10), (36, 10)], anchor=(31, 9))
    sp.path(door, line), sp.path(line, beds, points=[(22, 24)], oneway=True)
    sp.wall([(0, 0), (60, 0), (60, 40)])
    m.add(ResourcePool("nurses", 2, place=beds))
    blocks = [m.add(b) for b in (Source("arrivals", dist.expo(4.0), place=door), Move("to_desk"), Queue("desk", place=line),
                                 Delay("check", 2, capacity=1), Move("to_bed", to=beds, speed=dist.uniform(1, 2)), Sink("done"))]
    for a, b in zip(blocks, blocks[1:]):
        m.connect(a.out, b.inp)
    return m


def test_build_gives_the_python_model():
    built = build(DOC)
    assert built.space.to_json() == SPACE
    assert rows(built, 300) == rows(python_twin(), 300)
    assert any(r["kind"] == "move" for r in rows(build(DOC), 300))


def test_a_place_only_the_run_can_know_is_refused_there():
    doc = copy.deepcopy(DOC)
    doc["blocks"][4]["to"] = {"code": "'lobby'"}
    with pytest.raises(SimError, match="to_bed: no place 'lobby'"):
        build(doc).run(until=5)


JUNK = [None, True, 1, -1.5, float("nan"), "x", "", [], {}, [[]], [None], {"a": []}, {"code": []}, {1: 2}]


@pytest.mark.parametrize("junk", JUNK, ids=repr)
def test_problems_never_raises_on_a_broken_space(junk):
    for key in ("unit", "speed", "width", "image", "places", "paths", "walls"):
        said(set_space(key, junk))
    for i, item in enumerate(SPACE["places"]):
        for key in (*item, "anchor"):
            said(place(i, key, junk))
    for i, item in enumerate(SPACE["paths"]):
        for key in (*item, "points", "oneway"):
            said(path(i, key, junk))
    for key in ("file", "x", "width"):
        said(lambda d: d["space"]["image"].__setitem__(key, junk))
    said(lambda d: d.__setitem__("space", junk))
    said(lambda d: d["space"]["places"].append(junk))
    said(lambda d: d["space"]["walls"].append(junk))
    for block in (1, 2, 4):
        for key in ("place", "to", "via", "speed", "type", "id"):
            said(lambda d: d["blocks"][block].__setitem__(key, junk))
    said(lambda d: d["connections"][0].__setitem__("from", junk))


def test_a_move_with_its_own_place_gives_the_entity_a_location():
    """Found by review: entering a placed block sets the location, and a Move can be a placed block."""
    d = copy.deepcopy(DOC)
    d["blocks"][0].pop("place")  # the Source makes entities with no location
    assert any("reach it with no location" in p["message"] and p["where"] == "to_desk" for p in problems(d))
    d["blocks"][1]["place"] = "door"  # the first Move stands at the door: they start the walk from there
    assert problems(d) == []
    assert "move" in build(d).run(until=30).trace.column("kind").to_pylist()  # and the engine agrees: they walk
