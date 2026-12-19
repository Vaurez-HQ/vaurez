"""Model: holds blocks and connections, runs replications, produces a trace."""
import numbers
import random
from collections import deque
import warnings
from collections import Counter
from functools import cached_property
from importlib.metadata import version

import simpy

from vz.core import trace
from vz.core import data as dt
from vz.core.agent import MAIN_NAMES, Agent, Main, Population, _scope, event
from vz.core.statechart import statechart
from vz.core.callables import call
from vz.core.entity import Entity
from vz.core.errors import SimError
from vz.core.ports import InPort, OutPort, drain
from vz.resources.dispatch import Dispatcher
from vz.resources.pool import ResourcePool


ZERO_TIME_LIMIT = 1_000_000  # trace rows at one t before a run is called a zero-time loop


class Var:
    """A model-level number (stock on hand, orders open). Every change records a `var` row with
    data {"name", "value"}; the value resets to `initial` at the start of every replication."""

    def __init__(self, model, name, initial):
        self.model, self.name, self.initial = model, name, _number(name, initial)
        self._value = initial

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        if self.model.env is None:
            raise SimError(f"var {self.name!r}: change it during a run (set the start value with initial)")
        self._value = _number(self.name, v)
        self.model.record("var", data={"name": self.name, "value": self._value})

    def add(self, dx):
        self.value = self._value + _number(self.name, dx)

    def _reset(self):
        self._value = self.initial
        self.model.record("var", data={"name": self.name, "value": self.initial})


def _number(name, v):
    if not isinstance(v, numbers.Real) or isinstance(v, bool) or v != v:
        raise TypeError(f"var {name!r}: value must be a number (not NaN), got {v!r}")
    return v


