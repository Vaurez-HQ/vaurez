"""Space: where things are. Places, the paths between them, and the route a walk takes.

A location is None (nowhere), a place id, `(path id, distance from the path's `from` end)`, or
`("xy", x, y)` for a point off every path (a straight walk cut short)."""
import heapq
import itertools
import math
from dataclasses import dataclass

from vz.core.errors import SimError

KINDS = ("point", "area", "line")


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

    def _add(self, place) -> Place:
        self._new_id(place.id)
        self.places[place.id] = place
        return place

    def _new_id(self, id):
        if not isinstance(id, str) or not id:
            raise ValueError(f"space: an id must be a non-empty string, got {id!r}")
        if id in self.places or id in self.paths:
            raise ValueError(f"space: duplicate id {id!r}; ids are unique across places and paths")

    def point(self, id, x, y, *, anchor=None) -> Place:
        _pt((x, y), id)
        return self._add(Place(id, "point", x, y, anchor_at=anchor and _pt(anchor, id)))

    def area(self, id, x, y, w, h, *, spots=(), anchor=None) -> Place:
        _pt((x, y), id)
        if not (_num(w) and _num(h) and w > 0 and h > 0):
            raise ValueError(f"{id}: w and h must be numbers above 0")
        spots = tuple(_pt(s, id) for s in spots)
        for sx, sy in spots:
            if not (x <= sx <= x + w and y <= sy <= y + h):
                raise ValueError(f"{id}: spot ({sx}, {sy}) is outside the area")
        return self._add(Place(id, "area", x, y, w, h, spots=spots, anchor_at=anchor and _pt(anchor, id)))

    def line(self, id, points, *, spacing=1, anchor=None) -> Place:
        points = tuple(_pt(p, id) for p in points)
        if len(points) < 2:
            raise ValueError(f"{id}: a line needs at least 2 points")
        if not _num(spacing) or spacing <= 0:
            raise ValueError(f"{id}: spacing must be a number above 0")
        return self._add(Place(id, "line", points=points, spacing=spacing, anchor_at=anchor and _pt(anchor, id)))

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
            a, b = self.xy(start), self._place(to).anchor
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
        return d

    @classmethod
    def from_json(cls, d) -> "Space":
        sp = cls(speed=d.get("speed", 1), unit=d.get("unit", "m"), width=d.get("width"), height=d.get("height"),
                 image=d.get("image"))
        for p in d.get("places", []):
            kind, anchor = p.get("kind"), p.get("anchor")
            if kind == "point":
                sp.point(p["id"], p["x"], p["y"], anchor=anchor)
            elif kind == "area":
                sp.area(p["id"], p["x"], p["y"], p["w"], p["h"], spots=p.get("spots", ()), anchor=anchor)
            elif kind == "line":
                sp.line(p["id"], p["points"], spacing=p.get("spacing", 1), anchor=anchor)
            else:
                raise ValueError(f"space: place {p.get('id')!r} has kind {kind!r}; must be one of {list(KINDS)}")
        for p in d.get("paths", []):
            sp.path(p["from"], p["to"], points=p.get("points", ()), oneway=p.get("oneway", False), id=p.get("id"))
        for w in d.get("walls", []):
            sp.wall(w["points"])
        return sp
