# vz Core Kernel Implementation Plan (Plan 1 of 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A headless SimPy-based simulation kernel: model, ports with blocking handshake, trace, Source/Queue/Delay/SelectOutput/Sink, trace invariants, trace-derived stats, analytical validation, and a `vz run` CLI.

**Architecture:** Blocks own ports. Every movement between blocks goes through `vz/core/ports.py` (offer, transfer, drain, withdraw), which is the only code that records `exit`/`enter`/`block`/`unblock`/`drop`. A `Model` runs N replications, each on a fresh `simpy.Environment` and a seeded `random.Random`, and writes one Arrow table with a JSON header in the schema metadata. Stats and invariants read only that table.

**Tech Stack:** Python 3.12 (pinned via uv), simpy, pyarrow, rich, pytest, hypothesis (installed now, used in Plan 3).

**Spec:** `docs/superpowers/specs/2026-11-30-vz-core-design.md`

**Plan split:** Plan 1 (this): kernel. Plan 2: resources (ResourcePool, Seize, Release, Service, schedules, failures, preemption) plus Batch/Unbatch, Split/Combine, Hold, Wait, Custom, reroute policy, `remove()`, `on_at_head`/`on_blocked` hooks, named routing policies. Plan 3: `vz validate`, `vz report`, `vz trace`, JSONL, Ciw oracle tests, hypothesis property tests.

## Global Constraints

- Python pinned to 3.12 (`uv python pin 3.12`); `requires-python = ">=3.12"`.
- Runtime deps: `simpy>=4.1`, `pyarrow>=15`, `rich>=13`. Dev deps: `pytest>=8`, `hypothesis>=6`. No others.
- All entity movement and resource state changes go through `vz/core/ports.py`. No block calls `model.record("exit"|"enter"|"block"|"unblock"|"drop", ...)` itself.
- Every policy accepts a built-in name or a callable.
- Stats are computed only from the trace.
- Same model + same seed gives a byte-identical trace.
- Never use em dashes or en dashes in code, comments, docs, or commit messages.
- Commit messages: no `Co-Authored-By` trailer, no AI attribution.
- Intentional shortcuts get a `ponytail:` comment naming the ceiling and upgrade path.
- Run everything with `uv run ...` from the repo root `/Users/harshitsinghbhandari/Downloads/main-quests/vz`.
- Statistical tests use fixed seeds. If an analytical test fails, do NOT tune the seed to make it pass: rerun with two other seeds; if theory is outside the CI for all three, it is a bug.

## File Map

| File | Responsibility |
|---|---|
| `pyproject.toml`, `.python-version` | project, deps, pytest config, `vz` script |
| `src/vz/__init__.py` | public exports |
| `src/vz/dist.py` | distributions, `as_sampler` (number, Dist, or callable to sampler) |
| `src/vz/core/errors.py` | `SimError` |
| `src/vz/core/trace.py` | schema, kinds, `Recorder`, `meta`, `read`, `write`, `rows`, `dumps` |
| `src/vz/core/entity.py` | `Entity`, `traced` |
| `src/vz/core/ports.py` | `InPort`, `OutPort`, `offer`, `transfer`, `drain`, `withdraw` |
| `src/vz/core/block.py` | `Block` base class |
| `src/vz/core/model.py` | `Model`, `RunResult` |
| `src/vz/blocks/basic.py` | `Source`, `Sink`, `Delay` |
| `src/vz/blocks/queue.py` | `Queue` |
| `src/vz/blocks/routing.py` | `SelectOutput` |
| `src/vz/blocks/__init__.py` | block exports |
| `src/vz/invariants.py` | `check(table)`, `InvariantError` |
| `src/vz/stats.py` | `per_rep`, `summarize`, `Estimate`, `estimate`, `t_quantile`, `levels` |
| `src/vz/cli.py` | `vz run`, `sparkline`, `load_model` |
| `examples/mm1.py` | example model |
| `tests/helpers.py` | `events`, `kinds`, `golden_model` |
| `tests/conftest.py` | autouse invariant check on every `Model.run` |

---

### Task 1: Scaffold and distributions

**Files:**
- Create: `pyproject.toml`, `.python-version` (via uv), `src/vz/__init__.py`, `src/vz/core/__init__.py`, `src/vz/dist.py`
- Test: `tests/unit/test_dist.py`

**Interfaces:**
- Produces: `vz.dist.Dist` with `.sample(rng: random.Random) -> float`; constructors `const, expo(mean), uniform(a, b), tri(low, mode, high), normal(mu, sigma), lognormal(mu, sigma), erlang(k, mean), gamma(shape, scale), weibull(scale, shape), empirical(values)`; `as_sampler(spec) -> Callable[[model, entity], float]` where `model` has `.rng` and `.now`.

- [ ] **Step 1: Create the project files**

`pyproject.toml`:
```toml
[project]
name = "vz"
version = "0.0.1"
description = "Simulation platform on SimPy"
requires-python = ">=3.12"
dependencies = ["simpy>=4.1", "pyarrow>=15", "rich>=13"]

[project.scripts]
vz = "vz.cli:main"

[dependency-groups]
dev = ["pytest>=8", "hypothesis>=6"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/vz"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["tests"]
```

`src/vz/__init__.py`:
```python
from vz import dist

__all__ = ["dist"]
```

`src/vz/core/__init__.py`: empty file.

Run:
```bash
uv python pin 3.12 && uv sync
```
Expected: creates `.python-version` and `.venv`, installs simpy, pyarrow, rich, pytest, hypothesis.

- [ ] **Step 2: Write the failing test**

`tests/unit/test_dist.py`:
```python
import random
from types import SimpleNamespace

import pytest

from vz import dist


def test_same_seed_same_samples():
    d = dist.expo(2.0)
    a = [d.sample(random.Random(7)) for _ in range(3)]
    b = [d.sample(random.Random(7)) for _ in range(3)]
    assert a == b


def test_expo_mean():
    rng = random.Random(0)
    d = dist.expo(2.0)
    xs = [d.sample(rng) for _ in range(200_000)]
    assert sum(xs) / len(xs) == pytest.approx(2.0, rel=0.01)


def test_tri_bounds_and_mean():
    rng = random.Random(0)
    d = dist.tri(1, 2, 6)
    xs = [d.sample(rng) for _ in range(100_000)]
    assert min(xs) >= 1 and max(xs) <= 6
    assert sum(xs) / len(xs) == pytest.approx(3.0, rel=0.01)


def test_repr_is_stable():
    assert repr(dist.expo(2.0)) == "expo(2.0)"
    assert repr(dist.tri(1, 2, 6)) == "tri(1, 2, 6)"


def test_as_sampler_variants():
    model = SimpleNamespace(rng=random.Random(0), now=5.0)
    assert dist.as_sampler(3)(model, None) == 3.0
    assert dist.as_sampler(dist.const(4.0))(model, None) == 4.0
    seen = []
    f = dist.as_sampler(lambda e, t: seen.append((e, t)) or 1.5)
    assert f(model, "E") == 1.5
    assert seen == [("E", 5.0)]


def test_as_sampler_rejects_garbage():
    with pytest.raises(TypeError):
        dist.as_sampler("fast")
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_dist.py -v`
Expected: FAIL with `ImportError` / `AttributeError` (no `vz.dist`).

- [ ] **Step 4: Write the implementation**

`src/vz/dist.py`:
```python
"""Distributions. A Dist samples with an explicit rng so runs are reproducible."""
import numbers


class Dist:
    def __init__(self, name, fn, *args):
        self.name, self.fn, self.args = name, fn, args

    def sample(self, rng) -> float:
        return self.fn(rng, *self.args)

    def __repr__(self):
        return f"{self.name}({', '.join(map(repr, self.args))})"


def const(v):
    return Dist("const", lambda rng, v: v, v)


def expo(mean):
    return Dist("expo", lambda rng, m: rng.expovariate(1.0 / m), mean)


def uniform(a, b):
    return Dist("uniform", lambda rng, a, b: rng.uniform(a, b), a, b)


def tri(low, mode, high):
    # random.triangular takes (low, high, mode)
    return Dist("tri", lambda rng, lo, mo, hi: rng.triangular(lo, hi, mo), low, mode, high)


def normal(mu, sigma):
    return Dist("normal", lambda rng, m, s: rng.gauss(m, s), mu, sigma)


def lognormal(mu, sigma):
    return Dist("lognormal", lambda rng, m, s: rng.lognormvariate(m, s), mu, sigma)


def erlang(k, mean):
    return Dist("erlang", lambda rng, k, m: rng.gammavariate(k, m / k), k, mean)


def gamma(shape, scale):
    return Dist("gamma", lambda rng, a, b: rng.gammavariate(a, b), shape, scale)


def weibull(scale, shape):
    return Dist("weibull", lambda rng, a, b: rng.weibullvariate(a, b), scale, shape)


def empirical(values):
    return Dist("empirical", lambda rng, vs: rng.choice(vs), tuple(values))


def as_sampler(spec):
    """number | Dist | callable(entity, t) -> sampler(model, entity) -> float."""
    if isinstance(spec, numbers.Real):
        v = float(spec)
        return lambda model, entity: v
    if isinstance(spec, Dist):
        return lambda model, entity: spec.sample(model.rng)
    if callable(spec):
        return lambda model, entity: spec(entity, model.now)
    raise TypeError(f"expected a number, Dist, or callable(entity, t), got {spec!r}")
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_dist.py -v`
Expected: 6 passed.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml .python-version uv.lock src tests
git commit -m "feat: project scaffold and distributions"
```

---

### Task 2: Trace, entities, model shell

**Files:**
- Create: `src/vz/core/errors.py`, `src/vz/core/trace.py`, `src/vz/core/entity.py`, `src/vz/core/ports.py` (port classes only in this task), `src/vz/core/model.py`
- Modify: `src/vz/__init__.py`
- Test: `tests/unit/test_trace_model.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `vz.core.errors.SimError(Exception)`
  - `vz.core.trace`: `KINDS: frozenset[str]`, `SCHEMA: pa.Schema` (cols `rep, seq, t, kind, entity, block, port, resource, unit, data`), `dumps(obj) -> str`, `Recorder().add(rep, seq, t, kind, entity, block, port, resource, unit, data)`, `Recorder().table(meta: dict) -> pa.Table`, `meta(table) -> dict`, `write(table, path)`, `read(path) -> pa.Table`, `rows(table) -> Iterator[tuple]` (schema order).
  - `vz.core.entity`: `Entity(**attrs)` with `.id`, `.block`, `.created_at`, `.traced_values() -> dict`; descriptor `traced(default)`.
  - `vz.core.ports`: `InPort(block, name)` with `.waiting: deque`; `OutPort(block, name)` with `.target`.
  - `vz.core.model`: `Model(seed=0)` with `.add(block)`, `.connect(out, inp)`, `.now`, `.rng`, `.env`, `.record(kind, entity=None, block=None, port=None, resource=None, unit=None, data=None)`, `.emit(data, entity=None, block=None)`, `.new_entity(factory, block)`, `.graph() -> dict`, `.run(until, replications=1, warmup=0.0) -> RunResult`. `RunResult` with `.trace`, `.meta`, `.stats` (Task 7), `.write(path)`.
  - Trace header (meta) keys: `version, seed, until, warmup, replications, graph` where `graph = {"blocks": [{"id", "type", **params}], "connections": [{"from", "out", "to", "in"}]}`.

