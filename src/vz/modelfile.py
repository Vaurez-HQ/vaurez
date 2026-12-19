"""A model as a JSON document: the catalog of block fields, a static check against it, and the
loader that builds the same Model the Python API builds."""
import copy
import inspect
import json
import keyword
import math
import traceback
from collections import namedtuple
from pathlib import Path

import vz
import vz.blocks as blocks
from vz import dist
from vz.blocks.move import VIA
from vz.blocks.queue import DISCIPLINES
from vz.blocks.resource_blocks import PREEMPTED, RELEASE
from vz.blocks.routing import POLICIES
from vz.core.agent import _ENGINE, MAIN_NAMES, TRIGGERS, Agent, event as Event, param as Param, var as AgentVar
from vz.core.block import ON_FULL
from vz.core.entity import Entity, traced
from vz.core import data as dt
from vz.core.errors import SimError
from vz.core.model import Model
from vz.core.statechart import TRIGGERS as SC_TRIGGERS
from vz.core.statechart import branch as sc_branch, final as sc_final, state as sc_state
from vz.core.statechart import statechart as Statechart, transition as sc_transition
from vz.resources.pool import CLOCKS, ResourcePool
from vz.space import Space, look_problems, shapes_problems, style_problems

Field = namedtuple("Field", "kind options", defaults=((),))

DISTS = ("const", "expo", "uniform", "tri", "normal", "lognormal", "erlang", "gamma", "weibull", "empirical")

_CODE, _TIME, _NUMBER, _INT, _FLAG = Field("code"), Field("time"), Field("number"), Field("int"), Field("flag")
_PLACE = Field("place")
_BLOCK = {"capacity": _NUMBER, "on_full": Field("choice", ON_FULL), "accept": _CODE,
          "on_enter": _CODE, "on_exit": _CODE, "on_blocked": _CODE, "place": _PLACE}
_SEIZE = {"resources": Field("quantities"), "alternatives": Field("alternatives"), "priority": _NUMBER,
          "preempt": _FLAG, "timeout": _TIME, "where": _CODE}

# Every constructor parameter (not `id`) of every block type and of pools, with its kind.
CATALOG = {
    "Source": {**_BLOCK, "interarrival": _TIME, "entity": Field("entity"), "limit": _INT},
    "Sink": {**_BLOCK, "lost": _FLAG},
    "Delay": {**_BLOCK, "delay": _TIME},
    "Move": {**_BLOCK, "to": _PLACE, "speed": _TIME, "via": Field("choice", VIA)},
    "Queue": {**_BLOCK, "discipline": Field("choice", DISCIPLINES), "priority": Field("string"),
              "timeout": _TIME, "on_at_head": _CODE},
    "SelectOutput": {**_BLOCK, "probs": Field("list"), "choose": _CODE, "policy": Field("choice", POLICIES),
                     "n": _INT},
    "Seize": {**_BLOCK, **_SEIZE},
    "Release": {**_BLOCK, "resources": Field("pools")},
    "Service": {**_BLOCK, **_SEIZE, "delay": _TIME, "on_preempted": Field("choice", PREEMPTED),
                "release": Field("choice", RELEASE)},
    "Batch": {**_BLOCK, "size": _INT, "close": _CODE, "timeout": _TIME, "permanent": _FLAG,
              "entity": Field("entity"), "on_batch": _CODE},
    "Unbatch": {**_BLOCK},
    "Split": {**_BLOCK, "copies": _INT, "clone": _CODE},
    "Combine": {**_BLOCK, "need": _CODE},
    "Hold": {**_BLOCK, "open": _FLAG, "condition": _CODE},
    "Wait": {**_BLOCK, "condition": _CODE, "timeout": _TIME, "signal_on": Field("pools"), "on_free": _CODE},
    "Custom": {**_BLOCK, "process": _CODE, "inputs": _INT, "outputs": _INT, "start": _CODE},
    "ResourcePool": {"capacity": _NUMBER, "schedule": Field("schedule"), "period": _NUMBER,
                     "failures": Field("failures"), "clock": Field("choice", CLOCKS), "unit_attrs": _CODE,
                     "place": _PLACE},
}


_XY = {"x": _NUMBER, "y": _NUMBER}  # a position on its agent type's canvas: the editor's, never the engine's
_BODY = Field("body")
# Main's and an agent type's elements, and each one's fields with their kinds. The checker and the
# editor go by this table. `name` is a Python identifier; `value` any JSON or {"code": ...};
# `delay` a number >= 0 or code; `interval` a number above 0 or code; `body` Python with `self`.
ELEMENTS = {
    "param": {"name": Field("name"), "default": Field("value"), **_XY},
    "var": {"name": Field("name"), "initial": Field("value"), "traced": _FLAG, **_XY},
    "function": {"name": Field("name"), "args": Field("args"), "body": _BODY, **_XY},
    "event": {"name": Field("name"), "trigger": Field("choice", TRIGGERS), "at": Field("delay"),
              "first": Field("delay"), "every": Field("interval"), "rate": Field("interval"), "action": _BODY, **_XY},
    "population": {"name": Field("name"), "agent": Field("agent"), "size": _INT, "init": Field("init"), **_XY},
    "agent": {"name": Field("name"), "params": Field("elements", ("param",)), "vars": Field("elements", ("var",)),
              "functions": Field("elements", ("function",)), "events": Field("elements", ("event",)),
              "on_startup": _BODY, "on_arrival": _BODY, "on_destroy": _BODY, "on_message": _BODY, **_XY},
}
TRIGGER_KEYS = {"once": ("at",), "cyclic": ("every", "first"), "rate": ("rate",), "manual": ()}
_MAIN_KEYS = {"params": "param", "vars": "var", "functions": "function", "events": "event", "populations": "population"}
_AGENT_KEYS = {"params": "param", "vars": "var", "functions": "function", "events": "event"}
_ACTIONS = ("on_startup", "on_arrival", "on_destroy", "on_message")
_ACTION_ARGS = {"on_message": "msg, sender"}  # the rest take only self


class ModelFileError(SimError):
    """A model document that cannot be built. `problems` holds every {"where", "message"}."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(f"{p['where']}: {p['message']}" for p in self.problems))


def _defaults(cls) -> dict:
    """Parameter name -> default (inspect.Parameter.empty if required), the subclass winning."""
    out = {}
    for c in cls.__mro__:
        if "__init__" in vars(c):
            for name, p in inspect.signature(c.__init__).parameters.items():
                out.setdefault(name, p.default)
    return out


_CLASSES = {**{name: getattr(blocks, name) for name in blocks.__all__}, "ResourcePool": ResourcePool}
_DEFAULTS = {name: _defaults(cls) for name, cls in _CLASSES.items()}
_TOP = ("vz_model", "name", "notes", "seed", "run", "entities", "params", "vars", "functions", "events", "populations",
        "statecharts", "data", "agents", "code", "space", "pools", "blocks", "connections", "charts")
_RUN = ("until", "warmup", "replications")
# Names the engine sets or reads on an entity, which a traced attr would shadow: the class's own,
# plus what Entity.__init__, Model.new_entity, and Batch set on instances.
# ponytail: instance names retyped here; a new public one the engine sets must be added by hand.
_ENTITY_NAMES = {*vars(Entity), "id", "block", "created_at", "held", "members", "at"}
_CONNECTION = ("from", "out", "to", "in")
# What the code namespace provides besides the entity types; an entity type of one of these names would shadow it.
_PROVIDED = {name: getattr(vz, name) for name in vz.__all__} | _CLASSES

# What a checker knows besides the value: the parameter's name and options, and the declared names.
_Ctx = namedtuple("_Ctx", "name options pools entities places")


def _num(v) -> bool:
    """A finite number, not a bool (an int is always finite; isfinite would overflow on a huge one)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and (isinstance(v, int) or math.isfinite(v))


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _pairs(v, second) -> bool:
    return isinstance(v, list) and all(
        isinstance(p, list) and len(p) == 2 and _num(p[0]) and second(p[1]) for p in v)


def _plain(v) -> bool:
    return v is None or isinstance(v, (str, bool)) or _num(v)


def _lines(v) -> bool:
    return isinstance(v, str) or isinstance(v, list) and all(isinstance(line, str) for line in v)


def code_text(code) -> str:
    """The model's code as one text: it is a string, or a list of lines (easier to read and diff in a file)."""
    return code if isinstance(code, str) else "\n".join(code)


def _first(messages):
    return next((m for m in messages if m), None)


def _time(v, ctx):
    if _num(v):
        return None if v >= 0 else "a time must be >= 0"
    if isinstance(v, dict) and "dist" in v:
        if set(v) != {"dist", "args"} or not isinstance(v["args"], list):
            return 'a distribution is {"dist": name, "args": [...]}'
        if v["dist"] not in DISTS:
            return f"unknown distribution {v['dist']!r}; must be one of {list(DISTS)}"
        return _dist_args(v["dist"], v["args"])
    if isinstance(v, dict) and "rate_schedule" in v:
        ok = (set(v) <= {"rate_schedule", "period"} and _pairs(v["rate_schedule"], _num)
              and (v.get("period") is None or _num(v["period"])))
        return None if ok else 'a rate schedule is {"rate_schedule": [[t, rate], ...], "period": number}'
    return 'must be a number >= 0, {"dist": name, "args": [...]}, or {"rate_schedule": [[t, rate], ...]}'


def _dist_args(name, args):
    if name == "empirical":
        ok = len(args) == 1 and isinstance(args[0], list) and args[0] and all(map(_num, args[0]))
        return None if ok else "empirical takes one argument: a non-empty list of numbers"
    want = list(inspect.signature(getattr(dist, name)).parameters)
    if len(args) != len(want) or not all(map(_num, args)):
        return f"{name} takes {len(want)} number{'s' * (len(want) > 1)}: {', '.join(want)}"
    return None


