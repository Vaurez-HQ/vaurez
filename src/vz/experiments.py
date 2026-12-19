"""Experiments: Parameter Variation, Monte Carlo, and Sensitivity Analysis.

An experiment is a list of cases. A case is a whole set of input values and a seed; it is run by
the ordinary `Model.run` on a fresh model, and its numbers come from its trace through
`stats.per_rep`. The three modes differ only in which cases they make and how they show them.
Spec: docs/superpowers/specs/2026-12-11-experiments-design.md
"""
import copy
import csv
import hashlib
import itertools
import json
import math
import os
import random
import shutil
from importlib.metadata import version
from pathlib import Path
from types import MappingProxyType

from vz import dist, modelfile, stats
from vz.core import trace
from vz.core.errors import SimError
from vz.core.model import Model

VERSION = 1
MODES = ("variation", "monte_carlo", "sensitivity")
_COMMON = ("vz_experiment", "mode", "until", "warmup", "seed", "replications", "inputs", "metrics", "baseline")
_OWN = {"variation": "grid", "monte_carlo": "sampling", "sensitivity": "axes"}  # the key only that mode takes
# The built-in numeric metrics of `stats.per_rep`, by scope. custom and grouped metrics are not in v1.
FAMILIES = {
    "system": ("created", "destroyed", "dropped", "loss_fraction", "mean_time_in_system", "throughput",
               "mean_in_system", "clones_created", "batches_created", "mean_in_batches", "mean_distance"),
    "block": ("entries", "exits", "drops", "mean_contents", "max_contents", "mean_time", "mean_blocked",
              "fraction_open", "mean_distance", "mean_speed", "mean_wait", "preemptions",
              *(f"share_{s}" for s in stats.STATES)),
    "pool": ("mean_busy", "mean_capacity", "utilization", "mean_failed", "seizes", "failures"),
    "var": ("mean", "min", "max", "final"),  # a traced var of Main
    "population": ("created", "removed", "mean_size", "max_size", "final_size", "mean_time_alive"),
    "data": tuple(dict.fromkeys(m for ms in stats.DATA_METRICS.values() for m in ms)),  # by kind: stats.DATA_METRICS
}
# Block metrics only some block types have, as `stats.per_rep` makes them; the rest every block has.
ONLY_AT = {"mean_wait": ("Service", "Seize"), "preemptions": ("Service",),
           **{f"share_{s}": ("Service",) for s in stats.STATES},
           "fraction_open": ("Hold",), "mean_distance": ("Move",), "mean_speed": ("Move",)}
_SPACE = ("speed", "width", "height")
_FILES = ("replications.csv", "summary.csv", "results.json")  # results.json last: it marks a finished experiment
BINS = 10


class ExperimentError(SimError):
    """An experiment that cannot run, or a case that failed. The message starts with where."""


def _fail(where, message):
    raise ExperimentError(f"{where}: {message}")


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and (isinstance(v, int) or math.isfinite(v))


def _scalar(v) -> bool:
    """What an input can be: a flag or a finite number."""
    return isinstance(v, bool) or _number(v)


def _fits(v, default) -> bool:
    """A flag goes where a flag was, a number where a number was. True is not 1."""
    return _scalar(v) and isinstance(v, bool) == isinstance(default, bool)