class Model:
    def __init__(self, seed=0):
        self.seed = seed
        self.blocks = {}
        self.pools = {}
        self.vars = {}
        self.space = None  # a vz.space.Space, for models where things have a place
        self.env = None
        self.rng = None
        self.rep = 0
        self.run_defaults = {}  # until, warmup, replications from a model file's "run"
        # Main's elements (agent layer); `main` is made fresh each replication.
        self.params, self.untraced, self.functions, self.populations, self.events = {}, {}, {}, {}, {}
        self.statecharts = {}
        self.data = {}  # Main's data elements by name (vz.core.data)
        self.charts = {}  # charts by name: presentation, in the header only
        self.main = None
        self._depth, self._mail, self._conds = 0, deque(), set()  # statecharts: actions under way, mail, conditions

    def _new_name(self, name, what):
        """A name for one of Main's elements: unique across them, the blocks, and the pools."""
        if not isinstance(name, str) or not name.isidentifier():
            raise ValueError(f"{what} name must be a Python identifier, got {name!r}")
        if name in MAIN_NAMES or name.startswith("_"):
            raise ValueError(f"{what} {name!r}: {name!r} is a name main already has")
        for group in (self.params, self.vars, self.untraced, self.functions, self.populations, self.events,
                      self.statecharts, self.data, self.blocks, self.pools):
            if name in group:
                raise ValueError(f"duplicate name {name!r}; names are unique across main's elements, blocks, and pools")

    def add(self, item):
        """Add a block or a ResourcePool. Ids are unique across both."""
        if item.id in self.blocks or item.id in self.pools:
            raise ValueError(f"duplicate id {item.id!r}")
        if any(item.id in g for g in (self.params, self.untraced, self.functions, self.populations, self.events,
                                      self.statecharts, self.data)) \
                or (item.id in self.vars and (self.params or self.populations or self.events)):
            raise ValueError(f"duplicate id {item.id!r}: main already has an element of that name")
        if item.model is not None:
            raise ValueError(f"{item.id!r} already belongs to a model")
        item.model = self
        (self.pools if isinstance(item, ResourcePool) else self.blocks)[item.id] = item
        return item

    def connect(self, out, inp):
        if not isinstance(out, OutPort) or not isinstance(inp, InPort):
            raise TypeError("connect(out_port, in_port)")
        for p in (out, inp):
            if self.blocks.get(p.block.id) is not p.block:
                raise ValueError(f"block {p.block.id!r} was not added to this model")
        if out.target is not None:
            raise ValueError(f"{out.block.id}.{out.name} is already connected")
        out.target = inp

    def var(self, name, initial=0, traced=True) -> Var:
        """A traced model-level number; see Var. `traced=False`: any value, reset to a copy of
        `initial` every replication, read and written as `model.main.<name>`, recording nothing."""
        if not isinstance(name, str) or not name:
            raise ValueError("var name must be a non-empty string")
        if name in self.vars:
            raise ValueError(f"duplicate var {name!r}")
        if self.params or self.untraced or self.functions or self.populations or self.events or self.statecharts \
                or self.data or not traced:
            self._new_name(name, "var")
        if not traced:
            self.untraced[name] = initial
            return None
        self.vars[name] = v = Var(self, name, initial)
        return v

    def param(self, name, default):
        """A model parameter, read as `model.main.<name>`; fixed during a run. Its value is in the
        trace header (`graph.params`)."""
        self._new_name(name, "param")
        self.params[name] = default

    def function(self, fn, name=None):
        """A function of Main: `fn(main, *args)`, called as `model.main.<name>(*args)`."""
        if not callable(fn):
            raise TypeError(f"function: {fn!r} is not callable")
        name = name or fn.__name__
        self._new_name(name, "function")
        self.functions[name] = fn
        return fn

    def population(self, name, agent, size=0, init=None) -> Population:
        """Agents of type `agent`, read as `model.main.<name>`. `size` agents are made at the start
        of each replication, each with `init` values (a value or a callable(index[, rng]))."""
        if not (isinstance(agent, type) and issubclass(agent, Agent)):
            raise TypeError(f"population {name}: agent must be an Agent subclass, got {agent!r}")
        self._new_name(name, "population")
        self.populations[name] = p = Population(self, name, agent, size, init)
        return p

    def event(self, name, action, *, at=None, every=None, first=None, rate=None) -> event:
        """An event of Main; see vz.core.agent.event. `action(main[, rng])`. Read as `model.main.events.<name>`."""
        self._new_name(name, "event")
        self.events[name] = e = event(action, at=at, every=every, first=first, rate=rate, name=name)
        return e

    def statechart(self, name, initial, states, transitions=()) -> statechart:
        """A statechart of Main; see vz.core.statechart. Callables take `main`. Read as
        `model.main.<name>`; each state change records a `custom` row {"statechart", "state"}."""
        self._new_name(name, "statechart")
        c = statechart(initial, states, transitions, name=name)
        if any(t.trigger == "arrival" for t in c.transitions):
            raise ValueError(f"statechart {name}: main does not move, so it has no arrival trigger")
        self.statecharts[name] = c
        return c

    def _data(self, name, decl):
        self._new_name(name, decl.kind)
        decl.name = name
        self.data[name] = decl
        return decl

    def dataset(self, name, value=None, every=None, first=0, keep=None) -> dt.dataset:
        """A Data Set of Main; see vz.core.data. `value(main[, rng])`. Read as `model.main.<name>`."""
        return self._data(name, dt.dataset(value, every, first, keep))

    def statistics(self, name, continuous=False) -> dt.statistics:
        """A Statistics element of Main; see vz.core.data."""
        return self._data(name, dt.statistics(continuous))

    def histogram_data(self, name, bins=10, low=None, high=None) -> dt.histogram_data:
        """A Histogram Data element of Main; see vz.core.data."""
        return self._data(name, dt.histogram_data(bins, low, high))

    def output(self, name, value) -> dt.output:
        """An Output of Main: `value(main[, rng])` worked out when each replication ends."""
        return self._data(name, dt.output(value))

    def chart(self, name, kind, series, **options) -> dict:
        """A chart (presentation: it reads the trace and records nothing): `kind` one of
        vz.core.data.CHART_KINDS, `series` a list of {"source", "title", "color"}, options the
        model file's chart keys (title, x, y, w, h, window, y_min, y_max, legend). In the header
        as `graph.charts`; each source is checked against the model when the run starts."""
        c = dt.chart(name, kind, series, options)
        if name in self.charts:
            raise ValueError(f"duplicate chart name {name!r}")
        self.charts[name] = c
        return c

    def _check_charts(self):
        pops = {p.name: p.agent.__name__ for p in self.populations.values()}
        types = {p.agent.__name__: p.agent for p in self.populations.values()}

        def leaves(agent, chart):
            c = types[agent]._vz.charts.get(chart)
            return (c.leaves, True) if c is not None else ([], False)
        has = {"vars": self.vars, "pools": self.pools, "blocks": self.blocks, "pops": pops, "leaves": leaves,
               "data": {d.name: d.kind for d, _ in self.data_elements()}}
        for c in self.charts.values():
            for i, s in enumerate(c["series"]):
                problem = dt.source_problem(s["source"], c["kind"], has)
                if problem:
                    raise ValueError(f"chart {c['name']}, series {i}: {problem}")

    def data_elements(self) -> list:
        """(declaration, agent type name or None) of Main's data elements, then those of each
        population's agent type, each type once."""
        out = [(d, None) for d in self.data.values()]
        for agent in dict.fromkeys(p.agent for p in self.populations.values()):
            out += [(d, agent.__name__) for d in agent._vz.data.values()]
        return out

    @property
    def now(self):
        return self.env.now

    def record(self, kind, entity=None, block=None, port=None, resource=None, unit=None, data=None):
        self._seq += 1
        now = self.env.now
        if now != self._t0:
            self._t0, self._n0 = now, 0
        else:
            self._n0 += 1
            if self._n0 >= ZERO_TIME_LIMIT:
                self._zero_time_loop()
        self._rec.add(self.rep, self._seq, now, kind,
                      None if entity is None else entity.id,
                      None if block is None else block.id,
                      None if port is None else port.name,
                      resource, unit, data)

    def emit(self, data, entity=None, block=None):
        """Record a user-defined event (kind='custom')."""
        if block is None and entity is not None:
            block = entity.block
        self.record("custom", entity, block, data=data)

    def signal(self):
        """Re-evaluate every Hold and Wait condition, and every offer a block's `accept` refused,
        now. Conditions are never polled; a refused offer is otherwise re-checked only when its
        block frees space."""
        for b in self.blocks.values():
            b._signal()
        for b in self.blocks.values():
            drain(b)

    def new_entity(self, factory, block):
        e = call(factory, 0, rng=self.rng)
        if not isinstance(e, Entity):
            raise SimError(f"{block.id}: entity factory returned {type(e).__name__}, not an Entity")
        if getattr(e, "id", None) is not None:
            raise SimError(f"{block.id}: entity factory returned {e!r}, which already exists; return a new Entity each call")
        e.id = self._next_id
        self._next_id += 1
        e.block = block
        e.at = block.place
        e.created_at = self.env.now
        e.held = []
        e._model = self
        return e

    def _warn_deadlock(self):
        """Warn about a hold-and-wait cycle: waiting entities each holding a unit another one needs."""
        waits = {r.entity: r for r in self._dispatch.pending}
        edges = {e: [u.holder for opt in r.options for pool in opt for u in pool.units
                     if u.holder in waits and u.holder is not e] for e, r in waits.items()}
        state = {}  # entity -> 1 on the current path, 2 done
        for start in edges:
            if start in state:
                continue
            path, stack = [], [(start, iter(edges[start]))]
            state[start] = 1
            path.append(start)
            while stack:
                e, it = stack[-1]
                nxt = next(it, None)
                if nxt is None:
                    stack.pop()
                    path.pop()
                    state[e] = 2
                elif state.get(nxt) == 1:
                    cycle = path[path.index(nxt):]
                    held = lambda a: ", ".join(repr(u) for u in a.held)
                    msg = "; ".join(f"{a!r} in {waits[a].block.id} holds {held(a)}" for a in cycle)
                    warnings.warn(f"replication {self.rep}: deadlock at t={self.env.now}, each waits for a unit "
                                  f"the next one holds: {msg}", RuntimeWarning, stacklevel=3)
                    return
                elif nxt not in state:
                    state[nxt] = 1
                    path.append(nxt)
                    stack.append((nxt, iter(edges[nxt])))

    def _zero_time_loop(self):
        recent = Counter(r[5] for r in self._rec.rows[-10_000:] if r[5] is not None)
        top = ", ".join(f"{b} ({n})" for b, n in recent.most_common(3))
        raise SimError(f"{ZERO_TIME_LIMIT:,} trace rows at t={self.env.now} without time advancing: is there a "
                       f"loop where nothing takes time (zero delays, a zero interarrival without a limit)? "
                       f"Busiest blocks in the last rows: {top or 'none'}")

    def _outputs(self):
        """Each Output's value as the replication ends: Main's, then each population's agents."""
        for x in self.main._data.values():
            if isinstance(x, dt.Output):
                x._finish()
        for p in self.populations.values():
            for a in p:
                for x in a.__dict__["_data"].values():
                    if isinstance(x, dt.Output):
                        x._finish()

    def graph(self) -> dict:
        return {
            "blocks": [{"id": b.id, "type": type(b).__name__, **b.params()} for b in self.blocks.values()],
            "connections": [
                {"from": b.id, "out": p.name, "to": p.target.block.id, "in": p.target.name}
                for b in self.blocks.values() for p in b.outputs
            ],
            "pools": [{"id": p.id, "type": type(p).__name__, **p.params()} for p in self.pools.values()],
            "vars": [{"name": v.name, "initial": v.initial} for v in self.vars.values()],
            **({} if self.space is None else {"space": self.space.to_json()}),
            **({"params": dict(self.params)} if self.params else {}),
            **({"populations": [{"name": p.name, "agent": p.agent.__name__} for p in self.populations.values()]}
               if self.populations else {}),
            **({"statecharts": charts} if (charts := {
                p.agent.__name__: {n: c.leaves for n, c in p.agent._vz.charts.items()}
                for p in self.populations.values() if p.agent._vz.charts}) else {}),
            # a list per agent type, so the charts keep their order in a header written with sorted keys
            **({"statechart_fills": fills} if (fills := {
                p.agent.__name__: cs for p in self.populations.values()
                if (cs := [{"chart": c.name, "fills": c.fills} for c in p.agent._vz.charts.values() if c.fills])}) else {}),
            **({"data": [d.header(agent) for d, agent in data]} if (data := self.data_elements()) else {}),
            **({"charts": list(self.charts.values())} if self.charts else {}),
        }

    def _elaborate(self):
        for x in (*self.pools.values(), *self.blocks.values()):
            if x.place is not None and self.space is None:
                raise SimError(f"{x.id}: has a place, but the model has no space (set model.space)")
            if x.place is not None and x.place not in self.space.places:
                raise SimError(f"{x.id}: no place {x.place!r} in the model's space")
        for b in self.blocks.values():
            for p in b.outputs:
                if p.target is None:
                    raise SimError(f"{b.id}.{p.name} is not connected")
            for opt in getattr(b, "options", ()):
                for pool, qty in opt.items():
                    if self.pools.get(pool.id) is not pool:
                        raise SimError(f"{b.id}: pool {pool.id!r} was not added to this model")
                    if qty > pool.size:
                        raise SimError(f"{b.id}: asks for {qty} units of {pool.id!r}, which never has more than {pool.size}")
        for b in self.blocks.values():
            b._elaborated()
        seen = {}  # a data element's stats go by its name, so one name has one owner in the model
        for d, agent in self.data_elements():
            if d.name in seen:
                where = lambda a: "main" if a is None else f"agent type {a!r}"
                raise SimError(f"data element {d.name!r} is declared on {where(seen[d.name])} and on {where(agent)}; "
                               f"a data element's name is unique in the model")
            seen[d.name] = agent
        self._check_charts()

    def run(self, until, replications=1, warmup=0.0, on_rep=None) -> "RunResult":
        """`on_rep(rep)`, if given, is called as each replication starts (for progress)."""
        if not 0 <= warmup < until:
            raise ValueError("need 0 <= warmup < until")
        if isinstance(replications, bool) or not isinstance(replications, int) or replications < 1:
            raise ValueError(f"replications must be >= 1, an int; got {replications!r}")
        self._elaborate()
        self._rec = trace.Recorder()
        for rep in range(replications):
            if on_rep is not None:
                on_rep(rep)
            self.rep = rep
            self.env = simpy.Environment()
            self._t0, self._n0 = 0.0, 0
            self.rng = random.Random(f"{self.seed}:{rep}")
            self._seq = -1
            self._next_id = 0
            self._dispatch = Dispatcher(self)
            self._depth, self._mail, self._conds = 0, deque(), set()
            for x in (*self.pools.values(), *self.blocks.values()):
                x._setup()
            for v in self.vars.values():
                v._reset()
            self.main = Main(self)
            for p in self.populations.values():
                p._setup()
            for x in (*self.pools.values(), *self.blocks.values()):
                x._start()
            try:
                with _scope(self):
                    for p in self.populations.values():
                        p._start()
                    for h in vars(self.main.events).values():
                        h._start()
                    for x in self.main._data.values():
                        x._start()
                    for c in self.main._charts.values():
                        c._start()
                self.env.run(until=until)
                self._outputs()
            except Exception as ex:
                _locate(ex, self)
                raise
            self._warn_deadlock()
        meta = {"version": version("vz"), "seed": self.seed, "until": until, "warmup": float(warmup),
                "replications": replications, "graph": self.graph()}
        return RunResult(self._rec.table(meta))