def sampler(value):
    """The distribution a `{"dist": name, "args": [...]}` value names. ValueError, with the check's
    message, for anything else (a number, a rate schedule, a malformed value)."""
    if not (isinstance(value, dict) and "dist" in value):
        raise ValueError('not a distribution: expected {"dist": name, "args": [...]}')
    if message := _time(value, None):
        raise ValueError(message)
    return _time_value(value)


def _pool(v, ctx):
    if not isinstance(v, str):
        return f"expected a pool id, got {v!r}"
    return None if v in ctx.pools else f"no pool {v!r}"


def _pools(v, ctx):
    return _first(_pool(p, ctx) for p in (v if isinstance(v, list) else [v]))


def _quantities(v, ctx):
    if not isinstance(v, dict):
        return _pool(v, ctx)
    return _first(_pool(p, ctx) or (None if _int(q) else f"quantity for {p} must be an int") for p, q in v.items())


def _alternatives(v, ctx):
    if not isinstance(v, list):
        return "must be a list of pool ids or {pool id: quantity} objects"
    return _first(_quantities(a, ctx) for a in v)


def _choice(v, ctx):
    if ctx.name == "on_full" and isinstance(v, dict) and set(v) == {"port"}:
        port = v["port"]  # the block and the port are resolved at build, not here
        ok = isinstance(port, str) and port.count(".") == 1 and all(port.partition(".")[::2])
        return None if ok else 'port must be "block_id.port_name"'
    if ctx.name == "release" and isinstance(v, list):
        return _pools(v, ctx)
    return None if v in ctx.options else f"must be one of {json.dumps(list(ctx.options))}, got {v!r}"


def _failures(v, ctx):
    if not isinstance(v, list) or len(v) != 2:
        return "must be a list of two times: [time to failure, time to repair]"
    return _first(_time(t, ctx) for t in v)


_CHECKS = {
    "number": lambda v, ctx: None if _num(v) else "must be a number",
    "int": lambda v, ctx: None if _int(v) else "must be an int",
    "flag": lambda v, ctx: None if isinstance(v, bool) else "must be true or false",
    "time": _time,
    "choice": _choice,
    "string": lambda v, ctx: None if isinstance(v, str) else "must be a string",
    "list": lambda v, ctx: None if isinstance(v, list) and all(map(_num, v)) else "must be a list of numbers",
    "pools": _pools,
    "quantities": _quantities,
    "alternatives": _alternatives,
    "entity": lambda v, ctx: None if isinstance(v, str) and v in ctx.entities else f"no entity type {v!r}",
    "code": lambda v, ctx: 'must be {"code": "<python expression>"}',
    "schedule": lambda v, ctx: None if _pairs(v, _int) else "must be a list of [t, k] pairs, k an int",
    "failures": _failures,
    "place": lambda v, ctx: None if isinstance(v, str) and v in (ctx.places or ()) else (
        f"no place {v!r}" + ("" if ctx.places is not None else ": the model has no space")),
}

_IMAGES = ("png", "jpg", "jpeg", "webp", "svg")
_SPACE = ("unit", "speed", "width", "height", "image", "origin", "scale", "places", "paths", "walls", "shapes", "looks")
_PLACE_KEYS = {"point": ("x", "y"), "area": ("x", "y", "w", "h", "spots"), "line": ("points", "spacing")}


def _point(p) -> bool:
    return isinstance(p, list) and len(p) == 2 and all(map(_num, p))


def _space_problems(space, add):
    """The problems of a document's `space`. Returns (place ids, the places some path touches)."""
    if not isinstance(space, dict):
        add("space", "must be an object")
        return set(), set()

    def above0(where, v):
        if not (_num(v) and v > 0):
            add(where, "must be a number above 0")

    def points(where, v, least=0):
        if not (isinstance(v, list) and all(map(_point, v))):
            add(where, "must be a list of points, each two numbers")
            return False
        if len(v) < least:
            add(where, f"needs at least {least} points")
        return len(v) >= least

    def items(key):
        value = space.get(key, [])
        if not isinstance(value, list):
            add(f"space.{key}", "must be a list")
            return []
        for i, item in enumerate(value):
            if not isinstance(item, dict):
                add(f"space.{key}[{i}]", "must be an object")
        return [(i, item) for i, item in enumerate(value) if isinstance(item, dict)]

    for key in space:
        if key not in _SPACE:
            add(f"space.{key}", f"unknown key; allowed: {', '.join(_SPACE)}")
    if "unit" in space and not isinstance(space["unit"], str):
        add("space.unit", "must be a string")
    for key in ("speed", "width", "height", "scale"):
        if space.get(key) is not None:
            above0(f"space.{key}", space[key])
    if "origin" in space and not _point(space["origin"]):  # the editor's: where the floor's (0, 0) is on Main's canvas
        add("space.origin", "must be a point: two numbers")
    image = space.get("image")
    if image is not None and not isinstance(image, dict):
        add("space.image", "must be an object")
    elif image is not None:
        for key in image:
            if key not in ("file", "x", "y", "width"):
                add(f"space.image.{key}", "unknown key; allowed: file, x, y, width")
        file = image.get("file")
        if not isinstance(file, str) or not file or "/" in file or "\\" in file or file.startswith("."):
            add("space.image.file", "must be the name of a picture beside the model file, with no folders in it")
        elif file.rsplit(".", 1)[-1].lower() not in _IMAGES or "." not in file:
            add("space.image.file", f"must be a picture: {', '.join(_IMAGES)}")
        for key in ("x", "y"):
            if key in image and not _num(image[key]):
                add(f"space.image.{key}", "must be a number")
        if "width" in image:
            above0("space.image.width", image["width"])

    # The drawing: shapes, and a look per entity type and pool. The page draws them; no code runs here.
    if "shapes" in space:
        for where, msg in shapes_problems(space["shapes"], "space.shapes"):
            add(where, msg)
    looks = space.get("looks", {})
    if not isinstance(looks, dict):
        add("space.looks", "must be an object")
    else:
        for key, group in looks.items():
            if key not in ("entities", "pools"):
                add(f"space.looks.{key}", "unknown key; allowed: entities, pools")
            elif not isinstance(group, dict):
                add(f"space.looks.{key}", "must be an object")
            else:
                for name, look in group.items():
                    for where, msg in look_problems(look, f"space.looks.{key}.{name}"):
                        add(where, msg)

    taken, places = set(), {}

    def new_id(where, id):
        if not isinstance(id, str) or not id.isidentifier() or keyword.iskeyword(id):
            add(where, f"id must be a Python identifier, got {id!r}")
            return False
        if id in taken:
            add(where, f"duplicate id {id!r}; ids are unique across places and paths")
            return False
        taken.add(id)
        return True

    for i, item in items("places"):
        if not new_id(f"space.places[{i}].id", item.get("id")):
            continue
        label, kind = f"space.{item['id']}", item.get("kind")
        places[item["id"]] = item
        if not isinstance(kind, str) or kind not in _PLACE_KEYS:
            add(f"{label}.kind", f"must be one of {json.dumps(list(_PLACE_KEYS))}, got {kind!r}")
            continue
        for key in item:
            if key not in ("id", "kind", "anchor", "style", *_PLACE_KEYS[kind]):
                add(f"{label}.{key}", f"unknown key for a {kind}; allowed: {', '.join(('anchor', 'style', *_PLACE_KEYS[kind]))}")
        if "style" in item:
            for where, msg in style_problems(item["style"], f"{label}.style"):
                add(where, msg)
        if "anchor" in item and not _point(item["anchor"]):
            add(f"{label}.anchor", "must be a point: two numbers")
        if kind == "line":
            points(f"{label}.points", item.get("points"), 2)
            if "spacing" in item:
                above0(f"{label}.spacing", item["spacing"])
            continue
        box = True
        for key in ("x", "y"):
            if not _num(item.get(key)):
                add(f"{label}.{key}", "must be a number")
                box = False
        if kind == "area":
            for key in ("w", "h"):
                above0(f"{label}.{key}", item.get(key))
                box = box and _num(item.get(key)) and item[key] > 0
            if "spots" in item and points(f"{label}.spots", item["spots"]) and box and not all(
                    item["x"] <= sx <= item["x"] + item["w"] and item["y"] <= sy <= item["y"] + item["h"]
                    for sx, sy in item["spots"]):
                add(f"{label}.spots", "a spot is outside the area")

    touched = set()
    for i, item in items("paths"):
        if not new_id(f"space.paths[{i}].id", item.get("id")):
            continue
        label = f"space.{item['id']}"
        for key in item:
            if key not in ("id", "from", "to", "points", "oneway"):
                add(f"{label}.{key}", "unknown key; allowed: from, to, points, oneway")
        ends = True
        for key in ("from", "to"):
            if not isinstance(item.get(key), str) or item[key] not in places:
                add(f"{label}.{key}", f"no place {item.get(key)!r}")
                ends = False
        if ends and item["from"] == item["to"]:
            add(label, f"a path from {item['from']!r} to itself")
        elif ends:
            touched |= {item["from"], item["to"]}
        if "points" in item:
            points(f"{label}.points", item["points"])
        if "oneway" in item and not isinstance(item["oneway"], bool):
            add(f"{label}.oneway", "must be true or false")
    for i, item in items("walls"):
        points(f"space.walls[{i}]", item.get("points"), 2)
    return set(places), touched