def _same(a, b) -> bool:
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def canon(value) -> str:
    """Canonical JSON: sorted keys, no spaces. 1, 1.0, and true stay apart."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


# ---------------------------------------------------------------------------------------------
# The two kinds of model: a `.vz.json` file with named settings, and a Python factory.
# Each gives (identity, defaults, ids, check, make):
#   ids      {"block": {id: type name}, "pool": ids} when they are known before a build, else None
#   check    (name, value) -> a message if that value cannot go in that input, found without running code
#   make     (inputs, seed) -> a fresh Model

def _file_model(path, declared):
    path = Path(path)
    # ponytail: the file is read twice, once for its hash and once as a document; hash the text
    # `modelfile.read` parsed if a file changing between the two reads ever matters
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as ex:
        _fail("model", f"cannot read {path}: {ex.strerror or ex}")
    try:
        doc = modelfile.read(path)
    except modelfile.ModelFileError as ex:
        _fail("model", str(ex))
    found = modelfile.errors(modelfile.problems(doc))  # first: binding below trusts the document's shape
    if found:
        _fail("model", "; ".join(f"{p['where']}: {p['message']}" for p in found))
    targets, defaults, taken = {}, {}, {}
    for name in sorted(declared):
        steps, defaults[name] = _bind(doc, name, declared[name])
        if steps in taken:
            _fail(f"inputs.{name}", f"is the same setting as input {taken[steps]!r}")
        taken[steps] = name
        targets[name] = steps

    def applied(inputs, seed=None):
        d = copy.deepcopy(doc)  # the document read from the file is never changed
        for name, value in inputs.items():
            node = d
            for step in targets[name][:-1]:
                node = node[step]
            node[targets[name][-1]] = value
        if seed is not None:
            d["seed"] = seed
        return d

    def check(name, value):
        found = modelfile.errors(modelfile.problems(applied({name: value})))
        return "; ".join(f"{p['where']}: {p['message']}" for p in found) or None

    ids = {"block": {x["id"]: x["type"] for x in doc.get("blocks", [])}, "pool": {x["id"] for x in doc.get("pools", [])},
           "var": {x["name"] for x in doc.get("vars", []) if x.get("traced", True)},
           "population": {x["name"] for x in doc.get("populations", [])}, "data": _doc_data(doc)}
    return ({"path": str(path), "sha256": digest}, defaults, ids, check,
            lambda inputs, seed: modelfile.build(applied(inputs, seed)))


def _bind(doc, name, decl):
    """The steps from the document to the one scalar setting an input names, and its value there."""
    where = f"inputs.{name}"
    if isinstance(decl, dict) and decl.get("kind") == "param":
        if set(decl) != {"kind", "id"}:
            _fail(where, 'a param input is {"kind": "param", "id": the param\'s name}')
        at = [i for i, x in enumerate(doc.get("params", [])) if x["name"] == decl["id"]]
        if not at:
            _fail(where, f"no param {decl['id']!r} in the model")
        value = doc["params"][at[0]].get("default")
        if not _scalar(value):
            _fail(where, f"binds {json.dumps(value)[:60]}: an input is one number or flag, not a name, a list, or an object")
        return ("params", at[0], "default"), value
    if not isinstance(decl, dict) or not {"kind", "path"} <= set(decl) or set(decl) - {"kind", "id", "path"}:
        _fail(where, 'a model file input is {"kind": "block", "pool", or "space", "id": ..., "path": [...]} or {"kind": "param", "id": ...}')
    kind, path = decl["kind"], decl["path"]
    if not isinstance(path, list) or not path or not all(isinstance(p, str) or _int(p) for p in path):
        _fail(where, "path must be a non-empty list of field names and array offsets")
    if kind == "space":
        if "id" in decl or len(path) != 1 or path[0] not in _SPACE:
            _fail(where, f"a space input has no id and its path is one of {', '.join(_SPACE)}")
        if not isinstance(doc.get("space"), dict):
            _fail(where, "the model has no space")
        steps = ["space", *path]
    elif kind in ("block", "pool"):
        items = doc.get(f"{kind}s", [])
        at = [i for i, x in enumerate(items) if x["id"] == decl.get("id")]
        if len(at) != 1:
            _fail(where, f"no {kind} {decl.get('id')!r} in the model")
        fields = modelfile.CATALOG["ResourcePool" if kind == "pool" else items[at[0]]["type"]]
        if path[0] not in fields:  # not `id` or `type`: only the catalog's settings
            _fail(where, f"{path[0]!r} is not a setting of {kind} {decl['id']!r}")
        steps = [f"{kind}s", at[0], *path]
    else:
        _fail(where, f"kind must be block, pool, space, or param; got {kind!r}")
    node = doc
    for step in steps[:-len(path)]:
        node = node[step]  # the block, the pool, or the space itself
    for n, step in enumerate(path):
        if isinstance(node, dict) and len(node) == 1 and isinstance(node.get(step), str) and step in ("code", "js", "port"):
            _fail(where, "code is not an input: bind a number or a flag")
        if isinstance(step, str) and isinstance(node, dict) and step in node:
            node = node[step]
        elif _int(step) and isinstance(node, list) and 0 <= step < len(node):
            node = node[step]
        else:
            shown = "".join(f"[{s}]" if _int(s) else f".{s}" for s in path[:n + 1]).lstrip(".")
            _fail(where, f"nothing at {shown}: an input binds a setting the model file already has")
    if not _scalar(node):
        _fail(where, f"binds {json.dumps(node)[:60]}: an input is one number or flag, not a name, a list, or an object")
    return tuple(steps), node


def _factory_model(factory, declared):
    defaults = {}
    for name in sorted(declared):
        decl = declared[name]
        if not isinstance(decl, dict) or set(decl) != {"default"} or not _scalar(decl["default"]):
            _fail(f"inputs.{name}", 'an input of a Python factory is {"default": a number or a flag}')
        defaults[name] = decl["default"]

    def make(inputs, seed):
        model = factory(MappingProxyType(dict(inputs)), seed)
        if not isinstance(model, Model):
            raise TypeError(f"the factory must return a Model, got {type(model).__name__}")
        if not _int(model.seed) or model.seed != seed:
            raise ValueError(f"the factory must return a model with the case seed {seed}, got seed {model.seed!r}")
        return model

    identity = {"factory": f"{getattr(factory, '__module__', '?')}.{getattr(factory, '__qualname__', repr(factory))}"}
    return identity, defaults, None, lambda name, value: None, make


# ---------------------------------------------------------------------------------------------
# The recipe: one check for every way in, then the cases of each mode.

def _settings(spec):
    if not isinstance(spec, dict):
        raise ExperimentError("spec: an experiment is an object")
    if spec.get("vz_experiment") != VERSION or isinstance(spec.get("vz_experiment"), bool):
        _fail("vz_experiment", f"must be {VERSION}")
    mode = spec.get("mode")
    if mode not in MODES:
        _fail("mode", f"must be one of {', '.join(MODES)}")
    for key in spec:
        if key in _OWN.values() and key != _OWN[mode]:
            _fail(key, f"only {next(m for m, k in _OWN.items() if k == key)} takes {key}")
        if key not in _COMMON and key != _OWN[mode]:
            _fail(key, "is not an experiment setting")
    if not _int(spec.get("seed")):
        _fail("seed", "an experiment needs a seed, an int")
    until, warmup = spec.get("until"), spec.get("warmup", 0)
    if not _number(until) or until <= 0:
        _fail("until", "must be a finite number > 0")
    if not _number(warmup) or not 0 <= warmup < until:
        _fail("warmup", "must be a number with 0 <= warmup < until")
    if not _int(spec.get("replications")) or spec["replications"] < 1:
        _fail("replications", "must be an int >= 1")
    for key in ("inputs", "metrics", "baseline"):
        if not isinstance(spec.get(key, {}), dict):
            _fail(key, "must be an object")
    metrics = spec.get("metrics")
    if not metrics:
        _fail("metrics", "name at least one metric")
    for name, key in metrics.items():
        where = f"metrics.{name}"
        if not isinstance(key, list) or len(key) != 3 or not all(isinstance(k, str) for k in key):
            _fail(where, 'a metric is ["system", "", name], ["block", id, name], or ["pool", id, name]')
        scope, id, metric = key
        if scope not in FAMILIES:
            _fail(where, f"scope must be one of {', '.join(FAMILIES)}; got {scope!r}")
        if scope == "system" and id:
            _fail(where, 'a system metric has the id ""')
        if metric not in FAMILIES[scope] and not (scope == "population" and _chart_metric(metric)):
            more = ", and <statechart>.<state>.mean or .final" if scope == "population" else ""
            _fail(where, f"no {scope} metric {metric!r}; there are {', '.join(FAMILIES[scope])}{more}")
    return mode, float(until), float(warmup)


def _chart_metric(metric):
    """(chart, state) of a population metric `<chart>.<state>.mean` or `.final`; None otherwise."""
    chart, _, rest = metric.partition(".")
    state, _, stat = rest.rpartition(".")
    return (chart, state) if chart and state and stat in ("mean", "final") else None


def _known(metrics, ids):
    """Every block and pool a metric names is in the model, and a block's type measures what is
    asked of it: a metric its type never has would run every case and come back empty."""
    for name, (scope, id, metric) in metrics.items():
        if scope != "system" and id not in ids[scope]:
            raise ExperimentError(f"metrics.{name}: no {scope} {id!r} in the model")
        chart = scope == "population" and metric not in FAMILIES["population"] and _chart_metric(metric)
        if chart and hasattr(ids["population"], "get") and hasattr(ids["population"].get(id), "agent"):
            agent = ids["population"][id].agent  # a model the factory made: its statecharts are known
            leaves = getattr(agent._vz.charts.get(chart[0]), "leaves", None)
            if leaves is None:
                raise ExperimentError(f"metrics.{name}: {agent.__name__} has no statechart {chart[0]!r}")
            if chart[1] not in leaves:
                raise ExperimentError(f"metrics.{name}: {agent.__name__} has no leaf state {chart[1]!r} in "
                                      f"statechart {chart[0]}; its leaf states are {', '.join(leaves)}")
        if scope == "data" and metric not in stats.DATA_METRICS[ids["data"][id]]:
            raise ExperimentError(f"metrics.{name}: data element {id!r} is {'an' if ids['data'][id] == 'output' else 'a'} "
                                  f"{ids['data'][id]}; it has {', '.join(stats.DATA_METRICS[ids['data'][id]])}")
        if scope == "block" and ids["block"][id] not in ONLY_AT.get(metric, (ids["block"][id],)):
            raise ExperimentError(f"metrics.{name}: block {id!r} is a {ids['block'][id]}; {metric} is only "
                                  f"measured at {' and '.join(ONLY_AT[metric])}")


def _values(spec, key, defaults, check):
    """The value lists of `grid` or `axes`, checked: declared names, no empty or repeated list."""
    lists = spec.get(key)
    if not isinstance(lists, dict) or not lists:
        _fail(key, f"{spec['mode']} needs {key}: an object of input name to a list of values")
    for name, values in lists.items():
        where = f"{key}.{name}"
        if name not in defaults:
            _fail(where, "is not a declared input")
        if not isinstance(values, list) or not values:
            _fail(where, "must be a non-empty list of values")
        for i, v in enumerate(values):
            _value(where, name, v, defaults, check)
            if any(_same(v, w) for w in values[:i]):
                _fail(where, f"has {json.dumps(v)} twice")
    return lists


def _value(where, name, v, defaults, check):
    if not _fits(v, defaults[name]):
        kind = "a flag (true or false)" if isinstance(defaults[name], bool) else "a finite number"
        _fail(where, f"{json.dumps(v) if _scalar(v) or isinstance(v, (str, type(None))) else type(v).__name__} "
              f"is not {kind}, which input {name!r} takes")
    if message := check(name, v):
        _fail(where, f"the model refuses {json.dumps(v)}: {message}")


def _sampled(spec, defaults, check):
    """The realized input values of each draw: one stream for all inputs, apart from every model's own."""
    sampling, where = spec["sampling"], "sampling"
    if not isinstance(sampling, dict) or set(sampling) != {"draws", "inputs"}:
        _fail(where, 'sampling is {"draws": count, "inputs": {name: sampler}}')
    if not _int(sampling["draws"]) or sampling["draws"] < 1:
        _fail("sampling.draws", "must be an int >= 1")
    if not isinstance(sampling["inputs"], dict) or not sampling["inputs"]:
        _fail("sampling.inputs", "name at least one input to sample")
    samplers = {}
    for name in sorted(sampling["inputs"]):
        s, where = sampling["inputs"][name], f"sampling.inputs.{name}"
        if name not in defaults:
            _fail(where, "is not a declared input")
        if isinstance(s, dict) and set(s) == {"choices"}:
            if not isinstance(s["choices"], list) or not s["choices"]:
                _fail(where, "choices must be a non-empty list")
            for v in s["choices"]:
                _value(where, name, v, defaults, check)
            samplers[name] = lambda rng, choices=s["choices"]: rng.choice(choices)
        elif isinstance(s, dict) and set(s) == {"dist", "args"} and s["dist"] in ("uniform", "tri"):
            args, n = s["args"], {"uniform": 2, "tri": 3}[s["dist"]]
            if not isinstance(args, list) or len(args) != n or not all(map(_number, args)) or sorted(args) != args:
                _fail(where, "uniform takes [low, high] and tri takes [low, mode, high]: finite numbers in rising order")
            if isinstance(defaults[name], bool):
                _fail(where, "a flag is sampled with choices, not a distribution")
            samplers[name] = getattr(dist, s["dist"])(*args).sample
        else:
            _fail(where, 'a sampler is {"dist": "uniform" or "tri", "args": [...]} or {"choices": [...]}')
    rng = random.Random(f"vz-experiment-v{VERSION}:inputs:{spec['seed']}")
    draws = []
    for i in range(sampling["draws"]):
        draws.append({name: sample(rng) for name, sample in samplers.items()})  # sorted name order
        for name, v in draws[-1].items():
            _value(f"sampling.inputs.{name}: draw {i}", name, v, defaults, check)
    return draws


