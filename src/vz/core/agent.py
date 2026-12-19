"""Agents: entities that act. An agent type declares parameters, variables, functions, events, and
lifecycle actions; a population holds agents of one type; Main is the model's own agent.

Nothing here has a SimPy process: an event occurrence, a scheduled call, and an arrival are each
one `env.timeout` with a callback, dropped by a token when cancelled. Actions run in zero time.
Spec: docs/superpowers/specs/2026-12-19-agent-layer-design.md
"""
import copy
import inspect
import math
import numbers
import types

from vz.core import data as dt
from vz.core import statechart as sc
from vz.core.callables import call
from vz.core.entity import Entity, traced
from vz.core.errors import SimError

TRIGGERS = ("once", "cyclic", "rate", "manual")


class param:
    """An agent parameter: set at creation (`Pop.add(name=value)`), read-only after."""

    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        return obj.__dict__.get(self.name, self.default)

    def __set__(self, obj, value):
        raise SimError(f"{type(obj).__name__}.{self.name}: a param is read-only after creation")


class var(traced):
    """An agent variable. Traced (the default): every change records an `attr` row, so its value is
    a number, bool, string, or other strict JSON. `traced=False`: any Python value, no rows. Each
    agent starts with its own copy of `initial`."""

    def __init__(self, initial=None, traced=True):
        super().__init__(initial)
        self.traced = traced

    def __set__(self, obj, value):
        if self.traced:
            super().__set__(obj, value)
        else:
            obj.__dict__[self.name] = value


def _check_time(where, key, v, above0=False):
    if callable(v):
        return v
    if isinstance(v, bool) or not isinstance(v, numbers.Real) or not (v > 0 if above0 else v >= 0):
        raise ValueError(f"{where}: {key} must be a number {'above 0' if above0 else '>= 0'} or a callable, got {v!r}")
    return v


class event:
    """An event. Its trigger follows from what is given: `at` (once, that long after its owner
    starts), `every` with `first` (cyclic), `rate` (exponential gaps, mean 1/rate), or none of
    them (manual: fires only when restarted). Each number may be a callable(owner[, rng]),
    worked out each time the next occurrence is scheduled. `action` is a callable(owner[, rng]),
    or, on an agent type, the name of one of its methods.

        class Passenger(Agent):
            tick = event("step", every=1.0)
    """

    def __init__(self, action, *, at=None, every=None, first=None, rate=None, name=None):
        self.name = name
        where = f"event {name}" if name else "event"
        given = [k for k, v in (("at", at), ("every", every), ("rate", rate)) if v is not None]
        if len(given) > 1:
            raise ValueError(f"{where}: give one of at, every, or rate, not {' and '.join(given)}")
        if first is not None and every is None:
            raise ValueError(f"{where}: first goes with every")
        if not (callable(action) or isinstance(action, str)):
            raise TypeError(f"{where}: action must be a callable or a method name, got {action!r}")
        self.trigger = {"at": "once", "every": "cyclic", "rate": "rate"}[given[0]] if given else "manual"
        self.action = action
        self.at = None if at is None else _check_time(where, "at", at)
        self.every = None if every is None else _check_time(where, "every", every, above0=True)
        self.first = 0.0 if first is None else _check_time(where, "first", first)
        self.rate = None if rate is None else _check_time(where, "rate", rate, above0=True)

    def __set_name__(self, owner, name):
        self.name = self.name or name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        return obj.__dict__["_events"][self.name]


class Call:
    """A scheduled call (`after`). `cancel()` stops it if it has not run; `active` until it runs."""

    def __init__(self, owner, fn, args):
        self._owner, self._fn, self._args, self.active = owner, fn, args, True

    def cancel(self):
        if self.active:
            self.active = False
            _calls(self._owner).discard(self)

    def _run(self, _):
        if not self.active:
            return
        self.active = False
        _calls(self._owner).discard(self)
        _act(self._owner, f"a call to {getattr(self._fn, '__name__', 'a function')} by after", self._fn, *self._args)


def _calls(owner):
    return owner.__dict__.setdefault("_calls", set()) if isinstance(owner, Agent) else _NO_CALLS


class _NoCalls(set):
    def add(self, x):
        pass


_NO_CALLS = _NoCalls()  # Main's calls need no tracking: nothing cancels them all at once


def _model(owner):
    return owner.__dict__["model"] if isinstance(owner, Main) else owner._pop.model


def _label(owner) -> str:
    return "main" if isinstance(owner, Main) else f"agent type {type(owner).__name__!r}"