def _move_problems(doc, block_items, place_ids, touched, add):
    """What a Move needs from the rest of the document: a destination, a route to it, and entities
    that are somewhere. Skips whatever is written as code: only a build can know that."""
    blocks = {item["id"]: item for label, item in block_items if label == item.get("id")}
    after = {}  # block id -> ids of the blocks its outputs lead to
    for c in doc.get("connections", []) if isinstance(doc.get("connections"), list) else []:
        if isinstance(c, dict) and all(isinstance(c.get(k), str) and c[k] in blocks for k in ("from", "to")):
            after.setdefault(c["from"], []).append(c["to"])
    moves = {id: b for id, b in blocks.items() if b.get("type") == "Move"}
    if moves and "space" not in doc:
        for id in moves:
            add(id, "a Move needs a space: add `space` to the model")
        return
    for id, b in moves.items():
        to = b.get("to")
        if to is None:
            nxt = next(iter(after.get(id, [])), None)
            to = blocks[nxt].get("place") if nxt else None
            if nxt and to is None:
                add(f"{id}.to", f"no `to`, and {nxt}, the block after it, has no place")
        if isinstance(to, str) and to in place_ids and to not in touched and b.get("via", "paths") == "paths":
            add(f"{id}.to", f"no path reaches {to}; draw one, or set via to straight")
    # Entities made by a Source with no place have no location until a placed block or a Move.
    for src, b in blocks.items():
        if b.get("type") != "Source" or b.get("place") is not None:
            continue
        seen, todo = set(), list(after.get(src, []))
        while todo:
            id = todo.pop()
            if id in seen:
                continue
            seen.add(id)
            if blocks[id].get("place") is not None:
                continue  # entering a placed block gives the location, and a Move can be one
            if id in moves:
                add(id, f"entities from {src} reach it with no location: give {src}, or a block between them, a place")
            else:
                todo += after.get(id, [])




def problems(doc) -> list:
    """Every problem in a model document, each {"where", "message"}. Checks the document against
    the catalog only: runs no code, builds nothing, never raises on a bad document."""
    out = []

    def add(where, message, warning=False):
        out.append({"where": where, "message": message, **({"warning": True} if warning else {})})

    def objects(key):
        """The (index, object) items of the top-level list `key`, reporting anything else."""
        items = doc.get(key, [])
        if not isinstance(items, list):
            add(key, "must be a list")
            return []
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                add(f"{key}[{i}]", "must be an object")
        return [(i, item) for i, item in enumerate(items) if isinstance(item, dict)]

    def named(key, allowed, ok):
        """Check the name and keys of each `entities` or `vars` item; yield (where, item) for the good names."""
        seen = set()
        for i, item in objects(key):
            name = item.get("name")
            if not isinstance(name, str) or not ok(name):
                add(f"{key}[{i}].name", f"needs a name, got {name!r}")
                continue
            if name in seen:
                add(f"{key}.{name}", f"duplicate name {name!r}")
            seen.add(name)
            for k in item:
                if k not in allowed:
                    add(f"{key}.{name}.{k}", f"unknown key; allowed: {', '.join(allowed)}")
            yield f"{key}.{name}", item

    def ids(key, taken):
        """Give each item a label (its id, or its position without one); report bad and duplicate ids."""
        labelled = []
        for i, item in objects(key):
            id = item.get("id")
            if not isinstance(id, str) or not id.isidentifier() or keyword.iskeyword(id):
                add(f"{key}[{i}].id", f"id must be a Python identifier, got {id!r}")
                labelled.append((f"{key}[{i}]", item))
                continue
            if id in taken:
                add(f"{key}[{i}].id", f"duplicate id {id!r}; ids are unique across blocks and pools")
            taken.add(id)
            labelled.append((id, item))
        return labelled

    def fields(label, item, type_name, skip):
        catalog, defaults = CATALOG[type_name], _DEFAULTS[type_name]
        for key, value in item.items():
            if key in skip:
                continue
            if key not in catalog:
                add(f"{label}.{key}", f"unknown key for {type_name}; allowed: {', '.join(catalog)}")
            elif isinstance(value, dict) and set(value) == {"code"}:
                # ponytail: any {"code": ...} object is code, so a pool whose id is "code" cannot be
                # the only key of a quantities object; name the pool something else or use a code field.
                if not isinstance(value["code"], str):
                    add(f"{label}.{key}", "code must be a string of Python")
            elif value is None and (defaults[key] is None or (type_name, key) == ("Custom", "process")):
                pass  # null says the Python default; a Custom block with only `start` has no process
            else:
                field = catalog[key]
                message = _CHECKS[field.kind](value, _Ctx(key, field.options, pool_ids, entity_names, place_ids))
                if message:
                    add(f"{label}.{key}", message)
        for key in catalog:
            if defaults[key] is inspect.Parameter.empty and key not in item:
                add(f"{label}.{key}", f"{type_name} needs {key}")

    if not isinstance(doc, dict):
        return [{"where": "", "message": "a model document must be a JSON object"}]
    if type(doc.get("vz_model")) is not int or doc["vz_model"] != 1:
        add("vz_model", f"must be 1, got {doc.get('vz_model')!r}")
    for key in doc:
        if key not in _TOP:
            add(str(key), f"unknown key; allowed: {', '.join(_TOP)}")
    for key, ok, want in (("name", lambda v: isinstance(v, str), "a string"), ("seed", _int, "an int"),
                          ("notes", lambda v: isinstance(v, str), "a string"),
                          ("code", _lines, "a string of Python, or a list of lines")):
        if key in doc and not ok(doc[key]):
            add(key, f"must be {want}")

    run = doc.get("run", {})
    if not isinstance(run, dict):
        add("run", "must be an object")
        run = {}
    for key, value in run.items():
        if key not in _RUN:
            add(f"run.{key}", f"unknown key; allowed: {', '.join(_RUN)}")
        elif key == "replications" and not (_int(value) and value >= 1):
            add(f"run.{key}", "must be an int >= 1")
        elif key == "until" and not (_num(value) and value > 0):
            add(f"run.{key}", "must be a number > 0")
        elif key == "warmup" and not (_num(value) and value >= 0):
            add(f"run.{key}", "must be a number >= 0")
        elif key == "warmup" and _num(run.get("until")) and value >= run["until"]:
            add(f"run.{key}", "must be less than until")

    entity_names = set()
    for where, item in named("entities", ("name", "attrs"), str.isidentifier):
        entity_names.add(item["name"])
        if (keyword.iskeyword(item["name"]) or item["name"] in _PROVIDED or item["name"] == "model"
                or item["name"].startswith("__")):
            add(f"{where}.name", f"{item['name']!r} is a Python keyword or a name the code already has")
        attrs = item.get("attrs", {})
        if not isinstance(attrs, dict) or not all(isinstance(a, str) and a.isidentifier() for a in attrs):
            add(f"{where}.attrs", "must be an object of attribute name: default")
        elif taken_names := sorted(a for a in attrs if a in _ENTITY_NAMES or a.startswith("_")):
            add(f"{where}.attrs", f"{', '.join(taken_names)}: the engine uses these names on an entity")
        elif not all(_plain(d) or isinstance(d, list) and all(map(_plain, d)) for d in attrs.values()):
            add(f"{where}.attrs", "a default must be a number, string, true, false, null, or a list of those")
    agent_names = _agents_problems(doc, entity_names, add)

    place_ids, touched = _space_problems(doc["space"], add) if "space" in doc else (None, set())
    taken = set()
    pools = ids("pools", taken)
    pool_ids = set(taken)
    block_items = ids("blocks", taken)
    block_ids = {item["id"] for label, item in block_items if label == item.get("id")}
    for label, item in pools:
        fields(label, item, "ResourcePool", ("id", "x", "y"))
    for label, item in block_items:
        if not isinstance(item.get("type"), str) or item["type"] not in CATALOG or item["type"] == "ResourcePool":
            add(f"{label}.type", f"unknown block type {item.get('type')!r}")
        else:
            fields(label, item, item["type"], ("id", "type", "x", "y"))
    for label, item in pools + block_items:
        for key in ("x", "y"):  # canvas positions: the editor's, never the engine's
            if key in item and not _num(item[key]):
                add(f"{label}.{key}", "must be a number")

    for i, item in objects("connections"):
        for key in item:
            if key not in _CONNECTION:
                add(f"connections[{i}].{key}", f"unknown key; allowed: {', '.join(_CONNECTION)}")
        for key in _CONNECTION:
            value = item.get(key)
            if key not in item:
                add(f"connections[{i}].{key}", "missing")
            elif not isinstance(value, str) or not value:
                add(f"connections[{i}].{key}", "must be a non-empty string")
            elif key in ("from", "to") and value not in block_ids:
                add(f"connections[{i}].{key}", f"no block {value!r}")
    _move_problems(doc, block_items, place_ids or set(), touched, add)
    _main_problems(doc, agent_names, entity_names, taken, add)
    _charts_problems(doc, pool_ids, block_ids, add)
    return out


def errors(found) -> list:
    """The problems that stop a build: all but the warnings (an unreachable state)."""
    return [p for p in found if not p.get("warning")]


def _is_code(v) -> bool:
    return isinstance(v, dict) and set(v) == {"code"}


def _is_name(v) -> bool:
    return isinstance(v, str) and v.isidentifier() and not keyword.iskeyword(v) and not v.startswith("_")


def _json_value(v) -> bool:
    if _plain(v):
        return True
    if isinstance(v, list):
        return all(map(_json_value, v))
    return isinstance(v, dict) and all(isinstance(k, str) and _json_value(x) for k, x in v.items())


