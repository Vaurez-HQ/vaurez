"""Data elements: Data Set, Statistics, Histogram Data, and Output. Declared as class attributes of
an agent type, or on Main with `model.dataset(name, ...)` and so on; read during a run as
`self.<name>` (or `main.<name>`). Each `add` records a `custom` row with block null:
{"data": name, "v": v}, with "x" for a Data Set and "owner" (the agent's id) on an agent. An Output
records one such row when the run ends. Everything resets every replication.
Spec: docs/superpowers/specs/2026-12-19-charts-data-design.md
"""
import math
import numbers
from collections import deque

from vz.core.callables import call
from vz.core.errors import SimError


def _finite(v) -> bool:
    return isinstance(v, numbers.Real) and not isinstance(v, bool) and math.isfinite(v)


def _check(where, key, v, above0=False):
    if not _finite(v) or not (v > 0 if above0 else v >= 0):
        raise ValueError(f"{where}: {key} must be a number {'above 0' if above0 else '>= 0'}, got {v!r}")
    return v


class _Decl:
    """A data element's declaration. Its runtime object per owner is in the owner's `_data`."""
    kind = ""

    def __init__(self, name=None):
        self.name = name

    def __set_name__(self, owner, name):
        if self.name is not None and self.name != name:
            raise TypeError(f"{owner.__name__}: {self.kind} {self.name!r} is assigned to {name!r}; "
                            f"a data element's name is its attribute's")
        self.name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        d = obj.__dict__.get("_data")
        if d is None:
            raise SimError(f"{obj!r}: {self.kind} {self.name} needs an agent in a population")
        return d[self.name]

    def numbers(self) -> dict:
        """The declared numbers, for the trace header."""
        return {}

    def header(self, agent=None) -> dict:
        return {"name": self.name, "kind": self.kind, **self.numbers(), **({} if agent is None else {"agent": agent})}


class _Element:
    def __init__(self, decl, owner, model):
        self.decl, self.owner, self.model = decl, owner, model
        self.where = f"{owner!r}, {'histogram data' if decl.kind == 'histogram' else decl.kind} {decl.name}"

    @property
    def name(self):
        return self.decl.name

    def _number(self, v, what="add"):
        if not _finite(v):
            raise SimError(f"{self.where}: {what} takes a finite number, got {v!r}")
        return v

    def _record(self, **data):
        if self.owner.__dict__.get("_gone"):
            raise SimError(f"{self.where}: its agent was removed")
        row = {"data": self.name, **data}
        if self.owner.__dict__.get("_pop") is not None:
            row["owner"] = self.owner.id
        self.model.record("custom", data=row)

    def _start(self):
        pass

    def _stop(self):
        pass


class statistics(_Decl):
    """`add(v)`; then `count`, `mean`, `min`, `max`, `std` (sample), `sum`, and `ci(0.95)`.
    `continuous=True`: `add(v)` sets a level, and `mean` and `std` are weighted by the time each
    level was held, from the first add up to now."""
    kind = "statistics"

    def __init__(self, continuous=False, name=None):
        super().__init__(name)
        if not isinstance(continuous, bool):
            raise ValueError(f"statistics: continuous must be true or false, got {continuous!r}")
        self.continuous = continuous

    def numbers(self):
        return {"continuous": self.continuous}

    def _new(self, owner, model):
        return Statistics(self, owner, model)