class _scope:
    """An action under way. When the outermost one ends, statecharts settle: conditions are
    checked and messages delivered (`statechart.settle`); with neither, nothing happens."""
    __slots__ = ("m",)

    def __init__(self, m):
        self.m = m

    def __enter__(self):
        self.m._depth += 1

    def __exit__(self, kind, *_):
        m = self.m
        m._depth -= 1
        if kind is None and not m._depth and (m._mail or m._conds):
            sc.settle(m)


def _act(owner, element, fn, *args):
    """Run one action of `owner`. One that raises is marked with its owner and element for the
    run's error note; one that yields is refused (actions take no time)."""
    try:
        with _scope(_model(owner)):
            got = fn(*args)
    except Exception as ex:
        if not hasattr(ex, "_vz_where"):
            ex._vz_where = (owner, element)
        raise
    if inspect.isgenerator(got):
        raise SimError(f"{_label(owner)}, {element}: an action runs in zero time and must not yield")
    return got


def after(owner, delay, fn, *args) -> Call:
    model = _model(owner)
    if model.env is None:
        raise SimError(f"{_label(owner)}: after works during a run")
    if isinstance(delay, bool) or not isinstance(delay, numbers.Real) or not delay >= 0:
        raise SimError(f"{_label(owner)}: after needs a delay >= 0, got {delay!r}")
    if not callable(fn):
        raise SimError(f"{_label(owner)}: after needs a function, got {fn!r}")
    c = Call(owner, fn, args)
    _calls(owner).add(c)
    model.env.timeout(delay).callbacks.append(c._run)
    return c


class EventHandle:
    """One owner's event during a run: `restart(delay)`, `reset()`, `active`."""

    def __init__(self, decl, owner):
        self.decl, self.owner, self._tok = decl, owner, None
        a = decl.action
        self._fire_fn = getattr(owner, a) if isinstance(a, str) else (lambda: call(a, 1, owner, rng=_model(owner).rng))

    @property
    def active(self) -> bool:
        return self._tok is not None

    def _value(self, key, above0=False):
        v = getattr(self.decl, key)
        model = _model(self.owner)
        if callable(v):
            v = _act(self.owner, f"event {self.decl.name} ({key})", lambda: call(v, 1, self.owner, rng=model.rng))
        if isinstance(v, bool) or not isinstance(v, numbers.Real) or not (v > 0 if above0 else v >= 0):
            raise SimError(f"{_label(self.owner)}, event {self.decl.name}: {key} is {v!r} at t={model.env.now}; "
                           f"it must be a number {'above 0' if above0 else '>= 0'}")
        return v

    def _gap(self):
        rate = self._value("rate", above0=True)
        return 0.0 if rate == math.inf else _model(self.owner).rng.expovariate(rate)

    def _start(self):
        t = self.decl.trigger
        if t == "once":
            self._schedule(self._value("at"))
        elif t == "cyclic":
            self._schedule(self._value("first"))
        elif t == "rate":
            self._schedule(self._gap())

    def _schedule(self, delay):
        self._tok = tok = object()
        _model(self.owner).env.timeout(delay).callbacks.append(lambda _: self._fire(tok))

    def _fire(self, tok):
        if tok is not self._tok:
            return
        self._tok = None
        t = self.decl.trigger
        if t == "cyclic":
            self._schedule(self._value("every", above0=True))
        elif t == "rate":
            self._schedule(self._gap())
        _act(self.owner, f"event {self.decl.name}", self._fire_fn)

    def restart(self, delay=None):
        """Cancel what is pending and fire after `delay`; cyclic and rate events go on from there.
        No delay: a cyclic event's `first`, a rate event's next gap; once and manual need one."""
        if delay is None:
            t = self.decl.trigger
            if t in ("once", "manual"):
                raise SimError(f"{_label(self.owner)}, event {self.decl.name}: restart needs a delay")
            delay = self._value("first") if t == "cyclic" else self._gap()
        if isinstance(delay, bool) or not isinstance(delay, numbers.Real) or not delay >= 0:
            raise SimError(f"{_label(self.owner)}, event {self.decl.name}: restart needs a delay >= 0, got {delay!r}")
        self._schedule(delay)

    def reset(self):
        """Cancel what is pending; the event stays off until restarted."""
        self._tok = None


# Names an agent type may not declare: what Agent and Entity have, and what the engine sets.
_ENGINE = {"id", "block", "created_at", "held", "at", "members", "clone_of", "clones"}