def _element_problems(where, item, kind, add, agents=None, main=False):
    """The problems of one element against ELEMENTS[kind]. `where` names it."""
    fields = ELEMENTS[kind]
    for key, value in item.items():
        if key not in fields:
            add(f"{where}.{key}", f"unknown key for a {kind}; allowed: {', '.join(fields)}")
            continue
        f, at = fields[key].kind, f"{where}.{key}"
        if _is_code(value) and f in ("value", "delay", "interval"):
            if not isinstance(value["code"], str):
                add(at, "code must be a string of Python")
        elif f == "value" and not _json_value(value):
            add(at, "must be a JSON value")
        elif f == "delay" and not (_num(value) and value >= 0):
            add(at, 'must be a number >= 0 or {"code": "<python expression>"}')
        elif f == "interval" and not (_num(value) and value > 0):
            add(at, 'must be a number above 0 or {"code": "<python expression>"}')
        elif f == "body" and not _lines(value):
            add(at, "must be Python: a string, or a list of lines")
        elif f == "args" and not (isinstance(value, str) and all(
                _is_name(a.strip()) for a in value.split(",") if a.strip())):
            add(at, "must be argument names separated by commas")
        elif f in ("number", "int", "flag", "choice") and key != "name":
            message = _CHECKS[f](value, _Ctx(key, fields[key].options, (), (), ()))
            if message:
                add(at, message)
    if kind == "var" and item.get("traced", True) and main and "initial" in item and not _num(item["initial"]):
        add(f"{where}.initial", "must be a number (a var that is not traced may hold any value)")
    if kind == "event":
        trigger = item.get("trigger", "manual")
        if isinstance(trigger, str) and trigger in TRIGGER_KEYS:  # a list or object is reported by the choice check
            for key in ("at", "first", "every", "rate"):
                if key in item and key not in TRIGGER_KEYS[trigger]:
                    add(f"{where}.{key}", f"a {trigger} event takes {', '.join(TRIGGER_KEYS[trigger]) or 'no time'}")
            for key in TRIGGER_KEYS[trigger][:1]:
                if key not in item:
                    add(f"{where}.{key}", f"a {trigger} event needs {key}")
        if not str(code_text(item.get("action", "")) if _lines(item.get("action", "")) else "x").strip():
            add(f"{where}.action", "an event needs an action")
    if kind == "population":
        size = item.get("size", 0)
        if _int(size) and size < 0:
            add(f"{where}.size", "must be an int >= 0")
        agent = item.get("agent")
        if not isinstance(agent, str):
            add(f"{where}.agent", f"must be the name of an agent type, got {json.dumps(agent)[:60]}")
            agent = None  # nothing below may look it up
        elif agents is not None and agent not in agents:
            add(f"{where}.agent", f"{agent!r} is an entity type; a population holds an agent type" if agent in agents.get(
                None, ()) else f"no agent type {agent!r}")
        init = item.get("init", {})
        if not isinstance(init, dict):
            add(f"{where}.init", "must be an object of param or var name: value")
        elif agent is not None and agent in (agents or {}):
            for k, v in init.items():
                if k != "at" and k not in agents[agent]:
                    add(f"{where}.init.{k}", f"{agent} has no param or var {k!r}")
                elif not (_is_code(v) or _json_value(v)):
                    add(f"{where}.init.{k}", "must be a JSON value or code")


def _elements(doc, key, where, add):
    """The (label, item) of each element in `doc[key]`, a list of objects with a name."""
    items = doc.get(key, [])
    if not isinstance(items, list):
        add(where, "must be a list")
        return []
    out = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            add(f"{where}[{i}]", "must be an object")
        elif not _is_name(item.get("name")):
            add(f"{where}[{i}].name", f"needs a name that is a Python identifier, got {item.get('name')!r}")
        else:
            out.append((f"{where}.{item['name']}", item))
    return out


def _agents_problems(doc, entity_names, add) -> dict:
    """Check `agents`. Returns {type name: its param and var names, None: the entity types}."""
    out = {None: set(entity_names)}
    taken_types = set(entity_names)
    for label, item in _elements(doc, "agents", "agents", add):
        name = item["name"]
        if name in taken_types:
            add(label, f"duplicate name {name!r}; agent and entity types share their names")
            continue
        taken_types.add(name)
        if name in _PROVIDED or name == "model":
            add(f"{label}.name", f"{name!r} is a name the code already has")
        for key in item:
            if key not in ELEMENTS["agent"] and key not in ("statecharts", "data"):
                add(f"{label}.{key}", f"unknown key for an agent type; allowed: {', '.join(ELEMENTS['agent'])}")
        for key in _ACTIONS:
            if key in item and not _lines(item[key]):
                add(f"{label}.{key}", "must be Python: a string, or a list of lines")
        seen, fields = set(), set()
        for key, kind in _AGENT_KEYS.items():
            for where, el in _elements(item, key, f"{label}.{key}", add):
                n = el["name"]
                if n in seen:
                    add(where, f"duplicate name {n!r} in agent type {name}")
                elif n in _ENGINE or n in vars(Agent):
                    add(f"{where}.name", f"the engine uses the name {n!r} on an agent")
                seen.add(n)
                if key in ("params", "vars"):
                    fields.add(n)
                _element_problems(where, el, kind, add)
        for where, el in _elements(item, "statecharts", f"{label}.statecharts", add):
            n = el["name"]
            if n in seen:
                add(where, f"duplicate name {n!r} in agent type {name}")
            elif n in _ENGINE or n in vars(Agent):
                add(f"{where}.name", f"the engine uses the name {n!r} on an agent")
            seen.add(n)
            _chart_problems(where, el, add)
        for where, el in _elements(item, "data", f"{label}.data", add):
            n = el["name"]
            if n in seen:
                add(where, f"duplicate name {n!r} in agent type {name}")
            elif n in _ENGINE or n in vars(Agent):
                add(f"{where}.name", f"the engine uses the name {n!r} on an agent")
            seen.add(n)
            _data_problems(where, el, add)
        out[name] = fields
    return out


def _main_problems(doc, agents, entity_names, block_ids, add):
    """Check Main's elements: params, vars, functions, events, populations."""
    seen = set()
    for key, kind in _MAIN_KEYS.items():
        for where, item in _elements(doc, key, key, add):
            n = item["name"]
            if n in seen or n in block_ids:
                add(where, f"duplicate name {n!r}; names are unique across main's elements, blocks, and pools")
            elif n in MAIN_NAMES:
                add(f"{where}.name", f"{n!r} is a name main already has")
            seen.add(n)
            _element_problems(where, item, kind, add, agents=agents if kind == "population" else None, main=True)
    for where, item in _elements(doc, "statecharts", "statecharts", add):
        n = item["name"]
        if n in seen or n in block_ids:
            add(where, f"duplicate name {n!r}; names are unique across main's elements, blocks, and pools")
        elif n in MAIN_NAMES:
            add(f"{where}.name", f"{n!r} is a name main already has")
        seen.add(n)
        _chart_problems(where, item, add, main=True)
    held = {p.get("agent") for p in doc.get("populations", []) if isinstance(p, dict) and isinstance(p.get("agent"), str)} \
        if isinstance(doc.get("populations"), list) else set()
    owners = {}  # a data element's name -> the agent type a population holds that has one
    for a in doc.get("agents", []) if isinstance(doc.get("agents"), list) else []:
        if isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"] in held:
            for d in a.get("data", []) if isinstance(a.get("data"), list) else []:
                if isinstance(d, dict) and isinstance(d.get("name"), str):
                    if owners.get(d["name"], a["name"]) != a["name"]:
                        add(f"agents.{a['name']}.data.{d['name']}", f"a data element's name is unique in the model: "
                                                                     f"agent type {owners[d['name']]} has one named {d['name']!r}")
                    owners.setdefault(d["name"], a["name"])
    for where, item in _elements(doc, "data", "data", add):
        n = item["name"]
        if n in seen or n in block_ids:
            add(where, f"duplicate name {n!r}; names are unique across main's elements, blocks, and pools")
        elif n in MAIN_NAMES:
            add(f"{where}.name", f"{n!r} is a name main already has")
        elif n in owners:
            add(where, f"a data element's name is unique in the model: agent type {owners[n]} has one named {n!r}")
        seen.add(n)
        _data_problems(where, item, add)


DATA_KEYS = {"dataset": ("value", "every", "first", "keep"), "statistics": ("continuous",),
             "histogram": ("bins", "low", "high"), "output": ("value",)}
_DATA_COMMON = ("name", "kind", "x", "y")


def _data_problems(where, item, add):
    """The problems of one data element document."""
    kind = item.get("kind")
    if not isinstance(kind, str) or kind not in DATA_KEYS:
        add(f"{where}.kind", f"must be one of {', '.join(DATA_KEYS)}")
        return
    allowed = (*_DATA_COMMON, *DATA_KEYS[kind])
    for key, v in item.items():
        at = f"{where}.{key}"
        if key not in allowed:
            add(at, f"unknown key for a {kind}; allowed: {', '.join(allowed)}")
        elif key in ("x", "y") and not _num(v):
            add(at, "must be a number")
        elif key == "value" and _is_code(v):
            if not isinstance(v["code"], str):
                add(at, "code must be a string of Python")
        elif key == "value" and not _num(v):
            add(at, 'must be a number or {"code": "<python expression of self>"}')
        elif key == "every" and not (_num(v) and v > 0):
            add(at, "must be a number above 0")
        elif key == "first" and not (_num(v) and v >= 0):
            add(at, "must be a number >= 0")
        elif key in ("keep", "bins") and not (v is None and key == "keep" or _int(v) and v >= 1):
            add(at, "must be an int >= 1")
        elif key == "continuous" and not isinstance(v, bool):
            add(at, "must be true or false")
        elif key in ("low", "high") and not (v is None or _num(v)):
            add(at, "must be a number or null")
    if kind == "output" and "value" not in item:
        add(f"{where}.value", "an output needs a value")
    if kind == "dataset" and ("value" in item) != ("every" in item):
        add(f"{where}.value", "value and every go together")
    if kind == "histogram" and _num(item.get("low")) and _num(item.get("high")) and not item["low"] < item["high"]:
        add(f"{where}.low", "must be below high")