class Statistics(_Element):
    def __init__(self, decl, owner, model):
        super().__init__(decl, owner, model)
        self.count, self.sum, self.min, self.max = 0, 0.0, math.nan, math.nan
        self._mean = self._m2 = 0.0  # Welford, for the discrete mean and std
        self._t0 = self._t = self._level = None  # continuous: first add, last change, level held
        self._area = self._area2 = 0.0

    def add(self, v):
        self._number(v)
        self._record(v=v)
        self.count += 1
        self.sum += v
        self.min = v if self.count == 1 else min(self.min, v)
        self.max = v if self.count == 1 else max(self.max, v)
        d = v - self._mean
        self._mean += d / self.count
        self._m2 += d * (v - self._mean)
        if self.decl.continuous:
            now = self.model.env.now
            if self._t0 is None:
                self._t0 = now
            else:
                self._area += self._level * (now - self._t)
                self._area2 += self._level ** 2 * (now - self._t)
            self._level, self._t = v, now

    def _weighted(self):
        """(time, area, area of squares) from the first add up to now."""
        dt = self.model.env.now - self._t
        return self.model.env.now - self._t0, self._area + self._level * dt, self._area2 + self._level ** 2 * dt

    @property
    def mean(self):
        if not self.count:
            return math.nan
        if not self.decl.continuous:
            return self._mean
        span, area, _ = self._weighted()
        return area / span if span else self._level

    @property
    def std(self):
        if not self.decl.continuous:
            return math.sqrt(self._m2 / (self.count - 1)) if self.count > 1 else math.nan
        if not self.count:
            return math.nan
        span, area, area2 = self._weighted()
        return math.sqrt(max(0.0, area2 / span - (area / span) ** 2)) if span else 0.0

    def ci(self, level=0.95):
        """(low, high): the t interval of the mean at `level`; NaNs with fewer than 2 values or
        for a continuous statistic (its values are not a sample)."""
        from vz.stats import t_quantile
        if self.decl.continuous or self.count < 2:
            return math.nan, math.nan
        half = t_quantile((1 + level) / 2, self.count - 1) * self.std / math.sqrt(self.count)
        return self.mean - half, self.mean + half


class histogram_data(_Decl):
    """`add(v)`; `count`, `mean`, and `bins()` as (low, high, count). With no range the bins are
    fixed from the values so far (the trace holds them all, so nothing is lost). A value outside a
    given range is counted and in the mean, but in no bin."""
    kind = "histogram"

    def __init__(self, bins=10, low=None, high=None, name=None):
        super().__init__(name)
        if isinstance(bins, bool) or not isinstance(bins, int) or bins < 1:
            raise ValueError(f"histogram_data: bins must be an int >= 1, got {bins!r}")
        for k, v in (("low", low), ("high", high)):
            if v is not None and not _finite(v):
                raise ValueError(f"histogram_data: {k} must be a number, got {v!r}")
        if low is not None and high is not None and not low < high:
            raise ValueError(f"histogram_data: low must be below high, got {low!r} and {high!r}")
        self.bins, self.low, self.high = bins, low, high

    def numbers(self):
        return {"bins": self.bins, "low": self.low, "high": self.high}

    def _new(self, owner, model):
        return HistogramData(self, owner, model)


class HistogramData(_Element):
    # ponytail: every value is kept, for bins from the data; a fixed range could keep counts only
    def __init__(self, decl, owner, model):
        super().__init__(decl, owner, model)
        self.values = []

    def add(self, v):
        self._number(v)
        self._record(v=v)
        self.values.append(v)

    @property
    def count(self):
        return len(self.values)

    @property
    def mean(self):
        return math.fsum(self.values) / len(self.values) if self.values else math.nan

    def bins(self) -> list:
        return bin_counts(self.values, self.decl.bins, self.decl.low, self.decl.high)


def bin_counts(values, n, low=None, high=None) -> list:
    """[(low, high, count)] of `n` equal bins; the last bin holds its high end. A missing end is
    the values' own; with no values and a missing end, no bins."""
    if (low is None or high is None) and not values:
        return []
    low = min(values) if low is None else low
    high = max(values) if high is None else high
    if high < low:
        return [(low, low, 0)] * n
    span = high - low
    counts = [0] * n
    for v in values:
        if low <= v <= high:
            counts[min(int((v - low) * n / span), n - 1) if span else 0] += 1
    edge = [low + span * i / n for i in range(n)] + [high]
    return [(edge[i], edge[i + 1], counts[i]) for i in range(n)]


class dataset(_Decl):
    """Points (x, y). `add(x, y)` by hand; with `value` (a callable of the owner) and `every`, it
    also samples (now, value) every `every` from `first` after its owner starts. `keep` holds
    only the latest N in memory (`points`); `count`, `mean` (of y), and `last` cover every add."""
    kind = "dataset"

    def __init__(self, value=None, every=None, first=0, keep=None, name=None):
        super().__init__(name)
        if (value is None) != (every is None):
            raise ValueError("dataset: value and every go together (sampling), or neither (add by hand)")
        if value is not None and not callable(value):
            raise TypeError(f"dataset: value must be a callable of the owner, got {value!r}")
        if every is not None:
            _check("dataset", "every", every, above0=True)
        _check("dataset", "first", first)
        if keep is not None and (isinstance(keep, bool) or not isinstance(keep, int) or keep < 1):
            raise ValueError(f"dataset: keep must be an int >= 1, got {keep!r}")
        self.value, self.every, self.first, self.keep = value, every, first, keep

    def numbers(self):
        return {"every": self.every, "first": self.first, "keep": self.keep} if self.value is not None \
            else {"keep": self.keep}

    def _new(self, owner, model):
        return DataSet(self, owner, model)