- [ ] **Step 1: Write the failing test**

`tests/unit/test_trace_model.py`:
```python
import pytest

from vz import Model
from vz.core import trace


def stable_fn():
    pass


def test_recorder_rejects_unknown_kind():
    rec = trace.Recorder()
    with pytest.raises(ValueError):
        rec.add(0, 0, 0.0, "teleport", 1, "a", None, None, None, None)


def test_table_and_parquet_roundtrip_keep_metadata(tmp_path):
    rec = trace.Recorder()
    rec.add(0, 0, 1.5, "create", 7, "src", None, None, None, {"x": 1})
    table = rec.table({"until": 10, "hello": "world"})
    assert table.schema.names == ["rep", "seq", "t", "kind", "entity", "block", "port", "resource", "unit", "data"]
    path = tmp_path / "t.parquet"
    trace.write(table, path)
    back = trace.read(path)
    assert trace.meta(back) == {"until": 10, "hello": "world"}
    assert list(trace.rows(back)) == [(0, 0, 1.5, "create", 7, "src", None, None, None, '{"x": 1}')]


def test_dumps_names_callables_stably():
    assert trace.dumps({"f": stable_fn}) == '{"f": "test_trace_model.stable_fn"}'


def test_empty_model_runs():
    r = Model(seed=3).run(until=10, replications=2)
    assert r.trace.num_rows == 0
    m = r.meta
    assert (m["seed"], m["until"], m["replications"], m["warmup"]) == (3, 10, 2, 0.0)
    assert m["graph"] == {"blocks": [], "connections": []}


def test_run_validates_arguments():
    with pytest.raises(ValueError):
        Model().run(until=10, warmup=10)
    with pytest.raises(ValueError):
        Model().run(until=10, replications=0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_trace_model.py -v`
Expected: FAIL with `ImportError: cannot import name 'Model'`.

- [ ] **Step 3: Write the implementation**

`src/vz/core/errors.py`:
```python
class SimError(Exception):
    """A model is invalid or did something impossible at run time."""
```

`src/vz/core/trace.py`:
```python
"""Trace: one row per event. The only record of what happened in a run."""
import json

import pyarrow as pa
import pyarrow.parquet as pq

KINDS = frozenset({
    "create", "enter", "exit", "block", "unblock", "seize", "release", "preempt",
    "fail", "repair", "drop", "destroy", "attr", "custom",
})

SCHEMA = pa.schema([
    ("rep", pa.int32()),
    ("seq", pa.int64()),
    ("t", pa.float64()),
    ("kind", pa.string()),
    ("entity", pa.int64()),
    ("block", pa.string()),
    ("port", pa.string()),
    ("resource", pa.string()),
    ("unit", pa.int64()),
    ("data", pa.string()),
])


def _jsonable(o):
    # Callables and classes become "module.qualname" so headers stay identical across runs.
    if callable(o):
        return f"{getattr(o, '__module__', '?')}.{getattr(o, '__qualname__', type(o).__name__)}"
    return repr(o)


def dumps(obj) -> str:
    """Stable JSON: sorted keys; non-JSON values become a name or repr."""
    return json.dumps(obj, sort_keys=True, default=_jsonable)


class Recorder:
    def __init__(self):
        self.rows = []

    def add(self, rep, seq, t, kind, entity, block, port, resource, unit, data):
        if kind not in KINDS:
            raise ValueError(f"unknown trace kind {kind!r}")
        self.rows.append((rep, seq, t, kind, entity, block, port, resource, unit,
                          None if data is None else dumps(data)))

    def table(self, meta: dict) -> pa.Table:
        cols = list(zip(*self.rows)) if self.rows else [()] * len(SCHEMA)
        arrays = [pa.array(list(c), type=f.type) for c, f in zip(cols, SCHEMA)]
        return pa.Table.from_arrays(arrays, schema=SCHEMA.with_metadata({"vz": dumps(meta)}))


def meta(table: pa.Table) -> dict:
    return json.loads(table.schema.metadata[b"vz"])


def write(table: pa.Table, path) -> None:
    pq.write_table(table, path)


def read(path) -> pa.Table:
    return pq.read_table(path)


def rows(table: pa.Table):
    """Rows as tuples in schema order."""
    return zip(*(table.column(n).to_pylist() for n in SCHEMA.names))
```

`src/vz/core/entity.py`:
```python
"""Entities: arbitrary Python objects that flow through blocks."""


class traced:
    """Entity field whose changes are recorded as `attr` trace events.

        class Patient(Entity):
            acuity = traced(1)
    """

    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        return obj.__dict__.get(self.name, self.default)

    def __set__(self, obj, value):
        obj.__dict__[self.name] = value
        model = obj.__dict__.get("_model")
        if model is not None:
            model.record("attr", obj, obj.block, data={self.name: value})


class Entity:
    def __init__(self, **attrs):
        self.id = None
        self.block = None
        self.created_at = None
        for k, v in attrs.items():
            setattr(self, k, v)

    def traced_values(self) -> dict:
        names = {n for c in type(self).__mro__ for n, v in vars(c).items() if isinstance(v, traced)}
        return {n: getattr(self, n) for n in sorted(names)}

    def __repr__(self):
        return f"{type(self).__name__}#{self.id}"
```

`src/vz/core/ports.py` (port classes only; the handshake functions arrive in Task 3):
```python
"""Ports and the offer/accept handshake. The ONLY place entities move between blocks."""
from collections import deque


class InPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.waiting = deque()  # (entity, src OutPort, event): offers blocked on this port


class OutPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.target = None  # ponytail: one InPort per OutPort; fan-out goes through SelectOutput
```

`src/vz/core/model.py`:
```python
"""Model: holds blocks and connections, runs replications, produces a trace."""
import random
from functools import cached_property
from importlib.metadata import version

import simpy

from vz.core import trace
from vz.core.entity import Entity
from vz.core.errors import SimError
from vz.core.ports import InPort, OutPort


class Model:
    def __init__(self, seed=0):
        self.seed = seed
        self.blocks = {}
        self.env = None
        self.rng = None
        self.rep = 0

    def add(self, block):
        if block.id in self.blocks:
            raise ValueError(f"duplicate block id {block.id!r}")
        if block.model is not None:
            raise ValueError(f"block {block.id!r} already belongs to a model")
        block.model = self
        self.blocks[block.id] = block
        return block

    def connect(self, out, inp):
        if not isinstance(out, OutPort) or not isinstance(inp, InPort):
            raise TypeError("connect(out_port, in_port)")
        for p in (out, inp):
            if self.blocks.get(p.block.id) is not p.block:
                raise ValueError(f"block {p.block.id!r} was not added to this model")
        if out.target is not None:
            raise ValueError(f"{out.block.id}.{out.name} is already connected")
        out.target = inp

    @property
    def now(self):
        return self.env.now

    def record(self, kind, entity=None, block=None, port=None, resource=None, unit=None, data=None):
        self._seq += 1
        self._rec.add(self.rep, self._seq, self.env.now, kind,
                      None if entity is None else entity.id,
                      None if block is None else block.id,
                      None if port is None else port.name,
                      resource, unit, data)

    def emit(self, data, entity=None, block=None):
        """Record a user-defined event (kind='custom')."""
        if block is None and entity is not None:
            block = entity.block
        self.record("custom", entity, block, data=data)

    def new_entity(self, factory, block):
        e = factory()
        if not isinstance(e, Entity):
            raise SimError(f"{block.id}: entity factory returned {type(e).__name__}, not an Entity")
        e.id = self._next_id
        self._next_id += 1
        e.block = block
        e.created_at = self.env.now
        e._model = self
        return e

    def graph(self) -> dict:
        return {
            "blocks": [{"id": b.id, "type": type(b).__name__, **b.params()} for b in self.blocks.values()],
            "connections": [
                {"from": b.id, "out": p.name, "to": p.target.block.id, "in": p.target.name}
                for b in self.blocks.values() for p in b.outputs
            ],
        }

    def _elaborate(self):
        for b in self.blocks.values():
            for p in b.outputs:
                if p.target is None:
                    raise SimError(f"{b.id}.{p.name} is not connected")

    def run(self, until, replications=1, warmup=0.0) -> "RunResult":
        if not 0 <= warmup < until:
            raise ValueError("need 0 <= warmup < until")
        if replications < 1:
            raise ValueError("replications must be >= 1")
        self._elaborate()
        self._rec = trace.Recorder()
        for rep in range(replications):
            self.rep = rep
            self.env = simpy.Environment()
            self.rng = random.Random(f"{self.seed}:{rep}")
            self._seq = -1
            self._next_id = 0
            for b in self.blocks.values():
                b._setup()
            for b in self.blocks.values():
                b._start()
            self.env.run(until=until)
        meta = {"version": version("vz"), "seed": self.seed, "until": until, "warmup": float(warmup),
                "replications": replications, "graph": self.graph()}
        return RunResult(self._rec.table(meta))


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
```