def case_seed(seed, draw) -> int:
    """The model seed of one sampled draw: its own namespace, so no draw shares a stream with the
    input sampler or with another draw."""
    text = f"vz-experiment-v{VERSION}:case:{seed}:{draw}"
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:16], "big")


def _cases(spec, mode, baseline, defaults, check):
    """(cases, points). A case is {"case", "seed", "inputs"}, plus "draw" when sampled. `points`
    is, for sensitivity, every (axis, value, case id) shown; None otherwise."""
    seed = spec["seed"]

    def case(inputs, seed=seed, **more):
        return {"seed": seed, **more, "inputs": dict(sorted({**baseline, **inputs}.items()))}

    points = None
    if mode == "variation":
        grid = _values(spec, "grid", defaults, check)
        names = sorted(grid)
        cases = [case(dict(zip(names, combo))) for combo in itertools.product(*(grid[n] for n in names))]
    elif mode == "monte_carlo" and "sampling" in spec:
        cases = [case(draw, case_seed(seed, i), draw=i) for i, draw in enumerate(_sampled(spec, defaults, check))]
    elif mode == "monte_carlo":
        if spec["replications"] < 2:
            _fail("replications", "Monte Carlo with fixed inputs needs at least 2 replications")
        cases = [case({})]
    else:
        axes = _values(spec, "axes", defaults, check)
        cases, points = [case({})], []  # the baseline first; an axis that holds its value shows this case again
        for name in sorted(axes):
            for v in axes[name]:
                if _same(v, baseline[name]):
                    points.append((name, v, 0))
                else:
                    points.append((name, v, len(cases)))
                    cases.append(case({name: v}))
    return [{"case": i, **c} for i, c in enumerate(cases)], points