CHART_KINDS = ("time_plot", "time_stack", "plot", "bar", "stack", "pie", "histogram")
CHART_KEYS = ("name", "kind", "title", "x", "y", "w", "h", "series", "window", "y_min", "y_max", "legend")
SERIES_KEYS = ("title", "source", "color")
_TIME_KINDS = ("time_plot", "time_stack")
_SOURCE_FORM = ('must be ["var", name], ["population", name, "size" or "<statechart>.<state>"], ["pool", id, "in_use" '
                'or "utilization"], ["block", id, "contents"], or ["data", name]')
_DATA_WORDS = {"dataset": "Data Set", "statistics": "Statistics", "histogram": "histogram data", "output": "output"}


def _charts_problems(doc, pool_ids, block_ids, add):
    """The problems of `charts`: keys, numbers, and each series' source against what the model has."""
    def items(x, key):
        v = x.get(key) if isinstance(x, dict) else None
        return [y for y in v if isinstance(y, dict)] if isinstance(v, list) else []

    def name(x):
        return x.get("name") if isinstance(x.get("name"), str) else None

    traced = {name(v) for v in items(doc, "vars") if v.get("traced", True) is not False}
    agents = {name(a): a for a in items(doc, "agents")}
    pops = {name(p): p.get("agent") for p in items(doc, "populations")}
    kinds = {name(d): d["kind"] if isinstance(d.get("kind"), str) and d["kind"] in DATA_KEYS else None for o in [doc, *(a for a in agents.values() if a.get("name") in pops.values())]
             for d in items(o, "data")}

    def leaves(agent, chart):
        states = items(next((c for c in items(agents.get(agent), "statecharts") if name(c) == chart), None), "states")
        parents = {s.get("parent") for s in states if isinstance(s.get("parent"), str)}
        return [n for s in states if (n := name(s)) and n not in parents and s.get("kind", "state") != "branch"], \
            any(name(c) == chart for c in items(agents.get(agent), "statecharts"))

    def source(src, chart_kind):
        """A problem with one series' source, or None."""
        if not (isinstance(src, list) and src and all(isinstance(x, str) for x in src)
                and (src[0] in ("var", "data") and len(src) == 2 or src[0] in ("population", "pool", "block") and len(src) == 3)
                and (src[0] != "pool" or src[2] in ("in_use", "utilization"))
                and (src[0] != "block" or src[2] == "contents")):
            return _SOURCE_FORM
        scope, id = src[0], src[1]
        if scope == "var" and id not in traced:
            return f"no traced var {id!r} of main"
        if scope == "pool" and id not in pool_ids:
            return f"no pool {id!r}"
        if scope == "block" and id not in block_ids:
            return f"no block {id!r}"
        if scope == "population":
            if id not in pops:
                return f"no population {id!r}"
            if src[2] != "size":
                chart, _, state = src[2].partition(".")
                agent = pops[id]
                got, has = leaves(agent, chart) if isinstance(agent, str) else ([], False)
                if not has:
                    return f"{agent} has no statechart {chart!r}"
                if state not in got:
                    return f"{agent}'s statechart {chart} has no leaf state {state!r}"
        if scope == "data" and id not in kinds:
            return f"no data element {id!r}"
        if scope == "data" and kinds[id] is None:
            return None  # its kind is reported where it is declared
        what = f"{_DATA_WORDS.get(kinds[id], 'data')} {id!r}" if scope == "data" else f"{scope} {id!r}"
        if chart_kind in _TIME_KINDS and scope == "data" and kinds[id] != "dataset":
            return f"a {chart_kind} cannot draw {what}; it takes a var, a population, a pool, a block, or a Data Set"
        if chart_kind == "plot" and not (scope == "data" and kinds[id] == "dataset"):
            return f"a plot cannot draw {what}; it takes Data Sets"
        if chart_kind == "histogram" and not (scope == "data" and kinds[id] in ("histogram", "statistics")):
            return f"a histogram cannot draw {what}; it takes Histogram Data or Statistics"
        return None

    if "charts" in doc and not isinstance(doc["charts"], list):
        add("charts", "must be a list")
        return
    seen = set()
    for i, c in enumerate(doc.get("charts", [])):
        if not isinstance(c, dict):
            add(f"charts[{i}]", "must be an object")
            continue
        if not _is_name(c.get("name")):
            add(f"charts[{i}].name", f"needs a name that is a Python identifier, got {c.get('name')!r}")
            continue
        where = f"charts.{c['name']}"
        if c["name"] in seen:
            add(where, f"duplicate chart name {c['name']!r}")
        seen.add(c["name"])
        kind = c.get("kind")
        if not isinstance(kind, str) or kind not in CHART_KINDS:
            add(f"{where}.kind", f"must be one of {', '.join(CHART_KINDS)}")
            kind = None
        for key, v in c.items():
            at = f"{where}.{key}"
            if key not in CHART_KEYS:
                add(at, f"unknown key for a chart; allowed: {', '.join(CHART_KEYS)}")
            elif key == "title" and not isinstance(v, str):
                add(at, "must be a string")
            elif key in ("x", "y", "y_min", "y_max") and not _num(v):
                add(at, "must be a number")
            elif key in ("w", "h", "window") and not (_num(v) and v > 0):
                add(at, "must be a number above 0")
            elif key == "window" and kind is not None and kind not in _TIME_KINDS:
                add(at, "only a time_plot or time_stack takes a window")
            elif key == "legend" and not isinstance(v, bool):
                add(at, "must be true or false")
        if _num(c.get("y_min")) and _num(c.get("y_max")) and not c["y_min"] < c["y_max"]:
            add(f"{where}.y_max", "must be above y_min")
        series = c.get("series")
        if not isinstance(series, list):
            add(f"{where}.series", "must be a list of series" if "series" in c else "a chart needs at least one series")
            continue
        if not series:
            add(f"{where}.series", "a chart needs at least one series")
        for j, sr in enumerate(series):
            at = f"{where}.series[{j}]"
            if not isinstance(sr, dict):
                add(at, "must be an object")
                continue
            for key, v in sr.items():
                if key not in SERIES_KEYS:
                    add(f"{at}.{key}", f"unknown key for a series; allowed: {', '.join(SERIES_KEYS)}")
                elif key in ("title", "color") and not isinstance(v, str):
                    add(f"{at}.{key}", "must be a string")
            if "source" not in sr:
                add(f"{at}.source", "a series needs a source")
            elif kind is not None and (message := source(sr["source"], kind)):
                add(f"{at}.source", message)


_CHART = ("name", "initial", "states", "transitions", "x", "y")
STATE_KEYS = ("name", "kind", "parent", "initial", "on_enter", "on_exit", "x", "y", "w", "h", "fill")
TRANSITION_KEYS = ("name", "from", "to", "trigger", *SC_TRIGGERS, "guard", "action", "internal", "default")
STATE_KINDS = ("state", "branch", "final")
_NOT_ON = {"branch": ("initial", "on_enter", "on_exit"), "final": ("initial", "on_exit")}