`src/vz/__init__.py`:
```python
from vz import dist
from vz.core.entity import Entity, traced
from vz.core.errors import SimError
from vz.core.model import Model, RunResult

__all__ = ["Entity", "Model", "RunResult", "SimError", "dist", "traced"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -v`
Expected: all pass (11 tests).

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "feat: trace recorder, entities, model shell"
```

---

### Task 3: Port handshake, Block base, Source, Sink, Delay

**Files:**
- Modify: `src/vz/core/ports.py` (add `send`, `offer`, `transfer`, `drain`, `withdraw`)
- Create: `src/vz/core/block.py`, `src/vz/blocks/__init__.py`, `src/vz/blocks/basic.py`, `tests/helpers.py`
- Test: `tests/unit/test_flow.py`, `tests/golden/test_golden_blocking.py`

**Interfaces:**
- Consumes: Task 2 `Model`, `InPort`, `OutPort`, `Entity`, `SimError`; Task 1 `as_sampler`.
- Produces:
  - `OutPort.send(entity) -> simpy.Event` (value `True` accepted, `False` dropped).
  - `ports.offer(entity, src)`, `ports.transfer(entity, src, dst)`, `ports.drain(block)`, `ports.withdraw(entity, src) -> bool`.
  - `Block(id, *, capacity=inf, on_full="block", on_enter=None, on_exit=None)` with `.contents`, `.inputs`, `.outputs`, `._in(name)`, `._out(name)`, `.env`, `.now`, `.can_accept(entity)`, `.full_policy(entity)`, `.params()`, `._setup()`, `._start()`, `._entered(entity, port)`, `._remove(entity)`, `._space_freed()`. Hooks are `callable(entity, block)`. `on_full` is `"block" | "drop" | callable(entity, block) -> "block" | "drop"`.
  - `Source(id, interarrival, *, entity=Entity, limit=None, **block_kw)` with `.out`; `Sink(id, **kw)` with `.inp`; `Delay(id, delay, **kw)` with `.inp`, `.out`.
  - Trace data for `create`: `{"type": cls_name, "attrs": traced_values}`; `block`/`unblock`: `{"to": dst_id}` (+ `"withdrawn": True` on withdraw); `drop`: `{"from": src_id}`.
  - `tests/helpers.py`: `events(result, cols=COLS, rep=0) -> list[tuple]`, `kinds(result) -> list[str]`, `golden_model(**delay_kw) -> Model`.

- [ ] **Step 1: Write the test helpers**

`tests/helpers.py`:
```python
import pyarrow.compute as pc

from vz import Model
from vz.blocks import Delay, Sink, Source

COLS = ("seq", "t", "kind", "entity", "block", "port")


def events(result, cols=COLS, rep=0):
    tbl = result.trace
    rows = tbl.filter(pc.equal(tbl["rep"], rep)).select(list(cols)).to_pylist()
    return [tuple(r[c] for c in cols) for r in rows]


def kinds(result, rep=0):
    return [k for (k,) in events(result, ("kind",), rep)]


def golden_model(**delay_kw):
    """Source every 1.0 (3 entities) -> Delay 2.5, capacity 1 -> Sink."""
    m = Model(seed=0)
    src = m.add(Source("src", 1.0, limit=3))
    d = m.add(Delay("d", 2.5, capacity=1, **delay_kw))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    return m
```

- [ ] **Step 2: Write the failing tests**

`tests/golden/test_golden_blocking.py` (hand-computed: the source pauses while blocked, so entity 2 is created at 4.5, not 3.0):
```python
from helpers import events, golden_model

EXPECTED = [
    (0, 1.0, "create", 0, "src", None),
    (1, 1.0, "exit", 0, "src", "out"),
    (2, 1.0, "enter", 0, "d", "inp"),
    (3, 2.0, "create", 1, "src", None),
    (4, 2.0, "block", 1, "src", "out"),
    (5, 3.5, "exit", 0, "d", "out"),
    (6, 3.5, "enter", 0, "sink", "inp"),
    (7, 3.5, "destroy", 0, "sink", None),
    (8, 3.5, "unblock", 1, "src", "out"),
    (9, 3.5, "exit", 1, "src", "out"),
    (10, 3.5, "enter", 1, "d", "inp"),
    (11, 4.5, "create", 2, "src", None),
    (12, 4.5, "block", 2, "src", "out"),
    (13, 6.0, "exit", 1, "d", "out"),
    (14, 6.0, "enter", 1, "sink", "inp"),
    (15, 6.0, "destroy", 1, "sink", None),
    (16, 6.0, "unblock", 2, "src", "out"),
    (17, 6.0, "exit", 2, "src", "out"),
    (18, 6.0, "enter", 2, "d", "inp"),
    (19, 8.5, "exit", 2, "d", "out"),
    (20, 8.5, "enter", 2, "sink", "inp"),
    (21, 8.5, "destroy", 2, "sink", None),
]


def test_blocking_golden_trace():
    assert events(golden_model().run(until=10)) == EXPECTED
```

`tests/unit/test_flow.py`:
```python
import json

import pytest

from helpers import events, golden_model, kinds
from vz import Entity, Model, SimError, traced
from vz.blocks import Delay, Sink, Source


def source_sink(**src_kw):
    m = Model()
    src = m.add(Source("src", 1.0, limit=2, **src_kw))
    k = m.add(Sink("sink"))
    m.connect(src.out, k.inp)
    return m


def test_source_to_sink():
    assert events(source_sink().run(until=10)) == [
        (0, 1.0, "create", 0, "src", None),
        (1, 1.0, "exit", 0, "src", "out"),
        (2, 1.0, "enter", 0, "sink", "inp"),
        (3, 1.0, "destroy", 0, "sink", None),
        (4, 2.0, "create", 1, "src", None),
        (5, 2.0, "exit", 1, "src", "out"),
        (6, 2.0, "enter", 1, "sink", "inp"),
        (7, 2.0, "destroy", 1, "sink", None),
    ]


class Part(Entity):
    color = traced("red")


def test_traced_attr_and_hooks():
    m = Model()
    src = m.add(Source("src", 1.0, limit=1, entity=Part))
    paint = m.add(Delay("paint", 1.0, on_enter=lambda e, b: setattr(e, "color", "blue")))
    k = m.add(Sink("sink"))
    m.connect(src.out, paint.inp)
    m.connect(paint.out, k.inp)
    rows = events(m.run(until=10), ("kind", "block", "data"))
    assert rows[0] == ("create", "src", json.dumps({"attrs": {"color": "red"}, "type": "Part"}, sort_keys=True))
    assert ("attr", "paint", '{"color": "blue"}') in rows


def test_drop_when_full():
    r = golden_model(on_full="drop").run(until=10)
    ks = kinds(r)
    assert ks.count("drop") == 2 and ks.count("destroy") == 1 and "block" not in ks


def test_on_full_callable_decides_per_entity():
    r = golden_model(on_full=lambda e, b: "drop" if e.id % 2 else "block").run(until=10)
    ks = kinds(r)
    assert (ks.count("drop"), ks.count("block"), ks.count("destroy")) == (1, 1, 2)


def test_unconnected_port_is_an_error():
    m = Model()
    m.add(Source("src", 1.0))
    with pytest.raises(SimError, match="src.out is not connected"):
        m.run(until=1)


def test_connect_errors():
    m = Model()
    src = m.add(Source("src", 1.0))
    k = m.add(Sink("sink"))
    stray = Sink("stray")
    with pytest.raises(TypeError):
        m.connect(k.inp, src.out)
    with pytest.raises(ValueError):
        m.connect(src.out, stray.inp)
    m.connect(src.out, k.inp)
    with pytest.raises(ValueError):
        m.connect(src.out, k.inp)
    with pytest.raises(ValueError):
        m.add(Sink("sink"))


def test_factory_must_return_entity():
    m = source_sink(entity=lambda: "not an entity")
    with pytest.raises(SimError, match="not an Entity"):
        m.run(until=5)