def _declared(cls):
    params, vars_, events, charts, data = {}, {}, {}, {}, {}
    for c in reversed(cls.__mro__):
        for n, v in vars(c).items():
            for group in (params, vars_, events, charts, data):
                group.pop(n, None)
            if isinstance(v, param):
                params[n] = v
            elif isinstance(v, traced):
                vars_[n] = v
            elif isinstance(v, event):
                events[n] = v
            elif isinstance(v, sc.statechart):
                charts[n] = v
            elif isinstance(v, dt._Decl):
                data[n] = v
    return types.SimpleNamespace(params=params, vars=vars_, events=events, charts=charts, data=data)


class Agent(Entity):
    """An entity that acts. Declare `param`s, `var`s, and `event`s as class attributes; any other
    method is a function. `on_startup` runs after creation, `on_arrival` when a `move_to` ends,
    `on_destroy` before removal. Inside: `self.model`, `self.main`, `self.rng`, `self.now`,
    `self.population`, `self.after(delay, fn, *args)`."""

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        cls._vz = d = _declared(cls)
        for n in (*d.params, *d.vars, *d.events, *d.charts, *d.data):
            if n in _ENGINE or n.startswith("_") or (n in vars(Agent) and n not in ("on_startup", "on_arrival", "on_destroy")):
                raise TypeError(f"{cls.__name__}.{n}: the engine uses this name on an agent")

    def __init__(self, **values):
        d = type(self)._vz
        self.id = None
        self.block = None
        self.created_at = None
        for n, v in d.vars.items():
            self.__dict__[n] = copy.deepcopy(v.default)
        for n, v in values.items():
            if n not in d.params and n not in d.vars:
                have = ", ".join((*d.params, *d.vars)) or "none"
                raise SimError(f"{type(self).__name__}: no param or var {n!r}; it has {have}")
            self.__dict__[n] = v

    def on_startup(self):
        pass

    def on_arrival(self):
        pass

    def on_destroy(self):
        pass

    @property
    def model(self):
        return self._pop.model

    @property
    def main(self):
        return self._pop.model.main

    @property
    def rng(self):
        return self._pop.model.rng

    @property
    def now(self):
        return self._pop.model.env.now

    @property
    def population(self):
        return self._pop

    def after(self, delay, fn, *args) -> Call:
        """Run fn(*args) after `delay`. Cancelled when this agent is removed."""
        self._live("after")
        return after(self, delay, fn, *args)

    def send(self, msg, to):
        """Send `msg` to an agent, main, or a population (each agent in it); delivered after the
        current action, in send order, to each of the receiver's statecharts and `on_message`."""
        self._live("send")
        sc.send(self, msg, to)

    def traced_values(self) -> dict:
        """The create row's attrs: params, traced vars, and each statechart's first leaf state, by name."""
        d = type(self)._vz
        names = sorted({*d.params, *(n for n, v in d.vars.items() if getattr(v, "traced", True)), *d.charts})
        return {n: d.charts[n].first_leaf if n in d.charts else getattr(self, n) for n in names}

    # Movement. A walk is one `move` row and one timeout; `_walk` is (t0, time, start, paths, to,
    # length, token) while it lasts, and a new move, a jump, a stop, or removal drops it.
    @property
    def moving(self) -> bool:
        return self.__dict__.get("_walk") is not None

    def _space(self, what):
        self._live(what)
        space = self._pop.model.space
        if space is None:
            raise SimError(f"{type(self).__name__}: {what} needs a space (set model.space)")
        return space

    def _halt(self):
        """End the walk under way, if any, at the point reached; return where the agent is."""
        walk = self.__dict__.get("_walk")
        if walk is not None:
            t0, time, start, paths, to, length, _ = walk
            done = length * (self.now - t0) / time if time else length
            self.at = self._pop.model.space.reached(start, paths, to, done)
            self._walk = None
        return self.at

    def move_to(self, to, speed=None, via="straight"):
        """Walk to `to` (a place id or a point (x, y)) at `speed` (None: this agent's `speed`
        param if it has one, else the space's), "straight" or over the "paths". Returns at once;
        `on_arrival` runs on getting there. A move during a walk starts from the point reached."""
        space = self._space("move_to")
        m = self._pop.model
        if via not in ("straight", "paths"):
            raise SimError(f"{type(self).__name__}: via must be 'straight' or 'paths', got {via!r}")
        target = _location(m, self, to)
        if target is None:
            raise SimError(f"{type(self).__name__}: move_to needs a place or a point, got None")
        start = self._halt()
        if start is None:
            raise SimError(f"{self!r} has no location to walk from: give it one with at= or jump_to")
        if via == "paths":
            if not isinstance(target, str):
                raise SimError(f"{type(self).__name__}: via paths goes to a place, not the point {to!r}")
            try:
                paths, length = space.route(start, target)
            except SimError as ex:
                raise SimError(f"{self!r}: {str(ex).removeprefix('space: ')}") from None
        else:
            paths, length = [], math.dist(space.xy(start), space.xy(target))
        if speed is None:
            speed = self.speed if "speed" in type(self)._vz.params else space.speed
        if isinstance(speed, bool) or not isinstance(speed, numbers.Real) or not speed > 0:
            raise SimError(f"{self!r}: speed {speed!r} at t={self.now}; a speed must be above 0")
        time = 0.0 if length == 0 or speed == math.inf else length / speed
        m.record("move", self, None, data={"from": _json(start), "to": _json(target), "paths": paths,
                                            "length": float(length), "time": time})
        self._walk = (self.now, time, start, paths, target, length, tok := object())
        m.env.timeout(time).callbacks.append(lambda _: self._arrive(tok))

    def _arrive(self, tok):
        walk = self.__dict__.get("_walk")
        if walk is None or walk[-1] is not tok:
            return
        self._walk = None
        self.at = walk[4]
        with _scope(self._pop.model):
            _act(self, "on_arrival", self.on_arrival)
            for c in self.__dict__.get("_charts", {}).values():
                c._arrival()

    def jump_to(self, to):
        """Be at `to` now: a `move` row with time 0, and no on_arrival."""
        space = self._space("jump_to")
        target = _location(self._pop.model, self, to)
        start = self._halt()
        length = 0.0 if start is None or target is None else math.dist(space.xy(start), space.xy(target))
        self._pop.model.record("move", self, None, data={"from": _json(start), "to": _json(target), "paths": [],
                                                         "length": float(length), "time": 0.0})
        self.at = target

    def stop(self):
        """End the walk where it is: a `move` row with time 0 from that point to itself."""
        self._space("stop")
        if self.moving:
            here = self._halt()
            self._pop.model.record("move", self, None, data={"from": _json(here), "to": _json(here), "paths": [],
                                                             "length": 0.0, "time": 0.0})

    def _live(self, what):
        if self.__dict__.get("_pop") is None or self.__dict__.get("_gone"):
            raise SimError(f"{self!r}: {what} needs an agent in a population (it was never added, or was removed)")


