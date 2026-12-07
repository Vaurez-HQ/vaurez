import math

import pytest

from vz.core.errors import SimError
from vz.space import Space


def square():
    """a (0,0), b (4,0), c (4,3), d (0,3); sides p1..p4 and the diagonal a-c."""
    sp = Space()
    for id, x, y in (("a", 0, 0), ("b", 4, 0), ("c", 4, 3), ("d", 0, 3)):
        sp.point(id, x, y)
    sp.path("a", "b"), sp.path("b", "c"), sp.path("c", "d"), sp.path("d", "a")
    return sp


def test_anchors():
    sp = Space()
    assert sp.point("p", 2, 3).anchor == (2, 3)
    assert sp.area("r", 10, 10, 4, 2).anchor == (12, 11)
    assert sp.line("q", [(0, 0), (0, 5)]).anchor == (0, 5)
    assert sp.area("s", 0, 0, 4, 4, anchor=(1, 1)).anchor == (1, 1)


def test_path_length():
    sp = Space()
    sp.point("a", 0, 0), sp.point("b", 3, 4), sp.point("c", 3, 4)
    assert sp.path("a", "b").length == 5
    assert sp.path("a", "c", points=[(3, 0)]).length == 7


def test_route_is_the_shortest():
    sp = square()
    diagonal = sp.path("a", "c", id="diag")
    assert sp.route("a", "c") == (["diag"], 5.0)
    assert diagonal.length == 5
    assert sp.route("b", "d") == (["p1", "p4"], 7.0)  # a tie of 7 with p2, p3: the smaller ids win


def test_route_tie_goes_to_the_smaller_path_ids():
    sp = square()
    assert [sp.route("a", "c") for _ in range(2)] == [(["p1", "p2"], 7.0)] * 2
    assert sp.route("c", "a") == (["p2", "p1"], 7.0)


def test_oneway():
    sp = Space()
    sp.point("a", 0, 0), sp.point("b", 5, 0)
    sp.path("a", "b", oneway=True)
    assert sp.route("a", "b") == (["p1"], 5.0)
    with pytest.raises(SimError, match="no route from b to a"):
        sp.route("b", "a")


def test_route_from_a_point_on_a_path():
    sp = Space()
    sp.point("a", 0, 0), sp.point("b", 5, 0)
    sp.path("a", "b")
    assert sp.route(("p1", 2.0), "b") == (["p1"], 3.0)
    assert sp.route(("p1", 2.0), "a") == (["p1"], 2.0)
    one = Space()
    one.point("a", 0, 0), one.point("b", 5, 0)
    one.path("a", "b", oneway=True)
    with pytest.raises(SimError, match="no route"):
        one.route(("p1", 2.0), "a")


def test_route_to_where_it_is():
    assert square().route("a", "a") == ([], 0.0)


def test_route_refuses_what_is_not_a_location_on_the_paths():
    sp = square()
    with pytest.raises(SimError, match="off the paths"):
        sp.route(("xy", 1.0, 1.0), "a")
    with pytest.raises(SimError, match="no place 'zz'"):
        sp.route("a", "zz")


def test_reached():
    sp = square()
    paths, length = sp.route("a", "c")
    assert sp.reached("a", paths, "c", 2.0) == ("p1", 2.0)
    assert sp.reached("a", paths, "c", 5.5) == ("p2", 1.5)
    assert sp.reached("a", paths, "c", length) == "c"
    back, _ = sp.route("c", "a")  # p2 then p1, each walked from its b end to its a end
    assert sp.reached("c", back, "a", 1.0) == ("p2", 2.0)
    assert sp.reached(("p1", 3.0), ["p1"], "a", 1.0) == ("p1", 2.0)
    assert sp.reached("a", [], "c", 2.5) == ("xy", 2.0, 1.5)  # a straight walk of 5
    assert sp.reached("a", [], "c", 5.0) == "c"
    assert sp.reached("a", [], "a", 0.0) == "a"


def test_xy_and_straight():
    sp = square()
    assert sp.xy("c") == (4, 3)
    assert sp.xy(("p2", 1.5)) == (4.0, 1.5)
    assert sp.xy(("xy", 1.0, 2.0)) == (1.0, 2.0)
    assert sp.straight("a", "c") == 5.0
    assert sp.straight(("xy", 4.0, 0.0), "c") == 3.0
    bent = Space()
    bent.point("a", 0, 0), bent.point("b", 3, 4)
    bent.path("a", "b", points=[(3, 0)])
    assert bent.xy(("p1", 5.0)) == (3.0, 2.0)


def test_json_round_trip():
    sp = Space(speed=1.4, unit="ft", width=60, height=40, image={"file": "f.png", "x": 0, "y": 0, "width": 60})
    sp.point("door", 2, 20)
    sp.line("desk", [(12, 20), (12, 30)], spacing=0.6)
    sp.area("beds", 30, 8, 14, 10, spots=[(32, 10), (36, 10)], anchor=(31, 9))
    sp.path("door", "desk"), sp.path("desk", "beds", points=[(22, 24)], oneway=True)
    sp.wall([(0, 0), (60, 0)])
    doc = sp.to_json()
    assert Space.from_json(doc).to_json() == doc
    plain = Space()
    plain.point("a", 0, 0)
    assert plain.to_json() == {"unit": "m", "speed": 1, "places": [{"id": "a", "kind": "point", "x": 0, "y": 0}]}
    assert math.isclose(Space.from_json(doc).paths["p2"].length, sp.paths["p2"].length)


@pytest.mark.parametrize("make,message", [
    (lambda sp: sp.point("a", 1, 1), "duplicate id 'a'"),
    (lambda sp: sp.path("a", "nowhere"), "no place 'nowhere'"),
    (lambda sp: sp.path("a", "a"), "to itself"),
    (lambda sp: sp.path("a", "b", id="a"), "duplicate id 'a'"),
    (lambda sp: sp.area("r", 0, 0, 0, 2), "above 0"),
    (lambda sp: sp.line("q", [(0, 0), (1, 0)], spacing=0), "above 0"),
    (lambda sp: sp.line("q", [(0, 0)]), "at least 2 points"),
    (lambda sp: sp.area("r", 0, 0, 2, 2, spots=[(3, 1)]), "outside"),
    (lambda sp: sp.point("", 0, 0), "non-empty string"),
    (lambda sp: sp.point("n", math.nan, 0), "number"),
])
def test_bad_input(make, message):
    sp = Space()
    sp.point("a", 0, 0), sp.point("b", 1, 0)
    with pytest.raises(ValueError, match=message):
        make(sp)


def test_bad_speed():
    for speed in (0, -1, math.nan, "fast"):
        with pytest.raises(ValueError, match="speed"):
            Space(speed=speed)


def test_a_path_gets_the_next_free_id_even_among_places_named_like_paths():
    sp = Space()
    sp.point("p1", 0, 0), sp.point("p2", 1, 0), sp.point("p3", 2, 0)
    assert [sp.path("p1", "p2").id, sp.path("p2", "p3").id] == ["p4", "p5"]