class DataSet(_Element):
    def __init__(self, decl, owner, model):
        super().__init__(decl, owner, model)
        self._points = deque(maxlen=decl.keep)
        self.count, self._sum, self.last, self._tok = 0, 0.0, None, None

    def add(self, x, y):
        self._number(x)
        self._number(y)
        self._record(x=x, v=y)
        self._points.append((x, y))
        self.count += 1
        self._sum += y
        self.last = (x, y)

    @property
    def points(self) -> list:
        return list(self._points)

    @property
    def mean(self):
        return self._sum / self.count if self.count else math.nan

    def _start(self):
        if self.decl.value is not None:
            self._schedule(self.decl.first)

    def _schedule(self, delay):
        self._tok = tok = object()
        self.model.env.timeout(delay).callbacks.append(lambda _: self._tick(tok))

    def _tick(self, tok):
        from vz.core.agent import _act
        if tok is not self._tok:
            return
        self._schedule(self.decl.every)
        v = _act(self.owner, f"dataset {self.name}", lambda: call(self.decl.value, 1, self.owner, rng=self.model.rng))
        self.add(self.model.env.now, v)

    def _stop(self):
        self._tok = None


class output(_Decl):
    """A callable of the owner, worked out once when the run ends: a number (or None) per
    replication, read after the run as `.value`. On an agent type, each agent there at the end."""
    kind = "output"

    def __init__(self, value, name=None):
        super().__init__(name)
        if not callable(value):
            raise TypeError(f"output: value must be a callable of the owner, got {value!r}")
        self.value = value

    def _new(self, owner, model):
        return Output(self, owner, model)


class Output(_Element):
    def __init__(self, decl, owner, model):
        super().__init__(decl, owner, model)
        self.value = None

    def _finish(self):
        from vz.core.agent import _act
        v = _act(self.owner, f"output {self.name}", lambda: call(self.decl.value, 1, self.owner, rng=self.model.rng))
        if v is not None and not _finite(v):
            raise SimError(f"{self.where}: the value must be a finite number or None, got {v!r}")
        self.value = v
        self._record(v=v)


CHART_KINDS = ("time_plot", "time_stack", "plot", "bar", "stack", "pie", "histogram")
CHART_KEYS = ("name", "kind", "title", "x", "y", "w", "h", "series", "window", "y_min", "y_max", "legend")
SERIES_KEYS = ("title", "source", "color")
TIME_KINDS = ("time_plot", "time_stack")
_SOURCE_FORM = ('must be ["var", name], ["population", name, "size" or "<statechart>.<state>"], ["pool", id, "in_use" '
                'or "utilization"], ["block", id, "contents"], or ["data", name]')
_DATA_WORDS = {"dataset": "Data Set", "statistics": "Statistics", "histogram": "histogram data", "output": "output"}