class Population:
    """Agents of one type, in order of creation. `add(at=..., **params)`, `remove(agent)`,
    `len`, iteration, `random()`."""

    def __init__(self, model, name, agent, size=0, init=None):
        if not (isinstance(agent, type) and issubclass(agent, Agent)):
            raise TypeError(f"population {name}: agent must be an Agent subclass, got {agent!r}")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ValueError(f"population {name}: size must be an int >= 0, got {size!r}")
        init = dict(init or {})
        for k in init:
            if k != "at" and k not in agent._vz.params and k not in agent._vz.vars:
                raise ValueError(f"population {name}: {agent.__name__} has no param or var {k!r}")
        self.model, self.name, self.agent, self.size, self.init = model, name, agent, size, init
        self._agents = {}
        self._list = None  # the agents as a list for random(), made on demand, dropped on add and remove

    def __repr__(self):
        return f"Population({self.name!r}, {self.agent.__name__}, {len(self._agents)} agents)"

    def _setup(self):
        self._agents = {}
        self._list = None

    def _start(self):
        rng = self.model.rng
        for i in range(self.size):
            self.add(**{k: call(v, 1, i, rng=rng) if callable(v) else v for k, v in self.init.items()})

    def add(self, at=None, **values) -> Agent:
        """A new agent at `at` (a place id, a point (x, y), or None): records `create`, starts its
        events, runs `on_startup`, and returns it."""
        m = self.model
        if m.env is None:
            raise SimError(f"{self.name}: add agents during a run (or give the population a size)")
        with _scope(m):
            return self._add(m, at, values)

    def _add(self, m, at, values):
        a = self.agent(**values)
        a.at = _location(m, a, at)
        a.id = m._next_id
        m._next_id += 1
        a.created_at = m.env.now
        a.held = []
        a._pop = self
        a._model = m  # from here on a traced var's change records a row
        self._agents[a] = None
        self._list = None
        data = {"type": type(a).__name__, "attrs": a.traced_values(), "population": self.name}
        if a.at is not None:
            data["at"] = _json(a.at)
        m.record("create", a, None, data=data)
        a.__dict__["_data"] = elements = {n: d._new(a, m) for n, d in type(a)._vz.data.items()}
        a.__dict__["_events"] = handles = {n: EventHandle(d, a) for n, d in type(a)._vz.events.items()}
        for h in handles.values():
            h._start()
        for x in elements.values():
            x._start()
        a.__dict__["_charts"] = charts = {n: sc.Chart(d, a, i) for i, (n, d) in enumerate(type(a)._vz.charts.items())}
        for c in charts.values():
            c._start()
            if a.__dict__.get("_removing"):
                return a
        _act(a, "on_startup", a.on_startup)
        return a

    def remove(self, a):
        """Runs `on_destroy`, cancels the agent's walk, events, and calls, and records `destroy`."""
        if a not in self._agents or a.__dict__.get("_removing"):
            raise SimError(f"{self.name}: {a!r} is not in it")
        with _scope(self.model):
            self._remove(a)

    def _remove(self, a):
        a._removing = True
        for c in a.__dict__.get("_charts", {}).values():
            c._stop()
        _act(a, "on_destroy", a.on_destroy)
        a._halt()
        for h in a.__dict__["_events"].values():
            h.reset()
        for x in a.__dict__["_data"].values():
            x._stop()
        for c in list(_calls(a)):
            c.cancel()
        del self._agents[a]
        self._list = None
        self.model.record("destroy", a, None)
        a._gone = True
        a._model = None  # no rows for it any more

    def __len__(self):
        return len(self._agents)

    def __iter__(self):
        # ponytail: a copy per loop, so the body may add and remove; O(n) each time
        return iter(list(self._agents))

    def __contains__(self, a):
        return a in self._agents

    def random(self):
        """One agent drawn with the replication's rng, or None if there are none.
        ponytail: the list is remade after each add or remove, O(n) then; a model that adds and
        draws in turn pays that per draw, and would need an indexed list with swap removal."""
        if not self._agents:
            return None
        if self._list is None:
            self._list = list(self._agents)
        return self._list[self.model.rng.randrange(len(self._list))]