def test_bad_block_arguments():
    with pytest.raises(ValueError):
        Sink("")
    with pytest.raises(ValueError):
        Delay("d", 1.0, capacity=0)
    with pytest.raises(ValueError):
        Delay("d", 1.0, on_full="explode")
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `uv run pytest tests/unit/test_flow.py tests/golden -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vz.blocks'`.

- [ ] **Step 4: Write the handshake in `src/vz/core/ports.py`**

Replace the file with:
```python
"""Ports and the offer/accept handshake. The ONLY place entities move between blocks."""
from collections import deque


class InPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.waiting = deque()  # (entity, src OutPort, event): offers blocked on this port


class OutPort:
    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.target = None  # ponytail: one InPort per OutPort; fan-out goes through SelectOutput

    def send(self, entity):
        """Offer `entity` downstream. The returned event fires once it has left this block
        (value True if accepted, False if dropped)."""
        return offer(entity, self)


def offer(entity, src):
    sblock, dst = src.block, src.target
    dblock, model = dst.block, sblock.model
    ev = model.env.event()
    if not dst.waiting and dblock.can_accept(entity):
        transfer(entity, src, dst)
        return ev.succeed(True)
    if dblock.full_policy(entity) == "drop":
        model.record("exit", entity, sblock, src)
        sblock._remove(entity)
        entity.block = None
        model.record("drop", entity, dblock, dst, data={"from": sblock.id})
        if sblock.on_exit:
            sblock.on_exit(entity, sblock)
        sblock._space_freed()
        return ev.succeed(False)
    model.record("block", entity, sblock, src, data={"to": dblock.id})
    dst.waiting.append((entity, src, ev))
    return ev


def transfer(entity, src, dst):
    """Move entity across a connection. Records exit then enter back to back; hooks run after."""
    sblock, dblock, model = src.block, dst.block, src.block.model
    model.record("exit", entity, sblock, src)
    sblock._remove(entity)
    dblock.contents.append(entity)
    entity.block = dblock
    model.record("enter", entity, dblock, dst)
    if sblock.on_exit:
        sblock.on_exit(entity, sblock)
    if dblock.on_enter:
        dblock.on_enter(entity, dblock)
    dblock._entered(entity, dst)
    sblock._space_freed()


def drain(block):
    """`block` may have room: accept blocked offers, oldest first, port by port."""
    for inp in block.inputs:
        while inp.waiting:
            entity, src, ev = inp.waiting[0]
            if not block.can_accept(entity):
                break
            inp.waiting.popleft()
            block.model.record("unblock", entity, src.block, src, data={"to": block.id})
            transfer(entity, src, inp)
            ev.succeed(True)


def withdraw(entity, src):
    """Cancel a blocked offer. Returns False if it was already accepted."""
    waiting = src.target.waiting
    for i, (e, s, _) in enumerate(waiting):
        if e is entity and s is src:
            del waiting[i]
            src.block.model.record("unblock", entity, src.block, src,
                                   data={"to": src.target.block.id, "withdrawn": True})
            return True
    return False
```

- [ ] **Step 5: Write `src/vz/core/block.py`**

```python
"""Block base class. Subclass it for new behavior; movement still goes through ports."""
import math

from vz.core.errors import SimError
from vz.core.ports import InPort, OutPort, drain

ON_FULL = ("block", "drop")


class Block:
    def __init__(self, id, *, capacity=math.inf, on_full="block", on_enter=None, on_exit=None):
        if not isinstance(id, str) or not id:
            raise ValueError("block id must be a non-empty string")
        if not capacity >= 1:  # also rejects NaN
            raise ValueError(f"{id}: capacity must be >= 1")
        if not callable(on_full) and on_full not in ON_FULL:
            raise ValueError(f"{id}: on_full must be one of {ON_FULL} or a callable")
        self.id = id
        self.capacity = capacity
        self.on_full = on_full
        self.on_enter = on_enter
        self.on_exit = on_exit
        self.model = None
        self.contents = []
        self.inputs = []
        self.outputs = []

    def _in(self, name):
        p = InPort(self, name)
        self.inputs.append(p)
        return p

    def _out(self, name):
        p = OutPort(self, name)
        self.outputs.append(p)
        return p

    @property
    def env(self):
        return self.model.env

    @property
    def now(self):
        return self.model.env.now

    # Policies. Override in a subclass for per-entity logic.
    def can_accept(self, entity) -> bool:
        return len(self.contents) < self.capacity

    def full_policy(self, entity) -> str:
        p = self.on_full(entity, self) if callable(self.on_full) else self.on_full
        if p not in ON_FULL:
            raise SimError(f"{self.id}: on_full returned {p!r}, expected one of {ON_FULL}")
        return p

    def params(self) -> dict:
        """Parameters written to the trace header. Subclasses extend."""
        return {"capacity": None if self.capacity == math.inf else self.capacity, "on_full": self.on_full}

    # Lifecycle.
    def _setup(self):
        """Reset runtime state before each replication."""
        self.contents = []
        for p in self.inputs:
            p.waiting.clear()

    def _start(self):
        """Start processes at t=0."""

    def _entered(self, entity, port):
        """An entity just entered through `port`."""

    def _remove(self, entity):
        self.contents.remove(entity)

    def _space_freed(self):
        drain(self)
```

- [ ] **Step 6: Write `src/vz/blocks/basic.py` and `src/vz/blocks/__init__.py`**

`src/vz/blocks/basic.py`:
```python
"""Source, Sink, Delay."""
from vz.core.block import Block
from vz.core.entity import Entity
from vz.dist import as_sampler


class Source(Block):
    """Creates entities. `interarrival`: number, Dist, or callable(None, t).
    While downstream blocks, the source holds the entity and arrivals pause."""

    def __init__(self, id, interarrival, *, entity=Entity, limit=None, **kw):
        super().__init__(id, **kw)
        self.interarrival = interarrival
        self._ia = as_sampler(interarrival)
        self.entity = entity
        self.limit = limit
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "interarrival": self.interarrival, "entity": self.entity, "limit": self.limit}

    def _start(self):
        self.env.process(self._run())

    def _run(self):
        n = 0
        while self.limit is None or n < self.limit:
            yield self.env.timeout(self._ia(self.model, None))
            e = self.model.new_entity(self.entity, self)
            self.contents.append(e)
            self.model.record("create", e, self, data={"type": type(e).__name__, "attrs": e.traced_values()})
            n += 1
            yield self.out.send(e)


class Sink(Block):
    """Destroys entities."""

    def __init__(self, id, **kw):
        super().__init__(id, **kw)
        self.inp = self._in("inp")

    def _entered(self, entity, port):
        self.model.record("destroy", entity, self)
        self.contents.remove(entity)
        entity.block = None


class Delay(Block):
    """Holds each entity for `delay` (number, Dist, or callable(entity, t)), then sends it on."""

    def __init__(self, id, delay, **kw):
        super().__init__(id, **kw)
        self.delay = delay
        self._d = as_sampler(delay)
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "delay": self.delay}

    def _entered(self, entity, port):
        self.env.process(self._hold(entity))

    def _hold(self, entity):
        yield self.env.timeout(self._d(self.model, entity))
        yield self.out.send(entity)
```

`src/vz/blocks/__init__.py`:
```python
from vz.blocks.basic import Delay, Sink, Source

__all__ = ["Delay", "Sink", "Source"]
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `uv run pytest -v`
Expected: all pass. If the golden trace differs, the handshake order is wrong: fix the code, never the expected list (it is hand-computed from the spec semantics).

- [ ] **Step 8: Commit**

```bash
git add src tests
git commit -m "feat: port handshake with blocking and drop, Source, Sink, Delay"
```

---

### Task 4: Queue

**Files:**
- Create: `src/vz/blocks/queue.py`
- Modify: `src/vz/blocks/__init__.py`
- Test: `tests/unit/test_queue.py`

**Interfaces:**
- Consumes: `Block`, `ports.withdraw`, `SimError`.
- Produces: `Queue(id, *, discipline="fifo", **block_kw)` with `.inp`, `.out`. `discipline`: `"fifo" | "lifo" | "priority" | "random" | callable(entities: list, queue) -> entity`. `"priority"` picks highest `getattr(e, "priority", 0)`, FIFO on ties. A blocked head offer is withdrawn and re-picked whenever a new arrival changes the pick.

- [ ] **Step 1: Write the failing test**

`tests/unit/test_queue.py`:
```python
import itertools

import pytest

from helpers import events, kinds
from vz import Entity, Model, SimError
from vz.blocks import Delay, Queue, Sink, Source


def line(discipline="fifo", n=3, entity=Entity, **qkw):
    """Source every 1.0 -> Queue -> Delay 10 (one at a time) -> Sink."""
    m = Model(seed=1)
    src = m.add(Source("src", 1.0, limit=n, entity=entity))
    q = m.add(Queue("q", discipline=discipline, **qkw))
    d = m.add(Delay("d", 10.0, capacity=1))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, d.inp)
    m.connect(d.out, k.inp)
    return m


def served_order(result):
    return [e for (k, e) in events(result, ("kind", "entity")) if k == "destroy"]


def test_fifo():
    assert served_order(line("fifo").run(until=100)) == [0, 1, 2]


def test_lifo_withdraws_blocked_head():
    r = line("lifo").run(until=100)
    assert served_order(r) == [0, 2, 1]
    assert ("unblock", 1, '{"to": "d", "withdrawn": true}') in events(r, ("kind", "entity", "data"))