# ---------------------------------------------------------------------------------------------
# Numbers

def _summary(values) -> dict:
    """Over the replications (or cases) that have a value: how many, their mean, and its 95% interval."""
    vals = [v for v in values if v is not None]
    if not vals:
        return {"n": 0, "mean": None, "half": None, "lo": None, "hi": None}
    e = stats.estimate(vals)
    if math.isnan(e.half):
        return {"n": e.n, "mean": e.mean, "half": None, "lo": None, "hi": None}
    return {"n": e.n, "mean": e.mean, "half": e.half, "lo": e.lo, "hi": e.hi}


def quantile(values, p):
    """Linear interpolation at the zero-based rank p * (n - 1). None of nothing."""
    v = sorted(values)
    if not v:
        return None
    k = p * (len(v) - 1)
    f = math.floor(k)
    return v[f] + (k - f) * (v[min(f + 1, len(v) - 1)] - v[f])


def histogram(values, bins=BINS):
    """Counts in `bins` equal bins from the least value to the greatest; one bin when all are equal."""
    if not values:
        return None
    lo, hi = min(values), max(values)
    if lo == hi:
        return {"lo": lo, "hi": hi, "counts": [len(values)]}
    counts = [0] * bins
    for v in values:
        counts[min(int((v - lo) / (hi - lo) * bins), bins - 1)] += 1
    return {"lo": lo, "hi": hi, "counts": counts}


