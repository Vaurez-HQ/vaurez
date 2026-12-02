"""A model as a JSON document: the catalog of block fields and a static check against it."""
import inspect
import json
from collections import namedtuple

import vz.blocks as blocks
from vz.blocks.queue import DISCIPLINES
from vz.blocks.resource_blocks import PREEMPTED, RELEASE
from vz.blocks.routing import POLICIES
from vz.core.block import ON_FULL
from vz.core.errors import SimError
from vz.resources.pool import CLOCKS, ResourcePool

Field = namedtuple("Field", "kind options", defaults=((),))

DISTS = ("const", "expo", "uniform", "tri", "normal", "lognormal", "erlang", "gamma", "weibull", "empirical")

_CODE, _TIME, _NUMBER, _INT, _FLAG = Field("code"), Field("time"), Field("number"), Field("int"), Field("flag")
_BLOCK = {"capacity": _NUMBER, "on_full": Field("choice", ON_FULL), "accept": _CODE,
          "on_enter": _CODE, "on_exit": _CODE, "on_blocked": _CODE}
_SEIZE = {"resources": Field("quantities"), "alternatives": Field("alternatives"), "priority": _NUMBER,
          "preempt": _FLAG, "timeout": _TIME, "where": _CODE}

# Every constructor parameter (not `id`) of every block type and of pools, with its kind.
CATALOG = {
    "Source": {**_BLOCK, "interarrival": _TIME, "entity": Field("entity"), "limit": _INT},
    "Sink": {**_BLOCK, "lost": _FLAG},
    "Delay": {**_BLOCK, "delay": _TIME},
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
                     "failures": Field("failures"), "clock": Field("choice", CLOCKS), "unit_attrs": _CODE},
}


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
_TOP = ("vz_model", "name", "seed", "run", "entities", "vars", "code", "pools", "blocks", "connections")
_RUN = ("until", "warmup", "replications")
_CONNECTION = ("from", "out", "to", "in")

# What a checker knows besides the value: the parameter's name and options, and the declared names.
_Ctx = namedtuple("_Ctx", "name options pools entities")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _pairs(v, second) -> bool:
    return isinstance(v, list) and all(
        isinstance(p, list) and len(p) == 2 and _num(p[0]) and second(p[1]) for p in v)


def _first(messages):
    return next((m for m in messages if m), None)


def _time(v, ctx):
    if _num(v):
        return None if v >= 0 else "a time must be >= 0"
    if isinstance(v, dict) and "dist" in v:
        if set(v) != {"dist", "args"} or not isinstance(v["args"], list):
            return 'a distribution is {"dist": name, "args": [...]}'
        return None if v["dist"] in DISTS else f"unknown distribution {v['dist']!r}; must be one of {list(DISTS)}"
    if isinstance(v, dict) and "rate_schedule" in v:
        ok = (set(v) <= {"rate_schedule", "period"} and _pairs(v["rate_schedule"], _num)
              and (v.get("period") is None or _num(v["period"])))
        return None if ok else 'a rate schedule is {"rate_schedule": [[t, rate], ...], "period": number}'
    return 'must be a number >= 0, {"dist": name, "args": [...]}, or {"rate_schedule": [[t, rate], ...]}'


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
        ok = isinstance(port, str) and all(port.partition(".")[::2])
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
    "pool": _pool,
    "pools": _pools,
    "quantities": _quantities,
    "alternatives": _alternatives,
    "entity": lambda v, ctx: None if isinstance(v, str) and v in ctx.entities else f"no entity type {v!r}",
    "code": lambda v, ctx: 'must be {"code": "<python expression>"}',
    "schedule": lambda v, ctx: None if _pairs(v, _int) else "must be a list of [t, k] pairs, k an int",
    "failures": _failures,
}


def problems(doc) -> list:
    """Every problem in a model document, each {"where", "message"}. Checks the document against
    the catalog only: runs no code, builds nothing, never raises on a bad document."""
    out = []

    def add(where, message):
        out.append({"where": where, "message": message})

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
            if not isinstance(id, str) or not id:
                add(f"{key}[{i}].id", "id must be a non-empty string")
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
            elif value is None and defaults[key] is None:
                pass  # null says the Python default
            else:
                field = catalog[key]
                message = _CHECKS[field.kind](value, _Ctx(key, field.options, pool_ids, entity_names))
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
                          ("code", lambda v: isinstance(v, str), "a string of Python")):
        if key in doc and not ok(doc[key]):
            add(key, f"must be {want}")

    run = doc.get("run", {})
    if not isinstance(run, dict):
        add("run", "must be an object")
        run = {}
    for key, value in run.items():
        if key not in _RUN:
            add(f"run.{key}", f"unknown key; allowed: {', '.join(_RUN)}")
        elif not (_int if key == "replications" else _num)(value):
            add(f"run.{key}", "must be an int" if key == "replications" else "must be a number")

    entity_names = set()
    for where, item in named("entities", ("name", "attrs"), str.isidentifier):
        entity_names.add(item["name"])
        attrs = item.get("attrs", {})
        if not isinstance(attrs, dict) or not all(isinstance(a, str) and a.isidentifier() for a in attrs):
            add(f"{where}.attrs", "must be an object of attribute name: default")
    for where, item in named("vars", ("name", "initial"), bool):
        if "initial" in item and not _num(item["initial"]):
            add(f"{where}.initial", "must be a number")

    taken = set()
    pools = ids("pools", taken)
    pool_ids = set(taken)
    block_items = ids("blocks", taken)
    block_ids = {item["id"] for label, item in block_items if label == item.get("id")}
    for label, item in pools:
        fields(label, item, "ResourcePool", ("id",))
    for label, item in block_items:
        if not isinstance(item.get("type"), str) or item["type"] not in CATALOG or item["type"] == "ResourcePool":
            add(f"{label}.type", f"unknown block type {item.get('type')!r}")
        else:
            fields(label, item, item["type"], ("id", "type", "x", "y"))
        for key in ("x", "y"):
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
    return out
