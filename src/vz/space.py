"""Space: where things are. Places, the paths between them, and the route a walk takes.

A location is None (nowhere), a place id, `(path id, distance from the path's `from` end)`, or
`("xy", x, y)` for a point off every path (a straight walk cut short)."""
import heapq
import itertools
import math
from dataclasses import dataclass

from vz.core.errors import SimError

KINDS = ("point", "area", "line")

# Drawing: shapes on the floor, looks for entities and units, a style per place. Plain data the
# engine never reads; the page draws it. Any property marked below may be {"js": "<expression>"}.
_N, _B, _C, _T = "number", "bool", "colour", "text"
_COMMON = {"x": _N, "y": _N, "rotation": _N, "scale": _N, "opacity": _N, "visible": _B, "fill": _C, "stroke": _C,
           "stroke_width": _N, "z": _N, "repeat": _N}
SHAPES = {"line": {"closed": _B}, "polyline": {"closed": _B}, "rect": {"w": _N, "h": _N, "radius": _N},
          "oval": {"w": _N, "h": _N}, "text": {"text": _T, "size": _N, "align": _T},
          "image": {"w": _N, "h": _N}, "chart": {"w": _N, "h": _N}, "group": {}}
_OWN = {"line": ("points",), "polyline": ("points",), "image": ("file",), "chart": ("of",), "group": ("shapes",)}
CHART_OF = ("block", "pool", "out", "var", "population", "data")  # population: its size; data: a data element's values
ALIGN = ("left", "center", "right")
_STYLE = {"fill": _C, "stroke": _C, "label": _T, "visible": _B}


def js(text) -> dict:
    """A property worked out in the page each frame: `fill=js("e.acuity < 3 ? 'crimson' : 'teal'")`."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"js: an expression is a non-empty string, got {text!r}")
    return {"js": text}


def _value_problem(kind, v):
    if isinstance(v, dict):
        return None if set(v) == {"js"} and isinstance(v["js"], str) and v["js"].strip() else \
            'must be a value or {"js": "<expression>"}'
    if kind == _N:
        return None if _num(v) else "must be a number"
    if kind == _B:
        return None if isinstance(v, bool) else "must be true or false"
    if kind == _C:
        return None if v is None or isinstance(v, str) else "must be a colour (a string) or null"
    return None if isinstance(v, str) else "must be a string"


def _props_problems(item, kinds, where, extra=()):
    out = []
    for key, v in item.items():
        if key in kinds:
            bad = _value_problem(kinds[key], v)
            if bad:
                out.append((f"{where}.{key}", bad))
        elif key not in extra:
            out.append((f"{where}.{key}", f"unknown key; allowed: {', '.join((*extra, *kinds))}"))
    return out


def shape_problems(shape, where="shape") -> list:
    """What is wrong with a shape, as (where, message) pairs. Never raises."""
    if not isinstance(shape, dict):
        return [(where, "must be an object")]
    kind = shape.get("kind")
    if not isinstance(kind, str) or kind not in SHAPES:
        return [(f"{where}.kind", f"must be one of {', '.join(SHAPES)}, got {kind!r}")]
    out = _props_problems(shape, {**_COMMON, **SHAPES[kind]}, where, ("kind", "id", "on_click", *_OWN.get(kind, ())))
    for key in ("id", "on_click"):
        if key in shape and not (isinstance(shape[key], str) and shape[key].strip()):
            out.append((f"{where}.{key}", "must be a non-empty string"))
    if _num(shape.get("repeat")) and (shape["repeat"] < 0 or shape["repeat"] != int(shape["repeat"])):
        out.append((f"{where}.repeat", "must be a whole number, 0 or more"))
    if shape.get("align") is not None and not isinstance(shape["align"], dict) and shape["align"] not in ALIGN:
        out.append((f"{where}.align", f"must be one of {', '.join(ALIGN)}"))
    if kind in ("line", "polyline"):
        pts = shape.get("points")
        if not (isinstance(pts, (list, tuple)) and len(pts) >= 2 and all(
                isinstance(p, (list, tuple)) and len(p) == 2 and all(map(_num, p)) for p in pts)):
            out.append((f"{where}.points", "must be 2 or more points, each two numbers"))
    elif kind == "image":
        file = shape.get("file")
        if not isinstance(file, str) or not file or "/" in file or "\\" in file or file.startswith("."):
            out.append((f"{where}.file", "must be the name of a picture beside the model file, with no folders in it"))
    elif kind == "chart":
        of = shape.get("of")
        if not (isinstance(of, dict) and len(of) == 1 and next(iter(of)) in CHART_OF
                and isinstance(next(iter(of.values())), str)):
            out.append((f"{where}.of", f"must name one of {', '.join(CHART_OF)}, as in {{\"pool\": \"doctors\"}}"))
    elif kind == "group":
        out += shapes_problems(shape.get("shapes"), f"{where}.shapes")
    return out


def shapes_problems(shapes, where) -> list:
    if not isinstance(shapes, (list, tuple)):
        return [(where, "must be a list of shapes")]
    return [p for i, sh in enumerate(shapes) for p in shape_problems(sh, f"{where}[{i}]")]


def look_problems(look, where) -> list:
    if not isinstance(look, dict):
        return [(where, "must be an object")]
    out = [(f"{where}.{key}", "unknown key; allowed: shapes, face, on_click") for key in look
           if key not in ("shapes", "face", "on_click")]
    out += shapes_problems(look.get("shapes"), f"{where}.shapes")
    if "face" in look and not isinstance(look["face"], bool):
        out.append((f"{where}.face", "must be true or false"))
    if "on_click" in look and not (isinstance(look["on_click"], str) and look["on_click"].strip()):
        out.append((f"{where}.on_click", "must be a non-empty string"))
    return out


def style_problems(style, where) -> list:
    return [(where, "must be an object")] if not isinstance(style, dict) else _props_problems(style, _STYLE, where)


def _refuse(problems):
    if problems:
        raise ValueError("; ".join(f"{where}: {msg}" for where, msg in problems))


def _shape(kind, **props) -> dict:
    return {"kind": kind, **{k: v for k, v in props.items() if v is not None}}


def rect(x, y, w, h, **props) -> dict:
    """Its top left corner is (x, y)."""
    return _shape("rect", x=x, y=y, w=w, h=h, **props)


def oval(x, y, w, h, **props) -> dict:
    """Its centre is (x, y)."""
    return _shape("oval", x=x, y=y, w=w, h=h, **props)


def line(points, **props) -> dict:
    return _shape("line", points=[list(p) for p in points], **props)


def polyline(points, **props) -> dict:
    """`points` are relative to (x, y). `closed=True` joins the last to the first."""
    return _shape("polyline", points=[list(p) for p in points], **props)


def text(x, y, text, **props) -> dict:
    return _shape("text", x=x, y=y, text=text, **props)


def image(x, y, file, w, h, **props) -> dict:
    return _shape("image", x=x, y=y, file=file, w=w, h=h, **props)


def chart(x, y, w, h, **of) -> dict:
    """A small live chart: `chart(2, 2, 10, 4, pool="doctors")`; one of block, pool, out, var, population, data."""
    props = {k: of.pop(k) for k in list(of) if k not in CHART_OF}
    return _shape("chart", x=x, y=y, w=w, h=h, of=of, **props)


def group(shapes, **props) -> dict:
    """Shapes that move, turn, and scale together; theirs are relative to the group's (x, y)."""
    return _shape("group", shapes=list(shapes), **props)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pt(p, what) -> tuple:
    if not (isinstance(p, (list, tuple)) and len(p) == 2 and all(map(_num, p))):
        raise ValueError(f"{what}: a point is two numbers, got {p!r}")
    return (p[0], p[1])