def _chart_problems(where, c, add, main=False):
    """The problems of one statechart (an agent type's or main's). Never raises on any JSON value."""
    bad = []

    def add(where, message, warning=False, _add=add):
        bad.append(where)
        _add(where, message, warning)

    def show(v):
        return repr(v) if isinstance(v, str) else json.dumps(v)[:60]

    for key in c:
        if key not in _CHART:
            add(f"{where}.{key}", f"unknown key for a statechart; allowed: {', '.join(_CHART)}")
    for key in ("x", "y"):
        if key in c and not _num(c[key]):
            add(f"{where}.{key}", "must be a number")

    def items(key):
        v = c.get(key, [])
        if isinstance(v, list):
            return v
        add(f"{where}.{key}", "must be a list")
        return []

    by, kinds = {}, {}
    for i, st in enumerate(items("states")):
        sw = f"{where}.states[{i}]"
        if not isinstance(st, dict):
            add(sw, "must be an object")
            continue
        name = st.get("name")
        if not isinstance(name, str) or not name:
            add(f"{sw}.name", f"needs a name: a non-empty string, got {json.dumps(name)[:60]}")
            continue
        sw = f"{where}.states.{name}"
        if name in by:
            add(sw, f"two states named {name!r}")
            continue
        by[name] = st
        kind = st.get("kind", "state")
        if not (isinstance(kind, str) and kind in STATE_KINDS):
            add(f"{sw}.kind", f"must be one of {', '.join(STATE_KINDS)}")
            kind = "state"
        kinds[name] = kind
        for key, v in st.items():
            if key not in STATE_KEYS:
                add(f"{sw}.{key}", f"unknown key for a state; allowed: {', '.join(STATE_KEYS)}")
            elif key in _NOT_ON.get(kind, ()):
                add(f"{sw}.{key}", f"a {kind} has no {key}")
            elif key in ("on_enter", "on_exit") and not _lines(v):
                add(f"{sw}.{key}", "must be Python: a string, or a list of lines")
            elif key in ("x", "y", "w", "h") and not _num(v):
                add(f"{sw}.{key}", "must be a number")
            elif key == "fill" and not isinstance(v, str):
                add(f"{sw}.{key}", "must be a colour, a string")
    children = {n: [] for n in by}
    for n, st in by.items():
        p = st.get("parent")
        if p is None:
            continue
        if not isinstance(p, str) or p not in by:
            add(f"{where}.states.{n}.parent", f"no state {show(p)}")
        elif kinds[p] != "state":
            add(f"{where}.states.{n}.parent", f"{p} is a {kinds[p]}; a parent must be a state")
        else:
            children[p].append(n)
    for n in by:
        seen, x = set(), n
        while x in children and x not in seen:
            seen.add(x)
            x = next((p for p, cs in children.items() if x in cs), None)
        if x is not None and x in seen:
            add(f"{where}.states.{n}.parent", f"parent loop through {x!r}")
            children = {k: [] for k in by}  # nothing below may walk the loop
            break
    for n, st in by.items():
        ini = st.get("initial")
        if children[n] and ini is None:
            add(f"{where}.states.{n}", f"composite state {n} needs an initial child")
        elif ini is not None and kinds[n] == "state":
            if not children[n]:
                add(f"{where}.states.{n}.initial", f"{n} has no children, so no initial")
            elif not isinstance(ini, str) or ini not in children[n]:
                add(f"{where}.states.{n}.initial", f"{show(ini)} is not a child of {n}")
            elif kinds[ini] == "branch":
                add(f"{where}.states.{n}.initial", f"{ini!r} is a branch")
    ini = c.get("initial")
    if ini is None:
        add(f"{where}.initial", "no initial state")
    elif not isinstance(ini, str) or ini not in by:
        add(f"{where}.initial", f"no state {show(ini)}")
    elif kinds[ini] == "branch":
        add(f"{where}.initial", f"{ini!r} is a branch")
    out, names = {n: [] for n in by}, set()
    for i, t in enumerate(items("transitions")):
        tw = f"{where}.transitions[{i}]"
        if not isinstance(t, dict):
            add(tw, "must be an object")
            continue
        if "name" in t:
            if not _is_name(t["name"]):
                add(f"{tw}.name", f"must be a Python identifier, got {json.dumps(t['name'])[:60]}")
            elif t["name"] in names:
                add(f"{tw}.name", f"two transitions named {t['name']!r}")
            else:
                names.add(t["name"])
                tw = f"{where}.transitions.{t['name']}"
        for key in t:
            if key not in TRANSITION_KEYS:
                add(f"{tw}.{key}", f"unknown key for a transition; allowed: {', '.join(TRANSITION_KEYS)}")
        ends = []
        for key in ("from", "to"):
            v = t.get(key)
            if key not in t:
                add(f"{tw}.{key}", "missing")
            elif not isinstance(v, str) or v not in by:
                add(f"{tw}.{key}", f"no state {show(v)}")
            else:
                ends.append(v)
        src = t["from"] if len(ends) == 2 or (ends and ends[0] == t.get("from")) else None
        given = [k for k in SC_TRIGGERS if k in t]
        for key in ("internal", "default"):
            if key in t and not isinstance(t[key], bool):
                add(f"{tw}.{key}", "must be true or false")
        if src is not None and kinds[src] == "branch":
            if "trigger" in t or set(given) - {"condition"}:
                add(tw, f"a transition out of branch {src} takes no trigger, only a condition or default")
            elif ("condition" in t) == (t.get("default") is True):
                add(tw, f"out of branch {src} it needs a condition or default: true, one of them")
            for key in ("guard", "internal"):
                if t.get(key) not in (None, False):
                    add(f"{tw}.{key}", f"a transition out of branch {src} has no {key}")
            out[src].append(t)
        else:
            if src is not None and kinds[src] == "final":
                add(f"{tw}.from", f"no transition leaves final state {src}")
            if t.get("default") is True:
                add(f"{tw}.default", "default only goes out of a branch")
            trig = t.get("trigger")
            if "trigger" not in t:
                add(f"{tw}.trigger", f"missing: one of {', '.join(SC_TRIGGERS)}")
            elif not (isinstance(trig, str) and trig in SC_TRIGGERS):
                add(f"{tw}.trigger", f"must be one of {', '.join(SC_TRIGGERS)}")
            else:
                if trig == "arrival" and main:
                    add(f"{tw}.trigger", "main does not move, so it has no arrival trigger")
                if trig != "arrival" and trig not in t:
                    add(f"{tw}.{trig}", f"a {trig} transition needs {trig}")
                extra = [k for k in given if k != trig]
                if extra:
                    add(tw, f"two triggers: {trig} and {' and '.join(extra)}; give one")
            if src is not None:
                out[src].append(t)
        if t.get("internal") is True and len(ends) == 2 and ends[0] != ends[1]:
            add(tw, "an internal transition goes from a state to itself")
        for key in ("timeout", "rate"):
            if key in t and not (_is_code(t[key]) and isinstance(t[key]["code"], str) or _num(t[key]) and t[key] >= 0):
                add(f"{tw}.{key}", 'must be a number >= 0 or {"code": "<python expression>"}')
        for key in ("condition", "guard"):
            if key in t and not (_is_code(t[key]) and isinstance(t[key]["code"], str)):
                add(f"{tw}.{key}", 'must be {"code": "<python expression>"}')
        if "message" in t and not (_is_code(t["message"]) and isinstance(t["message"]["code"], str)
                                   or not _is_code(t["message"]) and _json_value(t["message"]) and t["message"] is not None):
            add(f"{tw}.message", 'must be a JSON value or {"code": "<python expression of self and msg>"}')
        if "arrival" in t and t["arrival"] is not True:
            add(f"{tw}.arrival", "must be true (or leave it out)")
        if "action" in t and not _lines(t["action"]):
            add(f"{tw}.action", "must be Python: a string, or a list of lines")
    for n, kind in kinds.items():
        if kind == "branch":
            if not out[n]:
                add(f"{where}.states.{n}", f"branch {n} has no transition out")
            elif any(t.get("default") is True for t in out[n][:-1]):
                add(f"{where}.states.{n}", f"branch {n}: default must be the last of its transitions")
    if not bad:  # a warning, not an error, and only on a chart with no error: an unreachable state stops nothing
        reach, todo = set(), [ini]
        while todo:
            n = todo.pop()
            x = n
            while x is not None and x not in reach:  # entering a state enters its ancestors
                reach.add(x)
                x = by[x].get("parent") if by[x].get("parent") in by else None
            ini_child = by[n].get("initial")
            if children[n] and isinstance(ini_child, str) and ini_child in children[n]:
                todo.append(ini_child)
            todo += [t["to"] for t in out[n] if isinstance(t.get("to"), str) and t["to"] in by and t["to"] not in reach]
        for n in by:
            if n not in reach:
                add(f"{where}.states.{n}", "unreachable: no transition leads to it", warning=True)


# ponytail: catches every Exception and SystemExit; a document's own BaseException subclass would
# still escape. Catch BaseException and re-raise KeyboardInterrupt if that ever matters.
_BUILD_ERRORS = (Exception, SystemExit)


def _time_value(v):
    if isinstance(v, dict) and "dist" in v:
        return getattr(dist, v["dist"])(*v["args"])
    if isinstance(v, dict):
        return dist.rate_schedule([tuple(step) for step in v["rate_schedule"]], v.get("period"))
    return v


def _code_value(text, where, ns):
    """The value of one field's Python expression; a callable made by this document keeps its text."""
    try:
        result = eval(compile(text, f"<{where}>", "eval"), ns)
    except _BUILD_ERRORS as ex:
        raise ValueError(f"{type(ex).__name__}: {ex}") from None
    # Only an object this document made (its module is the namespace's), so a shared vz or library
    # object never carries one document's text into another model's header.
    if callable(result) and getattr(result, "__module__", None) == ns["__name__"]:
        try:
            result.vz_source = text
        except (AttributeError, TypeError):
            pass  # refuses attributes; the header shows its name instead
    return result


def resolve(value, field, ns, where="code"):
    """One checked document value as the Python value the constructor takes. `ns` is the code
    namespace: the `model` being built, the entity types by name, and what the `code` block
    defined. `where` names the field in a code value's filename. Raises ValueError on a value
    that cannot be made; a dist's own refusal comes through as it is. A `{"port": ...}` value is
    not resolved here: `build` wires it once every block exists."""
    if isinstance(value, dict) and set(value) == {"code"}:
        return _code_value(value["code"], where, ns)
    if value is None:
        return None
    pools = ns["model"].pools

    def pool(id):
        if id not in pools:
            raise ValueError(f"pool {id!r} was not built")
        return pools[id]

    def quantities(v):
        return {pool(p): q for p, q in v.items()} if isinstance(v, dict) else pool(v)

    kind = field.kind
    if kind == "time":
        return _time_value(value)
    if kind == "failures":
        return tuple(_time_value(t) for t in value)
    if kind == "schedule":
        return [tuple(step) for step in value]
    if kind == "pools" or (kind == "choice" and isinstance(value, list)):
        # one id or a list; always a list, since Wait's signal_on takes only a list
        return [pool(p) for p in (value if isinstance(value, list) else [value])]
    if kind == "quantities":
        return quantities(value)
    if kind == "alternatives":
        return [quantities(a) for a in value]
    if kind == "entity":
        return ns[value]
    return value