def source_problem(src, chart_kind, has) -> str | None:
    """What is wrong with a chart series' source, or None. `has` says what the model has: "vars"
    (Main's traced vars), "pools", "blocks", "data" (name: kind, None for a kind reported
    elsewhere), "pops" (name: agent type), and "leaves" (agent type, chart) -> (its leaf states,
    whether the chart exists). The model file and the engine both ask this, so their words match."""
    if not (isinstance(src, list) and src and all(isinstance(x, str) for x in src)
            and (src[0] in ("var", "data") and len(src) == 2 or src[0] in ("population", "pool", "block") and len(src) == 3)
            and (src[0] != "pool" or src[2] in ("in_use", "utilization"))
            and (src[0] != "block" or src[2] == "contents")):
        return _SOURCE_FORM
    scope, id = src[0], src[1]
    if scope == "var" and id not in has["vars"]:
        return f"no traced var {id!r} of main"
    if scope == "pool" and id not in has["pools"]:
        return f"no pool {id!r}"
    if scope == "block" and id not in has["blocks"]:
        return f"no block {id!r}"
    if scope == "population":
        if id not in has["pops"]:
            return f"no population {id!r}"
        if src[2] != "size":
            chart, _, state = src[2].partition(".")
            agent = has["pops"][id]
            got, there = has["leaves"](agent, chart) if isinstance(agent, str) else ([], False)
            if not there:
                return f"{agent} has no statechart {chart!r}"
            if state not in got:
                return f"{agent}'s statechart {chart} has no leaf state {state!r}"
    kinds = has["data"]
    if scope == "data" and id not in kinds:
        return f"no data element {id!r}"
    if scope == "data" and kinds[id] is None:
        return None  # its kind is reported where it is declared
    what = f"{_DATA_WORDS.get(kinds[id], 'data')} {id!r}" if scope == "data" else f"{scope} {id!r}"
    if chart_kind in TIME_KINDS and scope == "data" and kinds[id] != "dataset":
        return f"a {chart_kind} cannot draw {what}; it takes a var, a population, a pool, a block, or a Data Set"
    if chart_kind == "plot" and not (scope == "data" and kinds[id] == "dataset"):
        return f"a plot cannot draw {what}; it takes Data Sets"
    if chart_kind == "histogram" and not (scope == "data" and kinds[id] in ("histogram", "statistics")):
        return f"a histogram cannot draw {what}; it takes Histogram Data or Statistics"
    return None


def option_problems(kind, options) -> list:
    """[(key, message)] for a chart's option values: numbers for x, y, y_min, y_max; above 0 for w,
    h, window; a window only on the time kinds; true or false for legend; a string title; y_min
    below y_max. The model file and the engine both ask this."""
    out = []
    for key, v in options.items():
        if key == "title" and not isinstance(v, str):
            out.append((key, "must be a string"))
        elif key in ("x", "y", "y_min", "y_max") and not _finite(v):
            out.append((key, "must be a number"))
        elif key in ("w", "h", "window") and not (_finite(v) and v > 0):
            out.append((key, "must be a number above 0"))
        elif key == "window" and kind in CHART_KINDS and kind not in TIME_KINDS:
            out.append((key, "only a time_plot or time_stack takes a window"))
        elif key == "legend" and not isinstance(v, bool):
            out.append((key, "must be true or false"))
    if _finite(options.get("y_min")) and _finite(options.get("y_max")) and not options["y_min"] < options["y_max"]:
        out.append(("y_max", "must be above y_min"))
    return out


def series_problems(s) -> list:
    """[(key, message)] for a series' title and color: strings."""
    return [(k, "must be a string") for k in ("title", "color") if k in s and not isinstance(s[k], str)]


def chart(name, kind, series, options) -> dict:
    """A chart as the header holds it: {"name", "kind", "series", ...options}, checked for its form
    (its sources are checked against the model when the run starts). Raises ValueError."""
    import json
    if not isinstance(name, str) or not name.isidentifier():
        raise ValueError(f"chart name must be a Python identifier, got {name!r}")
    where = f"chart {name}"
    if kind not in CHART_KINDS:
        raise ValueError(f"{where}: kind must be one of {', '.join(CHART_KINDS)}")
    for k in options:
        if k not in CHART_KEYS or k in ("name", "kind", "series"):
            raise ValueError(f"{where}: unknown option {k!r}; there are {', '.join(CHART_KEYS[2:])}")
    if not isinstance(series, (list, tuple)) or not series:
        raise ValueError(f"{where}: a chart needs at least one series")
    for k, message in option_problems(kind, options):
        raise ValueError(f"{where}: {k}: {message}")
    out = []
    for i, s in enumerate(series):
        if not isinstance(s, dict) or "source" not in s:
            raise ValueError(f"{where}: series {i} needs a source")
        bad = [k for k in s if k not in SERIES_KEYS]
        if bad:
            raise ValueError(f"{where}: series {i} has unknown key {bad[0]!r}; there are {', '.join(SERIES_KEYS)}")
        for k, message in series_problems(s):
            raise ValueError(f"{where}: series {i}: {k}: {message}")
        out.append({**s, "source": list(s["source"]) if isinstance(s["source"], (list, tuple)) else s["source"]})
    c = {"name": name, "kind": kind, "series": out, **options}
    try:
        json.dumps(c, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError(f"{where}: its options must be JSON values") from None
    return c


KINDS = {"dataset": dataset, "statistics": statistics, "histogram": histogram_data, "output": output}