def _distribution(values, of) -> dict:
    vals = [v for v in values if v is not None]
    return {"of": of, "n": len(vals), "p05": quantile(vals, 0.05), "median": quantile(vals, 0.5),
            "p95": quantile(vals, 0.95), "histogram": histogram(vals)}


# ---------------------------------------------------------------------------------------------

class ExperimentResult:
    """What an experiment found, as plain data in a stable order. `data` is exactly what
    `results.json` holds; seeds are decimal strings there, since a sampled case's is 128 bits."""

    def __init__(self, data):
        self.data = data

    @property
    def settings(self) -> dict:
        """The resolved run settings, the metrics, and the baseline value of every input."""
        return {k: self.data[k] for k in ("mode", "model", "until", "warmup", "seed", "replications",
                                          "metrics", "baseline")}

    @property
    def cases(self) -> list:
        """Every case run, in order: its inputs, seed, replications, and summary per metric."""
        return self.data["cases"]

    @property
    def replications(self) -> list:
        """One row per case and replication: the rows of `replications.csv`."""
        return [{"case": c["case"], "rep": r["rep"], "seed": c["seed"], "inputs": c["inputs"], "metrics": r["metrics"]}
                for c in self.cases for r in c["replications"]]

    @property
    def summary(self) -> list:
        """One row per case shown and metric: the rows of `summary.csv`."""
        return self.data["summary"]

    @property
    def distributions(self) -> dict | None:
        """Monte Carlo: per metric, the quantiles and histogram of its observations."""
        return self.data.get("distributions")


def _prepare(model, spec, keep_traces=False, out=None):
    """Every check a recipe gets before its first run, in order, and the cases it makes."""
    try:
        spec = json.loads(json.dumps(spec))  # the caller's is not changed, and the result is JSON all through
    except (TypeError, ValueError) as ex:
        raise ExperimentError(f"spec: an experiment is JSON data: {ex}") from None
    mode, until, warmup = _settings(spec)
    if keep_traces and out is None:
        raise ExperimentError("keep_traces: needs out, the directory to keep them in")
    identity, defaults, ids, check, make = (_factory_model if callable(model) else _file_model)(model, spec.get("inputs", {}))
    metrics = spec["metrics"]
    if ids is not None:
        _known(metrics, ids)
    baseline = dict(defaults)
    for name, v in spec.get("baseline", {}).items():
        if name not in defaults:
            _fail(f"baseline.{name}", "is not a declared input")
        _value(f"baseline.{name}", name, v, defaults, check)
        baseline[name] = v
    cases, points = _cases(spec, mode, baseline, defaults, check)
    return spec, mode, until, warmup, identity, make, metrics, baseline, cases, points