def build(doc: dict) -> Model:
    """The Model a document describes. Raises ModelFileError with every problem from `problems`,
    or, if there are none, with every problem met while building (a constructor's refusal, a
    port that does not exist, a connection the model refuses)."""
    found = errors(problems(doc))
    if found:
        raise ModelFileError(found)
    doc = copy.deepcopy(doc)  # an entity attr default is the document's own list; a run must not change it

    def fail(where, ex):
        message = str(ex).removeprefix(f"{where}: ")
        if not isinstance(ex, (ValueError, TypeError, SimError)):  # unexpected: say what it was
            message = f"{type(ex).__name__}: {message}"
        found.append({"where": where, "message": message})

    model = Model(seed=doc.get("seed", 0))
    model.run_defaults = dict(doc.get("run", {}))
    for v in doc.get("vars", []):
        if v.get("traced", True):
            try:
                model.var(v["name"], v.get("initial", 0))
            except _BUILD_ERRORS as ex:
                fail(f"vars.{v['name']}", ex)
    if "space" in doc:
        try:
            model.space = Space.from_json(doc["space"])
        except _BUILD_ERRORS as ex:
            fail("space", ex)
    name = doc.get("name", "model")
    # fresh per build: two builds share nothing. `__name__` is the module of what the code defines;
    # the angle brackets keep it from matching a real module's (the vz_source gate keys on it).
    ns = {"__name__": f"<vz model {name}>", **_PROVIDED, "model": model}
    declared = {e["name"]: type(e["name"], (Entity,), {a: traced(d) for a, d in e.get("attrs", {}).items()})
                for e in doc.get("entities", [])}
    ns.update(declared)
    if "code" in doc:
        filename = f"<{name}.code>"
        try:
            exec(compile(code_text(doc["code"]), filename, "exec"), ns)
        except _BUILD_ERRORS as ex:
            lines = [ex.lineno] if isinstance(ex, SyntaxError) else [
                f.lineno for f in traceback.extract_tb(ex.__traceback__) if f.filename == filename]
            where = f"code: line {lines[-1]}" if lines and lines[-1] else "code"  # compile refused a NUL
            message = ex.msg if isinstance(ex, SyntaxError) else ex
            found.append({"where": where, "message": f"{type(ex).__name__}: {message}"})
        found += [{"where": f"entities.{n}", "message": f"the code block redefines entity type {n!r}"}
                  for n, cls in declared.items() if ns.get(n) is not cls]
        if found:
            raise ModelFileError(found)  # every field may depend on the code block: stop here
    _build_elements(doc, model, ns, found)
    if found:
        raise ModelFileError(found)  # blocks may call main's functions or make agents: stop here

    reroutes = []  # (block id, "block.port") for on_full ports, wired once every block exists

    def make(item, type_name, skip):
        kwargs, ok = {}, True
        for key, value in item.items():
            if key not in skip:
                if key == "on_full" and isinstance(value, dict) and set(value) == {"port"}:
                    kwargs[key] = "block"
                    reroutes.append((item["id"], value["port"]))
                    continue
                try:
                    kwargs[key] = resolve(value, CATALOG[type_name][key], ns, f"{item['id']}.{key}")
                except _BUILD_ERRORS as ex:
                    fail(f"{item['id']}.{key}", ex)
                    ok = False
        if ok:
            try:
                model.add(_CLASSES[type_name](item["id"], **kwargs))
            except _BUILD_ERRORS as ex:
                fail(item["id"], ex)

    for item in doc.get("pools", []):
        make(item, "ResourcePool", ("id", "x", "y"))
    for item in doc.get("blocks", []):
        make(item, item["type"], ("id", "type", "x", "y"))

    def named_port(where, block, ports, name):
        """The port of `block` called `name`; None, reported at `where`, if it has none."""
        # by name, as the trace graph names ports, so SelectOutput's out0, out1, ... work too
        found_port = next((p for p in getattr(block, ports) if p.name == name), None)
        if found_port is None:
            fail(where, f"{block.id} has no port {name!r}; it has {[p.name for p in getattr(block, ports)]}")
        return found_port

    for id, target in reroutes:
        if id in model.blocks:
            block_id, _, port_name = target.partition(".")
            if block_id not in model.blocks:
                fail(f"{id}.on_full", f"no block {block_id!r}")
            elif (inp := named_port(f"{id}.on_full", model.blocks[block_id], "inputs", port_name)) is not None:
                model.blocks[id].on_full = inp

    def port(i, c, end, ports):
        """The port named by connection `c` at `end` ("out" or "in"); None, reported, if it does not exist."""
        block = model.blocks.get(c["from" if end == "out" else "to"])
        if block is None:
            return None  # that block's own problem is already reported
        return named_port(f"connections[{i}].{end}", block, ports, c[end])

    used = set()  # (block, out) pairs, so an output named twice is caught even if a block failed
    for i, c in enumerate(doc.get("connections", [])):
        if (c["from"], c["out"]) in used:
            fail(f"connections[{i}]", f"{c['from']}.{c['out']} is already connected")
            continue
        used.add((c["from"], c["out"]))
        out, inp = port(i, c, "out", "outputs"), port(i, c, "in", "inputs")
        if out is not None and inp is not None:
            try:
                model.connect(out, inp)
            except _BUILD_ERRORS as ex:
                fail(f"connections[{i}]", ex)
    if found:
        raise ModelFileError(found)
    return model


def _function(body, name, args, where, ns, label=None):
    """`def name(self, args): body` made in the code namespace; its code is named `label` if given,
    so a failure names the element. Raises ValueError with the line within the body."""
    text = code_text(body)
    lines = text.split("\n") if text.strip() else ["pass"]
    head = f"def {name}(self{', ' + args if args.strip() else ''}):"
    local = {}
    try:
        exec(compile(head + "\n" + "\n".join("    " + line for line in lines), f"<{where}>", "exec"), ns, local)
    except SyntaxError as ex:
        line = f" (line {ex.lineno - 1})" if ex.lineno and ex.lineno > 1 else ""
        raise ValueError(f"SyntaxError: {ex.msg}{line}") from None
    fn = local[name]
    if label:
        fn.__code__ = fn.__code__.replace(co_name=label)
    return fn


def _number(v, where, ns):
    """An event's number: as it is, or code as a function of `self` worked out when scheduled."""
    if not _is_code(v):
        return v
    try:
        fn = eval(compile(f"lambda self: ({v['code']})", f"<{where}>", "eval"), ns)
    except SyntaxError as ex:
        raise ValueError(f"SyntaxError: {ex.msg}") from None
    fn.vz_source = v["code"]
    return fn


def _value(v, where, ns):
    return _code_value(v["code"], where, ns) if _is_code(v) else copy.deepcopy(v)


def _event(item, where, ns):
    trigger = item.get("trigger", "manual")
    action = _function(item["action"], "action", "", f"{where}.action", ns, label=f"event {item['name']}")
    times = {k: _number(item[k], f"{where}.{k}", ns) for k in ("at", "first", "every", "rate") if k in item}
    if trigger == "cyclic" and "first" not in times:
        times["first"] = 0.0
    return action, times


def _build_elements(doc, model, ns, found):
    """Agent types, then main's params, untraced vars, functions, events, and populations."""
    def attempt(where, make):
        try:
            return make()
        except _BUILD_ERRORS as ex:
            message = str(ex).removeprefix(f"{where}: ")
            found.append({"where": where, "message": message if isinstance(ex, (ValueError, TypeError, SimError))
                          else f"{type(ex).__name__}: {message}"})

    for a in doc.get("agents", []):
        name, label = a["name"], f"agents.{a['name']}"
        if name in ns:
            found.append({"where": label, "message": f"the code block defines {name!r}, which is an agent type"})
            continue
        attrs, ok = {"__module__": ns["__name__"], "__qualname__": name}, True
        for p in a.get("params", []):
            where = f"{label}.params.{p['name']}"
            got = attempt(where, lambda: Param(_value(p.get("default"), where, ns)))
            ok, attrs[p["name"]] = ok and got is not None, got
        for v in a.get("vars", []):
            where = f"{label}.vars.{v['name']}"
            got = attempt(where, lambda: AgentVar(_value(v.get("initial"), where, ns), traced=v.get("traced", True)))
            ok, attrs[v["name"]] = ok and got is not None, got
        for f in a.get("functions", []):
            where = f"{label}.functions.{f['name']}"
            got = attempt(where, lambda: _function(f.get("body", ""), f["name"], f.get("args", ""), where, ns))
            ok, attrs[f["name"]] = ok and got is not None, got
        for e in a.get("events", []):
            where = f"{label}.events.{e['name']}"
            got = attempt(where, lambda: _event(e, where, ns))
            if got is None:
                ok = False
                continue
            attrs[e["name"]] = attempt(where, lambda: Event(got[0], name=e["name"], **got[1]))
            ok = ok and attrs[e["name"]] is not None
        for key in _ACTIONS:
            if str(code_text(a.get(key, ""))).strip():
                where = f"{label}.{key}"
                got = attempt(where, lambda: _function(a[key], key, _ACTION_ARGS.get(key, ""), where, ns))
                ok, attrs[key] = ok and got is not None, got
        for c in a.get("statecharts", []):
            where = f"{label}.statecharts.{c['name']}"
            got = _chart(c, where, ns, found)
            made = got and attempt(where, lambda: Statechart(*got, name=c["name"]))
            ok, attrs[c["name"]] = ok and made is not None, made
        for d in a.get("data", []):
            where = f"{label}.data.{d['name']}"
            made = attempt(where, lambda: _data_element(d, where, ns))
            ok, attrs[d["name"]] = ok and made is not None, made
        if ok:
            cls = attempt(label, lambda: type(name, (Agent,), attrs))
            if cls is not None:
                ns[name] = cls
    if found:
        return
    for p in doc.get("params", []):
        where = f"params.{p['name']}"
        attempt(where, lambda: model.param(p["name"], _value(p.get("default"), where, ns)))
    for v in doc.get("vars", []):
        if not v.get("traced", True):
            where = f"vars.{v['name']}"
            attempt(where, lambda: model.var(v["name"], _value(v.get("initial"), where, ns), traced=False))
    for f in doc.get("functions", []):
        where = f"functions.{f['name']}"
        fn = attempt(where, lambda: _function(f.get("body", ""), f["name"], f.get("args", ""), where, ns))
        if fn is not None:
            attempt(where, lambda: model.function(fn, f["name"]))
    for e in doc.get("events", []):
        where = f"events.{e['name']}"
        got = attempt(where, lambda: _event(e, where, ns))
        if got is not None:
            attempt(where, lambda: model.event(e["name"], got[0], **got[1]))
    for c in doc.get("statecharts", []):
        where = f"statecharts.{c['name']}"
        got = _chart(c, where, ns, found)
        if got is not None:
            attempt(where, lambda: model.statechart(c["name"], *got))
    for d in doc.get("data", []):
        where = f"data.{d['name']}"
        made = attempt(where, lambda: _data_element(d, where, ns))
        if made is not None:
            attempt(where, lambda: model._data(d["name"], made))
    for p in doc.get("populations", []):
        where = f"populations.{p['name']}"
        init = {k: attempt(f"{where}.init.{k}", lambda: _value(v, f"{where}.init.{k}", ns))
                for k, v in p.get("init", {}).items()}
        attempt(where, lambda: model.population(p["name"], ns[p["agent"]], p.get("size", 0), init))