def _along(points, d) -> tuple:
    """The point `d` along a polyline (clamped to its ends)."""
    for a, b in zip(points, points[1:]):
        seg = math.dist(a, b)
        if d <= seg and seg > 0:
            f = max(d, 0) / seg
            return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        d -= seg
    return points[-1]


@dataclass(frozen=True)
class Place:
    id: str
    kind: str
    x: float = None
    y: float = None
    w: float = None
    h: float = None
    points: tuple = ()
    spacing: float = None
    spots: tuple = ()
    anchor_at: tuple = None  # the user's override
    style: dict = None  # how the page draws it: fill, stroke, label, visible

    @property
    def anchor(self) -> tuple:
        """Where paths attach and walkers arrive: the point itself, an area's centre, a line's tail."""
        if self.anchor_at is not None:
            return self.anchor_at
        if self.kind == "point":
            return (self.x, self.y)
        if self.kind == "area":
            return (self.x + self.w / 2, self.y + self.h / 2)
        return self.points[-1]

    def to_json(self) -> dict:
        d = {"id": self.id, "kind": self.kind}
        if self.kind == "line":
            d |= {"points": [list(p) for p in self.points], "spacing": self.spacing}
        else:
            d |= {"x": self.x, "y": self.y}
        if self.kind == "area":
            d |= {"w": self.w, "h": self.h}
            if self.spots:
                d["spots"] = [list(s) for s in self.spots]
        if self.anchor_at is not None:
            d["anchor"] = list(self.anchor_at)
        if self.style:
            d["style"] = self.style
        return d


@dataclass(frozen=True)
class Path:
    id: str
    a: str  # the `from` place
    b: str
    points: tuple  # the whole polyline, both anchors included
    oneway: bool = False

    @property
    def length(self) -> float:
        return sum(math.dist(p, q) for p, q in zip(self.points, self.points[1:]))

    def to_json(self) -> dict:
        d = {"id": self.id, "from": self.a, "to": self.b}
        if len(self.points) > 2:
            d["points"] = [list(p) for p in self.points[1:-1]]
        if self.oneway:
            d["oneway"] = True
        return d