def test_priority():
    prios = iter([1, 1, 5])
    r = line("priority", entity=lambda: Entity(priority=next(prios))).run(until=100)
    assert served_order(r) == [0, 2, 1]


def test_callable_discipline():
    r = line(lambda es, q: max(es, key=lambda e: e.id)).run(until=100)
    assert served_order(r) == [0, 2, 1]


def test_random_discipline_serves_everyone():
    assert sorted(served_order(line("random", n=6).run(until=200))) == list(range(6))


def test_bad_callable_discipline():
    stranger = Entity()
    with pytest.raises(SimError, match="not in the queue"):
        line(lambda es, q: stranger).run(until=100)


def test_unknown_discipline():
    with pytest.raises(ValueError):
        Queue("q", discipline="vip")


def test_capacity_with_drop():
    r = line(n=5, capacity=2, on_full="drop").run(until=50)
    drops = [b for (k, b) in events(r, ("kind", "block")) if k == "drop"]
    assert drops == ["q", "q"]


def test_capacity_with_block_pauses_source():
    r = line(n=5, capacity=2).run(until=50)
    assert "block" in kinds(r) and "drop" not in kinds(r)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_queue.py -v`
Expected: FAIL with `ImportError: cannot import name 'Queue'`.

- [ ] **Step 3: Write the implementation**

`src/vz/blocks/queue.py`:
```python
"""Queue: holds entities until downstream accepts."""
from vz.core.block import Block
from vz.core.errors import SimError
from vz.core.ports import withdraw

DISCIPLINES = ("fifo", "lifo", "priority", "random")


class Queue(Block):
    """`discipline` picks who leaves next: fifo, lifo, priority (highest entity.priority
    first, FIFO on ties), random, or callable(entities, queue) -> entity.
    If the picked entity is blocked downstream and a new arrival changes the pick,
    the blocked offer is withdrawn and the new pick is offered instead."""

    def __init__(self, id, *, discipline="fifo", **kw):
        if not callable(discipline) and discipline not in DISCIPLINES:
            raise ValueError(f"{id}: discipline must be one of {DISCIPLINES} or a callable")
        super().__init__(id, **kw)
        self.discipline = discipline
        self.inp = self._in("inp")
        self.out = self._out("out")

    def params(self):
        return {**super().params(), "discipline": self.discipline}

    def _setup(self):
        super()._setup()
        self._wake = None

    def _start(self):
        self.env.process(self._pump())

    def _entered(self, entity, port):
        if self._wake is not None and not self._wake.triggered:
            self._wake.succeed()

    def _pick(self):
        d, c = self.discipline, self.contents
        if d == "fifo":
            return c[0]
        if d == "lifo":
            return c[-1]
        if d == "priority":
            return max(c, key=lambda e: getattr(e, "priority", 0))
        if d == "random":
            return self.model.rng.choice(c)
        e = d(list(c), self)
        if not any(x is e for x in c):
            raise SimError(f"{self.id}: discipline returned {e!r}, which is not in the queue")
        return e

    def _pump(self):
        while True:
            if not self.contents:
                self._wake = self.env.event()
                yield self._wake
                continue
            e = self._pick()
            ev = self.out.send(e)
            while not ev.triggered:
                self._wake = self.env.event()
                yield ev | self._wake
                if not ev.triggered and self._pick() is not e and withdraw(e, self.out):
                    break
```

`src/vz/blocks/__init__.py`:
```python
from vz.blocks.basic import Delay, Sink, Source
from vz.blocks.queue import Queue