def _locate(ex, model):
    """Note on `ex` which block (or pool) it came from and when. SimPy re-raises a copy of a process's
    exception, so the original traceback is on __cause__; the innermost frame whose `self` is (or
    has a .block that is) a Block or pool names the place. Costs nothing until something fails."""
    from vz.core.block import Block
    where = element = None
    for e in (ex, ex.__cause__):
        tb = getattr(e, "__traceback__", None)
        while tb is not None:
            frame = tb.tb_frame
            obj = frame.f_locals.get("self")
            obj = obj if isinstance(obj, (Block, ResourcePool)) else getattr(obj, "block", None)
            if isinstance(obj, (Block, ResourcePool)):
                where, element = obj, None
            elif frame.f_globals.get("__name__") not in ("vz.core.agent", "vz.core.statechart"):  # user code
                code = frame.f_code
                first = frame.f_locals.get(code.co_varnames[0]) if code.co_argcount else None
                if isinstance(first, (Agent, Main)):
                    where, element = first, code.co_name
            tb = tb.tb_next
    marked = getattr(ex, "_vz_where", None) or getattr(ex.__cause__, "_vz_where", None)
    if marked is not None and (where is None or (where is marked[0] and element.startswith("<"))):
        where, element = marked  # a lambda action names its element by the mark
    if isinstance(where, (Agent, Main)):
        owner = "main" if isinstance(where, Main) else f"agent type {type(where).__name__!r} ({where!r})"
        place = f"{owner}, {element}" if element.startswith(("event ", "on_", "a call", "statechart ")) \
            or element.startswith("<") \
            else f"{owner}, function {element!r}"
    else:
        place = f"block {where.id!r}" if isinstance(where, Block) else f"pool {where.id!r}" if where else "the model"
    ex.add_note(f"vz: raised in {place} at t={model.env.now} (replication {model.rep})")


class RunResult:
    def __init__(self, table):
        self.trace = table

    @property
    def meta(self) -> dict:
        return trace.meta(self.trace)

    @cached_property
    def stats(self) -> dict:
        from vz.stats import summarize
        return summarize(self.trace)

    def write(self, path) -> None:
        trace.write(self.trace, path)
