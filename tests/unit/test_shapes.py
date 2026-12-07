"""Shapes, looks, and place styles: plain data in the space that the engine never reads."""
import pytest

from vz import Model, dist
from vz.blocks import Move, Sink, Source
from vz.modelfile import problems
from vz.space import Space, chart, group, image, js, line, look_problems, oval, polyline, rect, shape_problems, text


def test_builders_give_plain_dicts():
    assert rect(1, 2, 3, 4, fill="teal") == {"kind": "rect", "x": 1, "y": 2, "w": 3, "h": 4, "fill": "teal"}
    assert oval(0, 0, 2, 1) == {"kind": "oval", "x": 0, "y": 0, "w": 2, "h": 1}
    assert line([(0, 0), (1, 1)], stroke="red") == {"kind": "line", "points": [[0, 0], [1, 1]], "stroke": "red"}
    assert polyline([(0, 0), (1, 0), (1, 1)], closed=True)["closed"] is True
    assert text(1, 1, js("'n: ' + s.t"), size=1.2) == {"kind": "text", "x": 1, "y": 1, "text": {"js": "'n: ' + s.t"}, "size": 1.2}
    assert image(0, 0, "plan.png", 10, 5)["file"] == "plan.png"
    assert chart(2, 2, 10, 4, pool="doctors", z=3) == {"kind": "chart", "x": 2, "y": 2, "w": 10, "h": 4, "of": {"pool": "doctors"}, "z": 3}
    assert group([rect(0, 0, 1, 1)], x=5, rotation=js("s.t"))["shapes"][0]["kind"] == "rect"
    assert js("e.acuity") == {"js": "e.acuity"}
    for bad in ("", "  ", 5, None):
        with pytest.raises(ValueError):
            js(bad)


@pytest.mark.parametrize("shape, where", [
    ({"kind": "blob"}, "shape.kind"),
    ({"kind": "rect", "x": "left"}, "shape.x"),
    ({"kind": "rect", "fill": {"js": 5}}, "shape.fill"),
    ({"kind": "rect", "fill": {"js": "a", "x": 1}}, "shape.fill"),
    ({"kind": "rect", "fill": 3}, "shape.fill"),
    ({"kind": "rect", "visible": "yes"}, "shape.visible"),
    ({"kind": "rect", "repeat": -1}, "shape.repeat"),
    ({"kind": "rect", "repeat": 2.5}, "shape.repeat"),
    ({"kind": "rect", "points": []}, "shape.points"),
    ({"kind": "rect", "on_click": ""}, "shape.on_click"),
    ({"kind": "line", "points": [[0, 0]]}, "shape.points"),
    ({"kind": "polyline"}, "shape.points"),
    ({"kind": "text", "text": 5}, "shape.text"),
    ({"kind": "text", "text": "a", "align": "middle"}, "shape.align"),
    ({"kind": "image", "file": "../x.png"}, "shape.file"),
    ({"kind": "chart", "of": {"pool": "a", "var": "b"}}, "shape.of"),
    ({"kind": "chart", "of": {"queue": "a"}}, "shape.of"),
    ({"kind": "group", "shapes": [{"kind": "rect", "w": []}]}, "shape.shapes[0].w"),
    ({"kind": "group"}, "shape.shapes"),
    ("rect", "shape"),
])
def test_what_is_wrong_with_a_shape(shape, where):
    assert where in [w for w, _ in shape_problems(shape)]


def test_good_shapes_have_no_problems_and_junk_never_raises():
    good = [rect(0, 0, 1, 1, repeat=js("3"), on_click="view.pause()"), text(0, 0, "hi", align="center"),
            group([oval(0, 0, 1, 1), line([(0, 0), (1, 1)])], z=-1), chart(0, 0, 4, 2, var="stock")]
    assert [p for s in good for p in shape_problems(s)] == []
    for junk in (None, 5, [], {"kind": []}, {"kind": "group", "shapes": 5}, {"kind": "rect", "x": {"js": []}},
                 {"kind": "chart", "of": {5: 5}}, {"kind": "text", "align": []}):
        assert shape_problems(junk)
    assert look_problems({"shapes": [rect(0, 0, 1, 1)], "face": True, "on_click": "view.open(e)"}, "l") == []
    assert [w for w, _ in look_problems({"shapes": [], "face": "yes", "more": 1}, "l")] == ["l.more", "l.face"]