__all__ = ["Delay", "Queue", "Sink", "Source"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "feat: Queue with fifo, lifo, priority, random, and callable disciplines"
```

---

### Task 5: SelectOutput

**Files:**
- Create: `src/vz/blocks/routing.py`
- Modify: `src/vz/blocks/__init__.py`
- Test: `tests/unit/test_select_output.py`

**Interfaces:**
- Consumes: `Block`, `SimError`.
- Produces: `SelectOutput(id, *, probs=None, choose=None, n=None, **block_kw)` with `.inp` and `.outs: list[OutPort]` named `out0, out1, ...`. Exactly one of `probs` (list summing to 1) or `choose` (`callable(entity, block) -> int`, needs `n`).

- [ ] **Step 1: Write the failing test**

`tests/unit/test_select_output.py`:
```python
import pytest

from helpers import events
from vz import Model, SimError
from vz.blocks import SelectOutput, Sink, Source


def router(n_entities=10, **kw):
    m = Model(seed=5)
    src = m.add(Source("src", 1.0, limit=n_entities))
    sel = m.add(SelectOutput("sel", **kw))
    a = m.add(Sink("a"))
    b = m.add(Sink("b"))
    m.connect(src.out, sel.inp)
    m.connect(sel.outs[0], a.inp)
    m.connect(sel.outs[1], b.inp)
    return m


def destroyed_at(result):
    return {e: b for (k, e, b) in events(result, ("kind", "entity", "block")) if k == "destroy"}


def test_choose_callable():
    r = router(choose=lambda e, blk: e.id % 2, n=2).run(until=100)
    d = destroyed_at(r)
    assert all(b == ("a" if e % 2 == 0 else "b") for e, b in d.items()) and len(d) == 10


def test_probabilities():
    r = router(n_entities=20_000, probs=[0.3, 0.7]).run(until=30_000)
    d = destroyed_at(r)
    share_a = sum(1 for b in d.values() if b == "a") / len(d)
    assert share_a == pytest.approx(0.3, abs=0.015)


def test_argument_validation():
    with pytest.raises(ValueError):
        SelectOutput("s", probs=[0.5, 0.6])
    with pytest.raises(ValueError):
        SelectOutput("s", probs=[0.5, 0.5], choose=lambda e, b: 0)
    with pytest.raises(ValueError):
        SelectOutput("s", choose=lambda e, b: 0)


def test_choose_out_of_range():
    with pytest.raises(SimError, match="choose returned 5"):
        router(choose=lambda e, blk: 5, n=2).run(until=10)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_select_output.py -v`
Expected: FAIL with `ImportError: cannot import name 'SelectOutput'`.

- [ ] **Step 3: Write the implementation**

`src/vz/blocks/routing.py`:
```python
"""Routing blocks."""
from vz.core.block import Block
from vz.core.errors import SimError


class SelectOutput(Block):
    """Routes each entity to one of several outputs (out0, out1, ...), in zero time.
    Give `probs` (one per output, summing to 1) or `choose`: callable(entity, block) -> index, plus `n`."""

    def __init__(self, id, *, probs=None, choose=None, n=None, **kw):
        if (probs is None) == (choose is None):
            raise ValueError(f"{id}: give exactly one of probs or choose")
        if probs is not None:
            probs = list(probs)
            if any(p < 0 for p in probs) or abs(sum(probs) - 1) > 1e-9:
                raise ValueError(f"{id}: probs must be >= 0 and sum to 1")
            n = len(probs)
        elif n is None or n < 1:
            raise ValueError(f"{id}: choose needs n (number of outputs)")
        super().__init__(id, **kw)
        self.probs, self.choose = probs, choose
        self.inp = self._in("inp")
        self.outs = [self._out(f"out{i}") for i in range(n)]

    def params(self):
        return {**super().params(), "probs": self.probs, "choose": self.choose, "n": len(self.outs)}

    def _entered(self, entity, port):
        self.env.process(self._route(entity))

    def _route(self, entity):
        yield self.outs[self._index(entity)].send(entity)

    def _index(self, entity):
        if self.probs is not None:
            r, acc = self.model.rng.random(), 0.0
            for i, p in enumerate(self.probs):
                acc += p
                if r < acc:
                    return i
            return len(self.probs) - 1
        i = self.choose(entity, self)
        if not isinstance(i, int) or not 0 <= i < len(self.outs):
            raise SimError(f"{self.id}: choose returned {i!r}, expected 0..{len(self.outs) - 1}")
        return i
```

`src/vz/blocks/__init__.py`:
```python
from vz.blocks.basic import Delay, Sink, Source
from vz.blocks.queue import Queue
from vz.blocks.routing import SelectOutput

__all__ = ["Delay", "Queue", "SelectOutput", "Sink", "Source"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "feat: SelectOutput routing by probability or callable"
```

---

### Task 6: Trace invariants, enforced on every test run

**Files:**
- Create: `src/vz/invariants.py`, `tests/conftest.py`
- Test: `tests/invariants/test_invariant_checks.py`

**Interfaces:**
- Consumes: `trace.meta`, `trace.rows`, `trace.Recorder`.
- Produces: `vz.invariants.check(table) -> None` raising `InvariantError(AssertionError)`. Checks per replication: `seq` is 0,1,2,...; time never decreases; create once per entity; `exit` from the block the entity is in and immediately followed by that entity's `enter` or `drop`; `enter` only right after `exit`; `destroy` from the current block; `block`/`unblock`/`attr` only for the current block (attr on ended entities allowed); block contents never negative or above capacity; conservation `created == destroyed + dropped + in_system`.

- [ ] **Step 1: Write the failing test**

`tests/invariants/test_invariant_checks.py`:
```python
import pytest

from helpers import golden_model
from vz.core.trace import Recorder
from vz.invariants import InvariantError, check


def table(rows, caps=(("a", None), ("b", 1))):
    rec = Recorder()
    for i, (t, kind, e, b) in enumerate(rows):
        rec.add(0, i, t, kind, e, b, None, None, None, None)
    graph = {"blocks": [{"id": bid, "capacity": cap} for bid, cap in caps], "connections": []}
    return rec.table({"until": 10, "warmup": 0.0, "replications": 1, "graph": graph})


GOOD = [(1, "create", 0, "a"), (1, "exit", 0, "a"), (1, "enter", 0, "b"), (2, "destroy", 0, "b")]


def test_good_trace_passes():
    check(table(GOOD))


def test_real_trace_passes():
    check(golden_model().run(until=10).trace)


@pytest.mark.parametrize("rows, msg", [
    ([(2, "create", 0, "a"), (1, "create", 1, "a")], "backwards"),
    ([(1, "enter", 0, "b")], "enter without"),
    ([(1, "create", 0, "a"), (1, "exit", 0, "a")], "immediately followed"),
    ([(1, "create", 0, "a"), (1, "exit", 0, "b")], "not in"),
    ([(1, "create", 0, "b"), (1, "create", 1, "b")], "capacity"),
    ([(1, "create", 0, "a"), (1, "create", 0, "a")], "twice"),
    ([(1, "create", 0, "a"), (1, "attr", 0, "b")], "attr"),
])
def test_violations_are_caught(rows, msg):
    with pytest.raises(InvariantError, match=msg):
        check(table(rows))


def test_seq_gap_is_caught():
    rec = Recorder()
    rec.add(0, 0, 1.0, "create", 0, "a", None, None, None, None)
    rec.add(0, 2, 1.0, "create", 1, "a", None, None, None, None)
    t = rec.table({"until": 10, "warmup": 0.0, "replications": 1,
                   "graph": {"blocks": [{"id": "a", "capacity": None}], "connections": []}})
    with pytest.raises(InvariantError, match="seq"):
        check(t)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/invariants -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vz.invariants'`.

- [ ] **Step 3: Write the implementation**

`src/vz/invariants.py`:
```python
"""Trace invariants. Every trace a test produces is checked against these."""
import math
from collections import defaultdict

from vz.core.trace import meta, rows

_MISSING = object()


class InvariantError(AssertionError):
    pass


def check(table) -> None:
    m = meta(table)
    cap = {b["id"]: b.get("capacity") or math.inf for b in m["graph"]["blocks"]}
    by_rep = defaultdict(list)
    for r in rows(table):
        by_rep[r[0]].append(r)
    for rep, rs in by_rep.items():
        _check_rep(rep, rs, cap)


def _check_rep(rep, rs, cap):
    def fail(msg, r):
        raise InvariantError(f"rep {rep}: {msg} at {r}")

    where = {}  # entity -> block id it is in; None between exit and enter/drop
    ended = set()
    level = defaultdict(int)
    created = destroyed = dropped = 0
    last_t = -math.inf
    for i, r in enumerate(rs):
        _, seq, t, kind, e, b = r[:6]
        if seq != i:
            fail(f"seq {seq} != expected {i}", r)
        if t < last_t:
            fail("time went backwards", r)
        last_t = t
        if kind == "create":
            if e in where or e in ended:
                fail("entity created twice", r)
            where[e] = b
            level[b] += 1
            created += 1
        elif kind == "enter":
            if where.get(e, _MISSING) is not None:
                fail("enter without a preceding exit", r)
            where[e] = b
            level[b] += 1
        elif kind == "exit":
            if where.get(e) != b:
                fail(f"exit from {b}, but entity is not in it", r)
            nxt = rs[i + 1] if i + 1 < len(rs) else None
            if nxt is None or nxt[4] != e or nxt[3] not in ("enter", "drop"):
                fail("exit not immediately followed by enter or drop", r)
            where[e] = None
            level[b] -= 1
        elif kind == "destroy":
            if where.get(e) != b:
                fail(f"destroy in {b}, but entity is not in it", r)
            del where[e]
            ended.add(e)
            level[b] -= 1
            destroyed += 1
        elif kind == "drop":
            if where.get(e, _MISSING) is not None:
                fail("drop of an entity that did not just exit", r)
            del where[e]
            ended.add(e)
            dropped += 1
        elif kind in ("block", "unblock", "attr"):
            if e not in ended and where.get(e) != b:
                fail(f"{kind} for an entity not in {b}", r)
        if b is not None and kind in ("create", "enter", "exit", "destroy"):
            if level[b] < 0:
                fail(f"{b} contents went negative", r)
            if level[b] > cap.get(b, math.inf):
                fail(f"{b} over capacity", r)
    if created != destroyed + dropped + len(where):
        raise InvariantError(f"rep {rep}: conservation broken: created {created} != destroyed {destroyed}"
                             f" + dropped {dropped} + in system {len(where)}")
    if sum(level.values()) != len(where):
        raise InvariantError(f"rep {rep}: block contents {sum(level.values())} != entities in system {len(where)}")
```

`tests/conftest.py`:
```python
import pytest

from vz.core.model import Model
from vz.invariants import check


@pytest.fixture(autouse=True)
def _check_every_trace(monkeypatch):
    """Every Model.run in every test has its trace checked against the invariants."""
    run = Model.run

    def checked(self, *a, **kw):
        result = run(self, *a, **kw)
        check(result.trace)
        return result

    monkeypatch.setattr(Model, "run", checked)
```

- [ ] **Step 4: Run the full suite**

Run: `uv run pytest -v`
Expected: all pass, including every earlier test, now invariant-checked. A failure in an earlier test now means a real kernel bug: fix the kernel.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "feat: trace invariants checked on every test run"
```

---

### Task 7: Stats derived from the trace

**Files:**
- Create: `src/vz/stats.py`
- Test: `tests/unit/test_stats.py`

**Interfaces:**
- Consumes: `trace.meta`, `trace.rows`.
- Produces:
  - `t_quantile(p, df) -> float`
  - `Estimate(mean, half, n)` with `.lo`, `.hi`, `.covers(x)`, `__str__`; `estimate(values) -> Estimate` (95% CI; `half` is NaN for n < 2).
  - `per_rep(table) -> list[dict[tuple, float]]`; `summarize(table) -> dict[tuple, Estimate]`.
  - Keys: `("block", id, m)` for m in `entries, exits, drops, mean_contents, max_contents, mean_time`; `("system", "", m)` for m in `created, destroyed, dropped, loss_fraction, mean_time_in_system, throughput, mean_in_system`.
  - Warmup rule: counts and times include only events (or entries) at `t >= warmup`; time averages integrate over `[warmup, until]`.
  - `levels(table, block, rep=0) -> list[tuple[float, int]]` (contents step series, starting `(0.0, 0)`).

- [ ] **Step 1: Write the failing test**

Expected values are hand-computed from the golden trace in Task 3 (until=10).

`tests/unit/test_stats.py`:
```python
import math

import pytest

from helpers import golden_model
from vz.stats import Estimate, estimate, levels, t_quantile


def test_t_quantile():
    assert t_quantile(0.975, 19) == pytest.approx(2.093, abs=1e-3)
    assert t_quantile(0.975, 3) == pytest.approx(3.182, abs=0.03)


def test_estimate():
    e = estimate([1.0, 2.0, 3.0, 4.0])
    assert e.mean == 2.5 and e.n == 4
    assert e.half == pytest.approx(3.182 * 1.2910 / 2, rel=0.02)
    assert e.covers(2.5) and not e.covers(10)
    assert math.isnan(estimate([5.0]).half)


def test_golden_stats():
    st = golden_model().run(until=10).stats
    v = lambda *k: st[k].mean
    assert v("block", "d", "mean_contents") == pytest.approx(0.75)
    assert v("block", "src", "mean_contents") == pytest.approx(0.3)
    assert v("block", "d", "mean_time") == pytest.approx(2.5)
    assert v("block", "src", "mean_time") == pytest.approx(1.0)
    assert v("block", "d", "max_contents") == 1
    assert v("block", "sink", "entries") == 3
    assert v("system", "", "mean_time_in_system") == pytest.approx(3.5)
    assert v("system", "", "throughput") == pytest.approx(0.3)
    assert v("system", "", "created") == 3 and v("system", "", "dropped") == 0
    # Little's law holds exactly here: L = 1.05 = 0.3 * 3.5
    assert v("system", "", "mean_in_system") == pytest.approx(0.3 * 3.5)


def test_warmup():
    st = golden_model().run(until=10, warmup=5).stats
    assert st[("block", "d", "mean_contents")].mean == pytest.approx(0.7)
    assert st[("block", "d", "mean_time")].mean == pytest.approx(2.5)
    assert st[("system", "", "throughput")].mean == pytest.approx(0.4)
    assert math.isnan(st[("system", "", "mean_time_in_system")].mean)


def test_drops_and_loss():
    st = golden_model(on_full="drop").run(until=10).stats
    assert st[("block", "d", "drops")].mean == 2
    assert st[("system", "", "loss_fraction")].mean == pytest.approx(2 / 3)


def test_replications_give_ci():
    st = golden_model().run(until=10, replications=3).stats
    e = st[("system", "", "throughput")]
    assert isinstance(e, Estimate) and e.n == 3 and e.half == 0.0


def test_levels():
    assert levels(golden_model().run(until=10).trace, "d") == [
        (0.0, 0), (1.0, 1), (3.5, 0), (3.5, 1), (6.0, 0), (6.0, 1), (8.5, 0)]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_stats.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vz.stats'`.

- [ ] **Step 3: Write the implementation**

`src/vz/stats.py`:
```python
"""Statistics, derived only from the trace."""
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from statistics import NormalDist

from vz.core.trace import meta, rows

DELTA = {"create": 1, "enter": 1, "exit": -1, "destroy": -1}
NAN = math.nan


def t_quantile(p, df):
    """Student t quantile via Cornish-Fisher expansion (error < 0.03 for df >= 3)."""
    z = NormalDist().inv_cdf(p)
    return (z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)
            + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * df**3))


@dataclass(frozen=True)
class Estimate:
    mean: float
    half: float  # 95% CI half-width; NaN with one replication
    n: int

    @property
    def lo(self):
        return self.mean - self.half

    @property
    def hi(self):
        return self.mean + self.half

    def covers(self, x) -> bool:
        return self.lo <= x <= self.hi

    def __str__(self):
        return f"{self.mean:.4g}" if math.isnan(self.half) else f"{self.mean:.4g} ± {self.half:.2g}"


def estimate(values) -> Estimate:
    n = len(values)
    mean = math.fsum(values) / n
    if n < 2:
        return Estimate(mean, NAN, n)
    return Estimate(mean, t_quantile(0.975, n - 1) * statistics.stdev(values) / math.sqrt(n), n)


def _mean(xs):
    return math.fsum(xs) / len(xs) if xs else NAN


def per_rep(table) -> list:
    m = meta(table)
    by_rep = defaultdict(list)
    for r in rows(table):
        by_rep[r[0]].append(r)
    blocks = [b["id"] for b in m["graph"]["blocks"]]
    return [_one_rep(by_rep[rep], blocks, m["until"], m["warmup"]) for rep in range(m["replications"])]


def _one_rep(rs, blocks, until, warm):
    span = until - warm
    level, last, area, peak = defaultdict(int), defaultdict(float), defaultdict(float), defaultdict(int)
    entries, exits, drops, times = defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(list)
    since, born, sys_times = {}, {}, []
    created = destroyed = dropped = 0
    for _, _, t, kind, e, b, *_ in rs:
        d = DELTA.get(kind)
        if d:
            area[b] += level[b] * (max(t, warm) - max(last[b], warm))
            last[b] = t
            level[b] += d
            peak[b] = max(peak[b], level[b])
        if kind in ("create", "enter"):
            since[(e, b)] = t
            entries[b] += t >= warm
        elif kind in ("exit", "destroy"):
            t0 = since.pop((e, b))
            if t0 >= warm:
                times[b].append(t - t0)
            exits[b] += t >= warm
        if kind == "create":
            born[e] = t
            created += t >= warm
        elif kind == "destroy":
            t0 = born.pop(e)
            if t0 >= warm:
                sys_times.append(t - t0)
            destroyed += t >= warm
        elif kind == "drop":
            born.pop(e)
            dropped += t >= warm
            drops[b] += t >= warm
    out = {}
    for b in blocks:
        area[b] += level[b] * (until - max(last[b], warm))
        out[("block", b, "entries")] = entries[b]
        out[("block", b, "exits")] = exits[b]
        out[("block", b, "drops")] = drops[b]
        out[("block", b, "mean_contents")] = area[b] / span
        out[("block", b, "max_contents")] = peak[b]
        out[("block", b, "mean_time")] = _mean(times[b])
    out[("system", "", "created")] = created
    out[("system", "", "destroyed")] = destroyed
    out[("system", "", "dropped")] = dropped
    out[("system", "", "loss_fraction")] = dropped / created if created else NAN
    out[("system", "", "mean_time_in_system")] = _mean(sys_times)
    out[("system", "", "throughput")] = destroyed / span
    out[("system", "", "mean_in_system")] = math.fsum(area[b] for b in blocks) / span
    return out


def summarize(table) -> dict:
    reps = per_rep(table)
    return {k: estimate([r[k] for r in reps]) for k in reps[0]}


def levels(table, block, rep=0) -> list:
    """Contents of `block` over time as a step series [(t, level), ...]."""
    out, lvl = [(0.0, 0)], 0
    for r in rows(table):
        if r[0] == rep and r[5] == block and r[3] in DELTA:
            lvl += DELTA[r[3]]
            out.append((r[2], lvl))
    return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src tests
git commit -m "feat: trace-derived stats with replication confidence intervals"
```

---

### Task 8: Determinism

**Files:**
- Test: `tests/determinism/test_determinism.py`

**Interfaces:**
- Consumes: `golden_model`, `Model`, `RunResult.write`, `dist.expo`, blocks.
- Produces: nothing new. If a test fails, fix the kernel (common causes: iterating a `set`, using `id()` or memory addresses in output, unseeded randomness).

- [ ] **Step 1: Write the test**

`tests/determinism/test_determinism.py`:
```python
import pyarrow.compute as pc

from vz import Model, dist
from vz.blocks import Delay, Queue, SelectOutput, Sink, Source


def stochastic(seed=1):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1.0)))
    q = m.add(Queue("q", discipline="random"))
    s = m.add(Delay("s", dist.expo(0.8), capacity=2))
    sel = m.add(SelectOutput("sel", probs=[0.1, 0.9]))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, sel.inp)
    m.connect(sel.outs[0], q.inp)
    m.connect(sel.outs[1], k.inp)
    return m


def test_same_seed_byte_identical(tmp_path):
    a, b = stochastic().run(until=300, replications=2), stochastic().run(until=300, replications=2)
    assert a.trace.equals(b.trace, check_metadata=True)
    a.write(tmp_path / "a.parquet")
    b.write(tmp_path / "b.parquet")
    assert (tmp_path / "a.parquet").read_bytes() == (tmp_path / "b.parquet").read_bytes()


def test_rerunning_one_model_resets_state():
    m = stochastic()
    assert m.run(until=300).trace.equals(m.run(until=300).trace)


def test_seed_and_replication_change_the_trace():
    base = stochastic(1).run(until=300, replications=2).trace
    other = stochastic(2).run(until=300, replications=2).trace
    assert not base.equals(other)
    rep0 = base.filter(pc.equal(base["rep"], 0))
    rep1 = base.filter(pc.equal(base["rep"], 1))
    assert rep0.column("t").to_pylist() != rep1.column("t").to_pylist()
```

- [ ] **Step 2: Run test**

Run: `uv run pytest tests/determinism -v`
Expected: 3 passed. (No new code is expected; this task locks in a property. If it fails, debug with superpowers:systematic-debugging and fix the kernel.)

- [ ] **Step 3: Commit**

```bash
git add tests
git commit -m "test: determinism of traces across runs, seeds, and replications"
```

---

### Task 9: Analytical validation

**Files:**
- Create: `tests/analytical/formulas.py`
- Test: `tests/analytical/test_formulas.py`, `tests/analytical/test_queueing_theory.py`

**Interfaces:**
- Consumes: `Model`, blocks, `dist`, `summarize` via `RunResult.stats`.
- Produces: `formulas.mmc(lam, mu, c) -> {"Lq", "L", "Wq", "W"}`, `formulas.mmck(lam, mu, c, K) -> {"P_block", "L", "Lq", "W"}`, `formulas.md1(lam, d) -> {"Lq", "L", "W"}`.

- [ ] **Step 1: Write the formulas and their tests**

`tests/analytical/formulas.py`:
```python
"""Closed-form queueing results used as ground truth."""
from math import factorial


def mmc(lam, mu, c):
    a, rho = lam / mu, lam / (c * mu)
    tail = a**c / factorial(c) / (1 - rho)
    p_wait = tail / (sum(a**k / factorial(k) for k in range(c)) + tail)  # Erlang C
    lq = p_wait * rho / (1 - rho)
    return {"Lq": lq, "L": lq + a, "Wq": lq / lam, "W": (lq + a) / lam}


def mmck(lam, mu, c, K):
    a = lam / mu
    w = [a**n / factorial(n) if n <= c else a**n / (factorial(c) * c ** (n - c)) for n in range(K + 1)]
    p = [x / sum(w) for x in w]
    L = sum(n * pn for n, pn in enumerate(p))
    Lq = sum((n - c) * pn for n, pn in enumerate(p) if n > c)
    return {"P_block": p[K], "L": L, "Lq": Lq, "W": L / (lam * (1 - p[K]))}


def md1(lam, d):
    rho = lam * d
    lq = rho**2 / (2 * (1 - rho))  # Pollaczek-Khinchine with zero service variance
    return {"Lq": lq, "L": lq + rho, "W": (lq + rho) / lam}
```

`tests/analytical/test_formulas.py`:
```python
import pytest

from formulas import md1, mmc, mmck


def test_mm1_is_mmc_with_one_server():
    r = mmc(0.5, 1.0, 1)
    assert (r["Lq"], r["L"], r["W"]) == pytest.approx((0.5, 1.0, 2.0))


def test_mmc_hand_computed():
    r = mmc(2.0, 1.0, 3)
    assert r["Lq"] == pytest.approx(8 / 9)
    assert r["L"] == pytest.approx(2 + 8 / 9)


def test_mmck_erlang_loss_and_limit():
    assert mmck(1.0, 1.0, 1, 1)["P_block"] == pytest.approx(0.5)
    assert mmck(2.0, 1.0, 3, 300)["L"] == pytest.approx(mmc(2.0, 1.0, 3)["L"], rel=1e-6)


def test_md1():
    assert md1(0.5, 1.0)["L"] == pytest.approx(0.75)
```

Run: `uv run pytest tests/analytical/test_formulas.py -v`
Expected: 4 passed.

- [ ] **Step 2: Write the simulation-vs-theory tests**

`tests/analytical/test_queueing_theory.py`:
```python
"""Simulation must agree with queueing theory: closed form inside the 95% CI.
Fixed seeds. If one fails, rerun with two other seeds before concluding; never tune the seed."""
import math

import pytest

from formulas import md1, mmc, mmck
from vz import Model, dist
from vz.blocks import Delay, Queue, SelectOutput, Sink, Source

RUN = dict(until=4000, warmup=400, replications=20)


def station(lam, service, c, qcap=math.inf, on_full="block", seed=11):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1 / lam)))
    q = m.add(Queue("q", capacity=qcap, on_full=on_full))
    s = m.add(Delay("s", service, capacity=c))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, k.inp)
    return m


def assert_covers(est, theory, what):
    assert est.covers(theory), f"{what}: theory {theory:.4f} outside CI [{est.lo:.4f}, {est.hi:.4f}]"


def test_mm1():
    st = station(0.5, dist.expo(1.0), 1).run(**RUN).stats
    th = mmc(0.5, 1.0, 1)
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")
    assert_covers(st[("block", "q", "mean_contents")], th["Lq"], "Lq")
    assert_covers(st[("block", "q", "mean_time")], th["Wq"], "Wq")
    assert_covers(st[("system", "", "mean_time_in_system")], th["W"], "W")


def test_mmc():
    st = station(2.0, dist.expo(1.0), 3).run(**RUN).stats
    th = mmc(2.0, 1.0, 3)
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")
    assert_covers(st[("block", "q", "mean_contents")], th["Lq"], "Lq")


def test_mmck_loss_system():
    st = station(1.5, dist.expo(1.0), 2, qcap=3, on_full="drop").run(**RUN).stats
    th = mmck(1.5, 1.0, 2, 5)
    assert_covers(st[("system", "", "loss_fraction")], th["P_block"], "P_block")
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")


def test_md1_pollaczek_khinchine():
    st = station(0.5, 1.0, 1).run(**RUN).stats
    th = md1(0.5, 1.0)
    assert_covers(st[("system", "", "mean_in_system")], th["L"], "L")
    assert_covers(st[("block", "q", "mean_contents")], th["Lq"], "Lq")


def test_jackson_feedback():
    m = Model(seed=11)
    src = m.add(Source("src", dist.expo(2.0)))
    q = m.add(Queue("q"))
    s = m.add(Delay("s", dist.expo(1.0), capacity=1))
    sel = m.add(SelectOutput("sel", probs=[0.2, 0.8]))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, sel.inp)
    m.connect(sel.outs[0], q.inp)
    m.connect(sel.outs[1], k.inp)
    st = m.run(**RUN).stats
    lam_eff = 0.5 / 0.8
    L = lam_eff / (1 - lam_eff)
    assert_covers(st[("system", "", "mean_in_system")], L, "L")
    assert_covers(st[("system", "", "mean_time_in_system")], L / 0.5, "W")


def test_littles_law():
    st = station(2.0, dist.expo(1.0), 3).run(**RUN).stats
    L = st[("system", "", "mean_in_system")].mean
    lam = st[("system", "", "throughput")].mean
    W = st[("system", "", "mean_time_in_system")].mean
    assert L == pytest.approx(lam * W, rel=0.03)
```

- [ ] **Step 3: Run the validation suite**

Run: `uv run pytest tests/analytical -v --durations=5`
Expected: 10 passed (4 formula tests plus 6 simulation tests), each sim test under ~15 s. If one fails, follow the rule in the module docstring and debug with superpowers:systematic-debugging.

- [ ] **Step 4: Commit**

```bash
git add tests
git commit -m "test: analytical validation against M/M/1, M/M/c, M/M/c/K, M/D/1, Jackson"
```

---

### Task 10: `vz run` CLI and example

**Files:**
- Create: `src/vz/cli.py`, `examples/mm1.py`
- Test: `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `Model`, `RunResult.stats`, `stats.levels`.
- Produces: `vz.cli.main(argv=None)`; `vz.cli.sparkline(series, until, width=40) -> str`; `vz.cli.load_model(path) -> Model` (module-level `model` variable required). Command: `vz run MODEL.py [--until 1000] [--reps 1] [--warmup 0] [--seed N] [--out trace.parquet]`.

- [ ] **Step 1: Write the failing test**

`tests/unit/test_cli.py`:
```python
import pytest

from vz.cli import main, sparkline
from vz.core import trace

MODEL = """
from vz import Model, dist
from vz.blocks import Delay, Queue, Sink, Source

model = Model(seed=1)
src = model.add(Source("src", dist.expo(2.0)))
q = model.add(Queue("q"))
s = model.add(Delay("s", dist.expo(1.0), capacity=1))
k = model.add(Sink("sink"))
model.connect(src.out, q.inp)
model.connect(q.out, s.inp)
model.connect(s.out, k.inp)
"""


def test_sparkline():
    assert sparkline([(0.0, 0), (5.0, 4)], until=10, width=4) == "▁▁██"
    assert sparkline([(0.0, 0)], until=10, width=3) == "▁▁▁"


def test_run_prints_summary_and_writes_trace(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text(MODEL)
    out = tmp_path / "t.parquet"
    main(["run", str(path), "--until", "200", "--reps", "3", "--out", str(out)])
    text = capsys.readouterr().out
    for word in ("src", "q", "sink", "throughput", "±"):
        assert word in text
    assert trace.meta(trace.read(out))["replications"] == 3


def test_run_requires_model_variable(tmp_path):
    path = tmp_path / "bad.py"
    path.write_text("x = 1\n")
    with pytest.raises(SystemExit):
        main(["run", str(path)])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_cli.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vz.cli'`.

- [ ] **Step 3: Write the implementation**

`src/vz/cli.py`:
```python
"""vz command line."""
import argparse
import runpy

from rich.console import Console
from rich.table import Table

from vz.core.model import Model
from vz.stats import levels

BARS = "▁▂▃▄▅▆▇█"


def sparkline(series, until, width=40) -> str:
    """Step series [(t, level), ...] sampled at `width` evenly spaced points."""
    # ponytail: point samples, not bin averages; good enough to eyeball, report charts are exact
    samples, j, lvl = [], 0, 0
    for i in range(width):
        x = (i + 0.5) * until / width
        while j < len(series) and series[j][0] <= x:
            lvl = series[j][1]
            j += 1
        samples.append(lvl)
    hi = max(samples) or 1
    return "".join(BARS[round(v / hi * (len(BARS) - 1))] for v in samples)


def load_model(path) -> Model:
    model = runpy.run_path(str(path)).get("model")
    if not isinstance(model, Model):
        raise SystemExit(f"{path}: define a module-level `model = Model(...)`")
    return model


def cmd_run(args, console):
    model = load_model(args.model)
    if args.seed is not None:
        model.seed = args.seed
    result = model.run(until=args.until, replications=args.reps, warmup=args.warmup)
    st = result.stats
    table = Table(title=f"{args.model}  until={args.until} reps={args.reps} warmup={args.warmup} seed={model.seed}")
    for col in ("block", "entries", "exits", "drops", "mean contents", "max", "mean time", "contents (rep 0)"):
        table.add_column(col)
    for b in model.blocks:
        cell = lambda m: str(st[("block", b, m)])
        table.add_row(b, cell("entries"), cell("exits"), cell("drops"), cell("mean_contents"),
                      cell("max_contents"), cell("mean_time"), sparkline(levels(result.trace, b), args.until))
    console.print(table)
    system = Table(title="system")
    system.add_column("metric")
    system.add_column("value (mean ± 95% CI)")
    for (scope, _, metric), est in st.items():
        if scope == "system":
            system.add_row(metric, str(est))
    console.print(system)
    if args.out:
        result.write(args.out)
        console.print(f"trace written to {args.out}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="vz")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a model file and print a summary")
    r.add_argument("model", help="python file defining a module-level `model`")
    r.add_argument("--until", type=float, default=1000.0)
    r.add_argument("--reps", type=int, default=1)
    r.add_argument("--warmup", type=float, default=0.0)
    r.add_argument("--seed", type=int)
    r.add_argument("--out", help="write the trace to this parquet file")
    args = p.parse_args(argv)
    console = Console(width=160)
    if args.cmd == "run":
        cmd_run(args, console)
```

`examples/mm1.py`:
```python
"""M/M/1: arrivals every 2 on average, service 1 on average. Theory: L = 1, W = 2.

    uv run vz run examples/mm1.py --until 5000 --warmup 500 --reps 10
"""
from vz import Model, dist
from vz.blocks import Delay, Queue, Sink, Source

model = Model(seed=1)
src = model.add(Source("arrivals", dist.expo(2.0)))
q = model.add(Queue("queue"))
server = model.add(Delay("server", dist.expo(1.0), capacity=1))
sink = model.add(Sink("done"))
model.connect(src.out, q.inp)
model.connect(q.out, server.inp)
model.connect(server.out, sink.inp)
```

- [ ] **Step 4: Run tests and the example**

Run: `uv run pytest -v`
Expected: all pass.

Run: `uv run vz run examples/mm1.py --until 5000 --warmup 500 --reps 10`
Expected: block table with sparklines, then a system table where `mean_in_system` is close to 1 and `mean_time_in_system` close to 2.

- [ ] **Step 5: Commit**

```bash
git add src tests examples
git commit -m "feat: vz run CLI with rich summary and sparklines"
```