def check_recipe(model, spec) -> dict:
    """{"problems": [{"where", "message"}], "cases": how many cases it makes, or None}: what a run
    of `spec` on the model file `model` would stop at before its first case. Runs no model code
    and never raises; a value only a constructor refuses is still found at its case."""
    try:
        cases = _prepare(Path(model), spec)[8]
    except ExperimentError as ex:
        where, _, message = str(ex).partition(": ")
        return {"problems": [{"where": where, "message": message or where}], "cases": None}
    except Exception as ex:  # a recipe shaped in a way no check foresaw: still an answer, not a crash
        return {"problems": [{"where": "recipe", "message": f"{type(ex).__name__}: {ex}"}], "cases": None}
    return {"problems": [], "cases": len(cases)}


def run_experiment(model, spec, out=None, keep_traces=False, progress=None, start=None, on_rep=None) -> ExperimentResult:
    """Run the experiment `spec` describes on `model`: the path of a `.vz.json` file, or a factory
    `make_model(inputs, seed) -> Model`. `out`: a fresh directory for `results.json`,
    `replications.csv`, and `summary.csv`; with `keep_traces`, each case's trace too.
    `start(cases, replications)` is called once the recipe is checked and before the first run;
    `on_rep(case, rep)` as each replication starts; `progress(case)` after each case that
    finished. Raises ExperimentError."""
    spec, mode, until, warmup, identity, make, metrics, baseline, cases, points = _prepare(model, spec, keep_traces, out)
    reps = spec["replications"]
    if out is not None:
        out = Path(out)
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise ExperimentError(f"out: {out} is in use: give a directory that is empty or not there yet")
        made = not out.exists()
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as ex:
            raise ExperimentError(f"out: cannot write to {out}: {ex}") from None
    try:
        if start is not None:
            start(len(cases), reps)
        for case in cases:
            try:
                m = make(case["inputs"], case["seed"])
                # the type name the trace header carries, which is what `stats` goes by
                _known(metrics, {"block": {id: type(b).__name__ for id, b in m.blocks.items()}, "pool": m.pools,
                                 "var": m.vars, "population": m.populations,
                                 "data": {d.name: d.kind for d, _ in m.data_elements()}})
                result = m.run(until=until, replications=reps, warmup=warmup, on_rep=None if on_rep is None else
                               lambda rep, at=case["case"]: on_rep(at, rep))
            except ExperimentError:
                raise
            except Exception as ex:  # whatever the model's code or the engine raised is on __cause__, notes and all
                raise ExperimentError(f"case {case['case']} (inputs {canon(case['inputs'])}): "
                                      f"{type(ex).__name__}: {ex}") from ex
            if keep_traces:
                try:
                    (out / "traces").mkdir(exist_ok=True)
                    trace.write(result.trace, out / "traces" / f"case-{case['case']:04d}.parquet")
                except OSError as ex:
                    raise ExperimentError(f"out: cannot write to {out}: {ex}") from None
            per = stats.per_rep(result.trace)
            del result, m  # one trace in memory at a time
            # as `stats.summarize`: a count that is not there is 0, an average of nothing is missing
            picked = [{name: _finite(rep.get(tuple(key), 0 if key[2] in stats.COUNTS else None))
                       for name, key in metrics.items()} for rep in per]
            case["seed"] = str(case["seed"])
            case["replications"] = [{"rep": i, "metrics": values} for i, values in enumerate(picked)]
            case["summary"] = {name: _summary([values[name] for values in picked]) for name in metrics}
            if progress is not None:
                progress(case)
        data = {"vz_experiment_result": VERSION, "version": version("vz"), "mode": mode, "model": identity,
                "recipe": spec, "until": until, "warmup": warmup, "seed": str(spec["seed"]), "replications": reps,
                "metrics": metrics, "baseline": dict(sorted(baseline.items())), "cases": cases,
                "summary": _rows(cases, points, metrics)}
        if mode == "monte_carlo":
            sampled = "sampling" in spec
            data["distributions"] = {
                name: _distribution([c["summary"][name]["mean"] for c in cases] if sampled else
                                    [r["metrics"][name] for r in cases[0]["replications"]],
                                    "case_means" if sampled else "replications") for name in metrics}
        result = ExperimentResult(data)
        if out is not None:
            try:
                _write(out, result)
            except OSError as ex:  # a full disk, a folder that went read-only: one line, like any other refusal
                raise ExperimentError(f"out: cannot write to {out}: {ex}") from None
        return result
    except BaseException:  # a failure or an interrupt leaves nothing behind that looks like a result
        if out is not None:
            if made:
                shutil.rmtree(out, ignore_errors=True)
            else:
                for p in out.iterdir():
                    shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
        raise


def _finite(v):
    return v if v is not None and math.isfinite(v) else None