def test_draw_look_and_style_refuse_what_is_wrong():
    sp = Space()
    with pytest.raises(ValueError, match="shapes\\[1\\].kind"):
        sp.draw(rect(0, 0, 1, 1), {"kind": "blob"})
    assert sp.shapes == []  # nothing is added when one is wrong
    with pytest.raises(ValueError, match="one of entity="):
        sp.look(shapes=[])
    with pytest.raises(ValueError, match="one of entity="):
        sp.look(entity="A", pool="b", shapes=[])
    with pytest.raises(ValueError, match="style.fill"):
        sp.point("a", 0, 0, style={"fill": 5})


def dressed():
    sp = Space(speed=2)
    sp.point("a", 0, 0, style={"label": "In"})
    sp.area("b", 10, 0, 4, 4, style={"fill": js("s.t > 5 ? 'red' : 'green'"), "visible": True})
    sp.path("a", "b")
    sp.draw(rect(1, 1, 2, 1, fill="teal", id="desk"), text(1, 0, js("'t = ' + s.t.toFixed(1)")))
    sp.look(entity="Entity", shapes=[oval(0, 0, 1, 0.6, fill=js("e.id % 2 ? 'navy' : 'orange'"))], face=True, on_click="view.open(e)")
    sp.look(pool="staff", shapes=[rect(-0.3, -0.3, 0.6, 0.6)])
    return sp


def test_the_drawing_round_trips_and_nothing_drawn_adds_no_keys():
    doc = dressed().to_json()
    assert Space.from_json(doc).to_json() == doc
    assert doc["places"][0]["style"] == {"label": "In"} and len(doc["shapes"]) == 2
    assert set(doc["looks"]) == {"entities", "pools"} and doc["looks"]["entities"]["Entity"]["face"] is True
    bare = Space()
    bare.point("a", 0, 0)
    assert set(bare.to_json()) == {"unit", "speed", "places"} and set(bare.to_json()["places"][0]) == {"id", "kind", "x", "y"}
    only_entity = Space()
    only_entity.look(entity="A", shapes=[])
    assert set(only_entity.to_json()["looks"]) == {"entities"}


def run(space):
    m = Model(seed=3)
    m.space = space
    src, walk, sink = m.add(Source("src", dist.expo(1.0), place="a")), m.add(Move("walk", to="b")), m.add(Sink("sink"))
    m.connect(src.out, walk.inp), m.connect(walk.out, sink.inp)
    return m.run(until=30)


def test_a_drawing_changes_no_row_and_rides_in_the_header():
    plain = Space(speed=2)
    plain.point("a", 0, 0), plain.area("b", 10, 0, 4, 4), plain.path("a", "b")
    with_drawing, without = run(dressed()), run(plain)
    assert with_drawing.trace.drop(["rep"]).to_pylist() == without.trace.drop(["rep"]).to_pylist()
    assert with_drawing.meta["graph"]["space"]["shapes"][0]["id"] == "desk"
    assert "shapes" not in without.meta["graph"]["space"] and "looks" not in without.meta["graph"]["space"]


def doc(**space):
    return {"vz_model": 1, "blocks": [], "connections": [],
            "space": {"places": [{"id": "a", "kind": "point", "x": 0, "y": 0, **space.pop("place", {})}], **space}}


def test_the_static_check_names_each_bad_part_and_runs_nothing():
    assert problems(doc(shapes=dressed().to_json()["shapes"], looks=dressed().to_json()["looks"], place={"style": {"label": "x"}})) == []
    cases = [
        (doc(shapes=[{"kind": "rect", "fill": {"js": 5}}]), "space.shapes[0].fill"),
        (doc(shapes=5), "space.shapes"),
        (doc(shapes=[{"kind": "group", "shapes": [{"kind": "oval", "repeat": -2}]}]), "space.shapes[0].shapes[0].repeat"),
        (doc(looks=[]), "space.looks"),
        (doc(looks={"people": {}}), "space.looks.people"),
        (doc(looks={"entities": {"Patient": {"shapes": [{"kind": "x"}]}}}), "space.looks.entities.Patient.shapes[0].kind"),
        (doc(looks={"pools": {"staff": 5}}), "space.looks.pools.staff"),
        (doc(place={"style": {"fill": 5}}), "space.a.style.fill"),
        (doc(place={"style": {"colour": "red"}}), "space.a.style.colour"),
    ]
    for d, where in cases:
        got = problems(d)
        assert any(where in p for p in map(str, got)), (where, got)