def _location(m, a, at):
    if at is None:
        return None
    if m.space is None:
        raise SimError(f"{type(a).__name__}: at={at!r} needs a space (set model.space)")
    if isinstance(at, str):
        if at not in m.space.places:
            raise SimError(f"{type(a).__name__}: no place {at!r} in the model's space")
        return at
    if isinstance(at, (list, tuple)) and len(at) == 2 and all(isinstance(v, numbers.Real) and not isinstance(v, bool)
                                                            and math.isfinite(v) for v in at):
        return ("xy", float(at[0]), float(at[1]))
    raise SimError(f"{type(a).__name__}: at must be a place id or a point (x, y), got {at!r}")


def _json(at):
    """A location as row data: a place id, {"path", "at"}, or {"x", "y"}."""
    if at is None or isinstance(at, str):
        return at
    return {"x": at[1], "y": at[2]} if len(at) == 3 else {"path": at[0], "at": at[1]}


# Names Main itself has; no element may take one.
MAIN_NAMES = frozenset({"model", "main", "rng", "now", "after", "events", "emit", "send"})


class Main:
    """The model's own agent, one per replication: its params, vars, functions, populations, and
    events by name (`main.multiplier`, `main.count += 1`, `main.spawn(...)`, `main.passengers`,
    `main.events.alarm`)."""

    def __init__(self, model):
        d = self.__dict__
        d["model"] = model
        d.update(model.params)
        for n, v in model.untraced.items():
            d[n] = copy.deepcopy(v)
        for n, fn in model.functions.items():
            d[n] = types.MethodType(fn, self)
        d.update(model.populations)
        d["events"] = types.SimpleNamespace(**{n: EventHandle(e, self) for n, e in model.events.items()})
        d["_charts"] = {n: sc.Chart(c, self, i) for i, (n, c) in enumerate(model.statecharts.items())}
        d.update(d["_charts"])
        d["_data"] = {n: x._new(self, model) for n, x in model.data.items()}
        d.update(d["_data"])

    def __getattr__(self, name):  # only for what is not in __dict__: the traced vars
        v = self.__dict__["model"].vars.get(name)
        if v is None:
            raise AttributeError(f"main has no {name!r}")
        return v.value

    def __setattr__(self, name, value):
        m = self.model
        if name in m.vars:
            m.vars[name].value = value
        elif name in m.untraced:
            self.__dict__[name] = value
        elif name in m.params:
            raise SimError(f"main.{name}: a param is read-only during a run")
        else:
            raise SimError(f"main has no variable {name!r}; declare it with model.var")

    @property
    def main(self):
        return self

    @property
    def rng(self):
        return self.model.rng

    @property
    def now(self):
        return self.model.env.now

    def after(self, delay, fn, *args) -> Call:
        return after(self, delay, fn, *args)

    def emit(self, data):
        self.model.emit(data)

    def send(self, msg, to):
        """Send `msg` to an agent, main, or a population; see Agent.send."""
        sc.send(self, msg, to)

    def __repr__(self):
        return "main"