def _data_element(d, where, ns):
    """A data element's declaration from its document; a value is a number or code of `self`."""
    kind = d["kind"]
    value = d.get("value")
    if value is not None:
        value = _code_fn(value, "self", f"{where}.value", ns) if _is_code(value) else (lambda self, v=value: v)
    if kind == "dataset":
        return dt.dataset(value, d.get("every"), d.get("first", 0), d.get("keep"))
    if kind == "statistics":
        return dt.statistics(d.get("continuous", False))
    if kind == "histogram":
        return dt.histogram_data(d.get("bins", 10), d.get("low"), d.get("high"))
    return dt.output(value)


def _code_fn(v, args, where, ns):
    """`lambda args: (code)` made in the code namespace; a syntax error is a ValueError."""
    try:
        fn = eval(compile(f"lambda {args}: ({v['code']})", f"<{where}>", "eval"), ns)
    except SyntaxError as ex:
        raise ValueError(f"SyntaxError: {ex.msg}") from None
    fn.vz_source = v["code"]
    return fn


def _chart(c, where, ns, found):
    """(initial, states, transitions) of one statechart document; None, with what failed in `found`."""
    name, n0 = c["name"], len(found)

    def attempt(at, make):
        try:
            return make()
        except _BUILD_ERRORS as ex:
            found.append({"where": at, "message": str(ex) if isinstance(ex, (ValueError, TypeError, SimError))
                          else f"{type(ex).__name__}: {ex}"})

    def body(v, at, label):
        if v is None or not str(code_text(v)).strip():
            return None
        return attempt(at, lambda: _function(v, "action", "", at, ns, label=f"statechart {name}, {label}"))

    states = []
    for st in c.get("states", []):
        sw, n = f"{where}.states.{st['name']}", st["name"]
        kind = st.get("kind", "state")
        enter = body(st.get("on_enter"), f"{sw}.on_enter", f"state {n} on_enter")
        if kind == "branch":
            states.append(sc_branch(n, st.get("parent")))
        elif kind == "final":
            states.append(sc_final(n, st.get("parent"), enter, fill=st.get("fill")))
        else:
            leave = body(st.get("on_exit"), f"{sw}.on_exit", f"state {n} on_exit")
            states.append(sc_state(n, st.get("parent"), enter, leave, st.get("initial"), fill=st.get("fill")))
    transitions = []
    for i, t in enumerate(c.get("transitions", [])):
        tw = f"{where}.transitions.{t['name']}" if "name" in t else f"{where}.transitions[{i}]"
        kw = {"internal": t.get("internal", False), "default": t.get("default", False), "name": t.get("name")}
        for key in ("timeout", "rate"):
            if key in t:
                kw[key] = attempt(f"{tw}.{key}", lambda: _number(t[key], f"{tw}.{key}", ns))
        for key in ("condition", "guard"):
            if key in t:
                kw[key] = attempt(f"{tw}.{key}", lambda: _code_fn(t[key], "self", f"{tw}.{key}", ns))
        if "message" in t:
            m = t["message"]
            kw["message"] = attempt(f"{tw}.message", lambda: _code_fn(m, "self, msg", f"{tw}.message", ns)) \
                if _is_code(m) else copy.deepcopy(m)
        if t.get("trigger") == "arrival":
            kw["arrival"] = True
        kw["action"] = body(t.get("action"), f"{tw}.action", f"transition {t.get('name') or t['from'] + '->' + t['to']} action")
        transitions.append(sc_transition(t["from"], t["to"], **kw))
    if len(found) > n0:
        return None
    return c["initial"], states, transitions


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _no_constant(name):
    raise ValueError(f"{name} is not a JSON number")


def read(path) -> dict:
    """The document in a `.vz.json` file, not checked. A file that cannot be read, is not JSON, or
    is not an object is one problem whose `where` is the path."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique,
                         parse_constant=_no_constant)
    except (OSError, ValueError, RecursionError) as ex:
        raise ModelFileError([{"where": str(path), "message": f"cannot read a model: {ex}"}]) from None
    if not isinstance(doc, dict):
        raise ModelFileError([{"where": str(path), "message": "a model file must hold a JSON object"}])
    return doc


def load(path) -> Model:
    """Read a `.vz.json` file and build it."""
    return build(read(path))


_TIMEOUT_OUT = ("Queue", "Seize", "Service", "Wait")
_MAX_PORTS = 1000  # ponytail: a count past this shows no ports; nothing real has a thousand outputs


def ports(item) -> tuple:
    """A block item's (input names, output names) from its settings alone, as the built block would
    name them. Never raises: an item that is not a known block has no ports, and so does a count
    that is not a plain number (code, or a wrong type), since only a build can know it."""
    kind = item.get("type") if isinstance(item, dict) else None
    if not isinstance(kind, str) or kind not in CATALOG or kind == "ResourcePool":
        return [], []

    def count(key, default):
        n = item.get(key, default)
        return n if _int(n) and 0 <= n <= _MAX_PORTS else 0

    if kind == "Custom":
        return tuple([single] if n == 1 else [f"{prefix}{i}" for i in range(n)]
                     for single, prefix, n in (("inp", "in", count("inputs", 1)), ("out", "out", count("outputs", 1))))
    if kind == "SelectOutput":
        probs = item.get("probs")
        n = len(probs) if isinstance(probs, list) else count("n", 0)
        return ["inp"], [f"out{i}" for i in range(min(n, _MAX_PORTS))]
    outs = [] if kind == "Sink" else ["out"]
    if kind in _TIMEOUT_OUT and item.get("timeout") is not None:
        outs.append("timeout_out")  # ponytail: a timeout given as code that evaluates to None still shows the port
    if kind == "Split":
        outs.append("clones_out")
    return ([] if kind == "Source" else ["inp"]), outs


def _json_default(default):
    if default is inspect.Parameter.empty:
        return None
    if isinstance(default, float) and not math.isfinite(default):
        return "inf" if default > 0 else "-inf"
    return default.__name__ if isinstance(default, type) else default


# The palette's words: a group and one plain line per type. `describe` hands them to the editor.
ABOUT = {
    "Source": ("Flow", "Makes entities, one per interarrival time."),
    "Sink": ("Flow", "Takes entities out of the model and counts them."),
    "Delay": ("Flow", "Holds each entity for a time, many at once."),
    "Move": ("Space", "Walks each entity to a place; the walk takes distance over speed."),
    "Queue": ("Flow", "Holds entities in order until the next block takes them."),
    "SelectOutput": ("Flow", "Sends each entity out one of several ports."),
    "Seize": ("Resources", "Takes units from a resource pool, waiting while none are free."),
    "Release": ("Resources", "Gives back the units an entity seized."),
    "Service": ("Resources", "Seize, delay, and release in one block."),
    "ResourcePool": ("Resources", "A pool of units that entities seize and release."),
    "Batch": ("Batching", "Packs several entities into one."),
    "Unbatch": ("Batching", "Unpacks a batch into the entities it holds."),
    "Split": ("Batching", "Makes clones of each entity; they leave by their own port."),
    "Combine": ("Batching", "Lets an original go on once its clones have all arrived."),
    "Hold": ("Control", "A gate: entities pass while it is open and wait while closed."),
    "Wait": ("Control", "Keeps entities until they are freed or a condition holds."),
    "Custom": ("Custom", "Runs your own Python process for each entity."),
}


def describe() -> dict:
    """The catalog as JSON, for the editor: per type its fields in panel order (the type's own, then
    the ones every block shares) with kind, options, default, and whether required or shared; and
    each distribution's parameter names; and each type's palette group and one-line text."""
    return {
        "about": {name: {"group": ABOUT[name][0], "text": ABOUT[name][1]} for name in CATALOG},
        "types": {
            name: sorted(({"name": key, "kind": field.kind, "options": list(field.options),
                           "default": _json_default(_DEFAULTS[name][key]),
                           "required": _DEFAULTS[name][key] is inspect.Parameter.empty,
                           "shared": name != "ResourcePool" and key in _BLOCK}
                          for key, field in fields.items()), key=lambda f: f["shared"])
            for name, fields in CATALOG.items()},
        "dists": {name: list(inspect.signature(getattr(dist, name)).parameters) for name in DISTS},
        "elements": {kind: [{"name": key, "kind": f.kind, "options": list(f.options)} for key, f in fields.items()]
                     for kind, fields in ELEMENTS.items()},
        "triggers": {t: list(keys) for t, keys in TRIGGER_KEYS.items()},
        "statecharts": {"chart": list(_CHART), "state": list(STATE_KEYS), "transition": list(TRANSITION_KEYS),
                        "kinds": list(STATE_KINDS), "triggers": list(SC_TRIGGERS)},
        "data": {"keys": list(_DATA_COMMON), "kinds": {k: list(v) for k, v in DATA_KEYS.items()}},
        "charts": {"kinds": list(CHART_KINDS), "keys": list(CHART_KEYS), "series": list(SERIES_KEYS)},
    }