class Space:
    """Subclass and override `route` for another routing rule."""

    def __init__(self, *, speed=1, unit="m", width=None, height=None, image=None):
        if not _num(speed) or speed <= 0:
            raise ValueError(f"space: speed must be a number above 0, got {speed!r}")
        self.speed, self.unit, self.width, self.height, self.image = speed, unit, width, height, image
        self.places, self.paths, self.walls = {}, {}, []
        self.shapes, self.looks = [], {"entities": {}, "pools": {}}

    def _add(self, place) -> Place:
        self._new_id(place.id)
        if place.style is not None:
            _refuse(style_problems(place.style, f"{place.id}.style"))
        self.places[place.id] = place
        return place

    def _new_id(self, id):
        if not isinstance(id, str) or not id:
            raise ValueError(f"space: an id must be a non-empty string, got {id!r}")
        if id in self.places or id in self.paths:
            raise ValueError(f"space: duplicate id {id!r}; ids are unique across places and paths")

    def point(self, id, x, y, *, anchor=None, style=None) -> Place:
        _pt((x, y), id)
        return self._add(Place(id, "point", x, y, anchor_at=anchor and _pt(anchor, id), style=style))

    def area(self, id, x, y, w, h, *, spots=(), anchor=None, style=None) -> Place:
        _pt((x, y), id)
        if not (_num(w) and _num(h) and w > 0 and h > 0):
            raise ValueError(f"{id}: w and h must be numbers above 0")
        spots = tuple(_pt(s, id) for s in spots)
        for sx, sy in spots:
            if not (x <= sx <= x + w and y <= sy <= y + h):
                raise ValueError(f"{id}: spot ({sx}, {sy}) is outside the area")
        return self._add(Place(id, "area", x, y, w, h, spots=spots, anchor_at=anchor and _pt(anchor, id), style=style))

    def line(self, id, points, *, spacing=1, anchor=None, style=None) -> Place:
        points = tuple(_pt(p, id) for p in points)
        if len(points) < 2:
            raise ValueError(f"{id}: a line needs at least 2 points")
        if not _num(spacing) or spacing <= 0:
            raise ValueError(f"{id}: spacing must be a number above 0")
        return self._add(Place(id, "line", points=points, spacing=spacing, anchor_at=anchor and _pt(anchor, id),
                               style=style))

    def path(self, a, b, *, points=(), oneway=False, id=None) -> Path:
        a, b = getattr(a, "id", a), getattr(b, "id", b)
        for end in (a, b):
            if end not in self.places:
                raise ValueError(f"space: a path's ends are places; no place {end!r}")
        if a == b:
            raise ValueError(f"space: a path from {a!r} to itself")
        if id is None:
            id = next(f"p{n}" for n in itertools.count(1) if f"p{n}" not in self.paths and f"p{n}" not in self.places)
        self._new_id(id)
        line = (self.places[a].anchor, *(_pt(p, id) for p in points), self.places[b].anchor)
        self.paths[id] = path = Path(id, a, b, line, bool(oneway))
        return path

    def wall(self, points) -> None:
        self.walls.append(tuple(_pt(p, "wall") for p in points))

    def draw(self, *shapes) -> None:
        """Add shapes to the floor: `sp.draw(rect(2, 2, 4, 1, fill="teal"), text(2, 1, "Triage"))`."""
        _refuse(shapes_problems(shapes, "shapes"))
        self.shapes.extend(shapes)

    def look(self, entity=None, pool=None, *, shapes, face=False, on_click=None) -> None:
        """How an entity type (its class name) or a pool's units are drawn, in place of the built-in
        figure. The shapes sit round (0, 0), where the figure is; `face` turns them to its heading."""
        if (entity is None) == (pool is None):
            raise ValueError("look: give one of entity= (a type's name) or pool= (a pool's id)")
        name = getattr(entity, "__name__", entity) if entity is not None else getattr(pool, "id", pool)
        if not isinstance(name, str) or not name:
            raise ValueError(f"look: {name!r} is not a name")
        look = {"shapes": list(shapes), **({"face": True} if face else {}), **({"on_click": on_click} if on_click else {})}
        _refuse(look_problems(look, f"look {name}"))
        self.looks["entities" if entity is not None else "pools"][name] = look

    # Where and how far.
    def xy(self, at) -> tuple:
        if isinstance(at, str):
            return self._place(at).anchor
        if isinstance(at, tuple) and len(at) == 3:
            return (at[1], at[2])
        if isinstance(at, tuple) and len(at) == 2 and at[0] in self.paths:
            return _along(self.paths[at[0]].points, at[1])
        raise SimError(f"space: {at!r} is not a location")

    def _place(self, id) -> Place:
        if id not in self.places:
            raise SimError(f"space: no place {id!r}")
        return self.places[id]

    def straight(self, start, to) -> float:
        return math.dist(self.xy(start), self._place(to).anchor)

    def route(self, start, to) -> tuple:
        """The shortest way over the paths from the location `start` to the place `to`:
        (path ids in order, length). Equal lengths: the path ids that sort first.
        ponytail: the tie rule is the heap's (length, path ids); exact only for exactly equal floats."""
        self._place(to)
        if isinstance(start, tuple) and len(start) == 3:
            raise SimError(f"space: no route to {to}: the walker is off the paths at ({start[1]}, {start[2]})")
        heap = []
        if isinstance(start, str):
            self._place(start)
            heap.append((0.0, (), start))
        else:
            self.xy(start)  # refuses what is not a location
            p, d = self.paths[start[0]], start[1]
            heap.append((p.length - d, (p.id,), p.b))
            if not p.oneway:
                heap.append((float(d), (p.id,), p.a))
            heapq.heapify(heap)
        done = set()
        while heap:
            length, via, node = heapq.heappop(heap)
            if node == to:
                return list(via), length
            if node in done:
                continue
            done.add(node)
            for p in self.paths.values():
                if p.a == node and p.b not in done:
                    heapq.heappush(heap, (length + p.length, (*via, p.id), p.b))
                elif p.b == node and not p.oneway and p.a not in done:
                    heapq.heappush(heap, (length + p.length, (*via, p.id), p.a))
        name = start if isinstance(start, str) else f"{start[0]} at {start[1]}"
        raise SimError(f"space: no route from {name} to {to}")

    def reached(self, start, paths, to, distance):
        """The location `distance` along the walk from `start` to `to` over `paths` ([]: straight)."""
        if not paths:
            a, b = self.xy(start), self.xy(to)  # `to` a place, or an agent's ("xy", x, y)
            total = math.dist(a, b)
            if distance >= total:
                return to
            f = distance / total
            return ("xy", a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        # Each path's direction, read backward from where the walk ends.
        legs, node = [], to
        for id in reversed(paths):
            p = self.paths[id]
            forward = p.b == node  # walked from its a end to its b end
            legs.append((p, forward))
            node = p.a if forward else p.b
        legs.reverse()
        for i, (p, forward) in enumerate(legs):
            begin = start[1] if i == 0 and not isinstance(start, str) else (0.0 if forward else p.length)
            span = (p.length - begin) if forward else begin
            if distance < span:
                return (p.id, begin + distance if forward else begin - distance)
            distance -= span
        return to

    # As JSON: the model file's `space`, and the trace header's.
    def to_json(self) -> dict:
        d = {"unit": self.unit, "speed": self.speed}
        for key in ("width", "height", "image"):
            if getattr(self, key) is not None:
                d[key] = getattr(self, key)
        d["places"] = [p.to_json() for p in self.places.values()]
        if self.paths:
            d["paths"] = [p.to_json() for p in self.paths.values()]
        if self.walls:
            d["walls"] = [{"points": [list(p) for p in w]} for w in self.walls]
        if self.shapes:
            d["shapes"] = self.shapes
        if any(self.looks.values()):
            d["looks"] = {k: v for k, v in self.looks.items() if v}
        return d

    @classmethod
    def from_json(cls, d) -> "Space":
        sp = cls(speed=d.get("speed", 1), unit=d.get("unit", "m"), width=d.get("width"), height=d.get("height"),
                 image=d.get("image"))
        for p in d.get("places", []):
            kind, anchor, style = p.get("kind"), p.get("anchor"), p.get("style")
            if kind == "point":
                sp.point(p["id"], p["x"], p["y"], anchor=anchor, style=style)
            elif kind == "area":
                sp.area(p["id"], p["x"], p["y"], p["w"], p["h"], spots=p.get("spots", ()), anchor=anchor, style=style)
            elif kind == "line":
                sp.line(p["id"], p["points"], spacing=p.get("spacing", 1), anchor=anchor, style=style)
            else:
                raise ValueError(f"space: place {p.get('id')!r} has kind {kind!r}; must be one of {list(KINDS)}")
        for p in d.get("paths", []):
            sp.path(p["from"], p["to"], points=p.get("points", ()), oneway=p.get("oneway", False), id=p.get("id"))
        for w in d.get("walls", []):
            sp.wall(w["points"])
        sp.draw(*d.get("shapes", []))
        for key, name in (("entities", "entity"), ("pools", "pool")):
            for id, look in d.get("looks", {}).get(key, {}).items():
                _refuse(look_problems(look, f"look {id}"))
                sp.looks[key][id] = look
        return sp