def _rows(cases, points, metrics) -> list:
    """The summary rows. Variation and Monte Carlo: every case. Sensitivity: every point of every
    axis, with its mean less the baseline's; the baseline shows once per axis that holds it."""
    def row(case, name, **more):
        return {"case": case["case"], "seed": case["seed"], "inputs": case["inputs"], **more,
                "metric": name, **case["summary"][name]}

    if points is None:
        return [row(c, name) for c in cases for name in metrics]
    out = []
    for axis, value, i in points:
        for name in metrics:
            mean, base = cases[i]["summary"][name]["mean"], cases[0]["summary"][name]["mean"]
            out.append(row(cases[i], name, axis=axis, value=value,
                           delta=None if mean is None or base is None else mean - base))
    return out


def _cell(v) -> str:
    return "" if v is None else v if isinstance(v, str) else canon(v)


def _write(out, result):
    """The three files, each whole before it has its name; `results.json` gets its name last."""
    names = list(result.data["metrics"])
    tables = {
        "replications.csv": [["case", "rep", "seed", "inputs", *(f"metric.{n}" for n in names)]] + [
            [r["case"], r["rep"], r["seed"], canon(r["inputs"]), *(_cell(r["metrics"][n]) for n in names)]
            for r in result.replications],
        "summary.csv": [["case", "seed", "inputs", "axis", "value", "metric", "n", "mean", "half", "lo", "hi", "delta"]] + [
            [r["case"], r["seed"], canon(r["inputs"]), r.get("axis", ""), _cell(r.get("value")), r["metric"], r["n"],
             *(_cell(r.get(k)) for k in ("mean", "half", "lo", "hi", "delta"))] for r in result.summary],
    }
    for name, rows in tables.items():
        with open(out / f"{name}.tmp", "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
    (out / "results.json.tmp").write_text(json.dumps(result.data, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    for name in _FILES:
        os.replace(out / f"{name}.tmp", out / name)


def load_recipe(path):
    """(model path, spec) from a `.vzexp.json` recipe file. Its `model` is a `.vz.json` path
    relative to the recipe; the rest is the spec `run_experiment` takes."""
    path = Path(path)
    try:
        spec = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=modelfile._unique,
                          parse_constant=modelfile._no_constant)
    except (OSError, ValueError, RecursionError) as ex:
        raise ExperimentError(f"{path}: cannot read a recipe: {ex}") from None
    if not isinstance(spec, dict):
        raise ExperimentError(f"{path}: a recipe file must hold a JSON object")
    model = spec.pop("model", None)
    if not isinstance(model, str) or not model.endswith(".vz.json"):
        _fail("model", "a recipe names its model file, a path ending in .vz.json, relative to the recipe")
    return path.parent / model, spec


# ---------------------------------------------------------------------------------------------
# For the editor: what a model file offers, a sensitivity result's swings, and the recipe's text.

def _leaves(value, path):
    """The path of every number or flag under a field's value; code, js, and port values are skipped."""
    if _scalar(value):
        yield path
    elif isinstance(value, dict):
        if not (len(value) == 1 and next(iter(value)) in ("code", "js", "port")):
            for k, v in value.items():
                yield from _leaves(v, [*path, k])
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _leaves(v, [*path, i])


def _doc_data(doc) -> dict:
    """{name: kind} of a model document's data elements: Main's, then those of each agent type a
    population holds (the ones a run has). Never raises."""
    def items(x, key):
        v = x.get(key) if isinstance(x, dict) else None
        return [y for y in v if isinstance(y, dict)] if isinstance(v, list) else []

    used = {p.get("agent") for p in items(doc, "populations")}
    owners = [doc, *(a for a in items(doc, "agents") if a.get("name") in used)]
    return {d["name"]: d["kind"] for o in owners for d in items(o, "data")
            if isinstance(d.get("name"), str) and d["name"] and d.get("kind") in stats.DATA_METRICS}


def choices(doc) -> dict:
    """What a model document offers an experiment, read without running it. `inputs`: one
    {"name", "binding", "value", "field"} per setting `_bind` accepts (Main params; each number or
    flag under a pool's, a block's, or the space's catalog fields), with its value in the document.
    `metrics`: the `per_rep` names by scope: {"system": [...], "block": {id: [...]}, "pool": ...,
    "var": ..., "population": ..., "data": ...}, a block's only those its type measures, a data
    element's those of its kind. Never raises."""
    inputs, used = [], set()
    metrics = {"system": list(FAMILIES["system"]), "block": {}, "pool": {}, "var": {}, "population": {}, "data": {}}
    if not isinstance(doc, dict):
        return {"inputs": inputs, "metrics": metrics}

    def items(key):
        value = doc.get(key)
        return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []

    def named(x, key="name"):
        return x.get(key) if isinstance(x.get(key), str) and x.get(key) else None

    def offer(name, binding, field):
        try:
            _, value = _bind(doc, name, binding)
        except Exception:  # refused (or a document too broken to bind): not offered
            return
        n, i = name, 1
        while n in used:
            i += 1
            n = f"{name}_{i}"
        used.add(n)
        inputs.append({"name": n, "binding": binding, "value": value, "field": field})

    for p in items("params"):
        if name := named(p):
            offer(name, {"kind": "param", "id": name}, "param")
    for kind in ("pool", "block"):
        for item in items(f"{kind}s"):
            type_ = "ResourcePool" if kind == "pool" else item.get("type")
            fields = modelfile.CATALOG.get(type_) if isinstance(type_, str) else None
            if not (id := named(item, "id")) or fields is None:
                continue
            for key in fields:
                for path in _leaves(item.get(key), [key]) if key in item else ():
                    offer("_".join(map(str, [id, *path])), {"kind": kind, "id": id, "path": path}, fields[key].kind)
            if kind == "pool":
                metrics["pool"][id] = list(FAMILIES["pool"])
            else:
                metrics["block"][id] = [m for m in FAMILIES["block"] if type_ in ONLY_AT.get(m, (type_,))]
    if isinstance(doc.get("space"), dict):
        for key in _SPACE:
            offer(f"space_{key}", {"kind": "space", "path": [key]}, "space")
    for v in items("vars"):
        if (name := named(v)) and v.get("traced", True):
            metrics["var"][name] = list(FAMILIES["var"])
    agents = {named(a): a for a in items("agents") if named(a)}
    for p in items("populations"):
        if not (name := named(p)):
            continue
        charts = agents.get(p.get("agent"), {}) if isinstance(p.get("agent"), str) else {}
        charts = charts.get("statecharts") if isinstance(charts.get("statecharts"), list) else []
        more = []
        for chart in (c for c in charts if isinstance(c, dict) and named(c)):
            states = [s for s in chart.get("states", []) if isinstance(s, dict)] if isinstance(chart.get("states"), list) else []
            parents = {s.get("parent") for s in states if isinstance(s.get("parent"), str)}
            for s in states:
                if (state := named(s)) and state not in parents and s.get("kind", "state") != "branch":
                    more += [f"{chart['name']}.{state}.mean", f"{chart['name']}.{state}.final"]
        metrics["population"][name] = [*FAMILIES["population"], *more]
    metrics["data"] = {name: list(stats.DATA_METRICS[kind]) for name, kind in _doc_data(doc).items()}
    return {"inputs": inputs, "metrics": metrics}


def swings(data) -> dict | None:
    """For a sensitivity result (`results.json`'s data): per metric, the baseline mean and per axis
    the lowest and highest mean over its points and the baseline, widest swing first. None for
    another mode."""
    if data.get("mode") != "sensitivity":
        return None
    out = {}
    for name in data["metrics"]:
        base = data["cases"][0]["summary"][name]["mean"]
        axes = {}
        for r in data["summary"]:
            if r["metric"] == name:
                axes.setdefault(r["axis"], []).append({"value": r["value"], "mean": r["mean"]})
        rows = []
        for axis, points in axes.items():
            means = [p["mean"] for p in points if p["mean"] is not None] + ([base] if base is not None else [])
            low, high = (min(means), max(means)) if means else (None, None)
            rows.append({"axis": axis, "low": low, "high": high, "swing": None if low is None else high - low,
                         "points": points})
        rows.sort(key=lambda r: (r["swing"] is None, -(r["swing"] or 0), r["axis"]))
        out[name] = {"base": base, "axes": rows}
    return out


_RECIPE_ROWS = ("inputs", "metrics", "baseline")


def dumps_recipe(spec: dict) -> str:
    """A recipe file's text, laid out as the shipped ones: a key per line, and an input, a metric,
    or a baseline value per line."""
    def one(v):
        return json.dumps(v, ensure_ascii=False, allow_nan=False)

    parts = []
    for key, value in spec.items():
        if key in _RECIPE_ROWS and isinstance(value, dict) and value:
            text = "{\n" + ",\n".join(f"    {one(k)}: {one(v)}" for k, v in value.items()) + "\n  }"
        else:
            text = one(value)
        parts.append(f"  {one(key)}: {text}")
    return "{\n" + ",\n".join(parts) + "\n}\n" if parts else "{}\n"


def same_json(a, b) -> bool:
    """Equal as JSON a page sends it back: 1 and 1.0 are one number, but true is not 1, and an
    object's keys must come in the same order (a metric's order is its column's)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return list(a) == list(b) and all(same_json(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same_json, a, b))
    if _scalar(a) or _scalar(b):
        return _scalar(a) and _scalar(b) and _same(a, b)
    return type(a) is type(b) and a == b
