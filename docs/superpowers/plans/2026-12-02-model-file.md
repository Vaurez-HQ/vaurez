# Model File (Phase 3a) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A model can live in one `name.vz.json` file that loads into the same `Model` the Python API builds and runs from the CLI.

**Architecture:** One new module, `src/vz/modelfile.py`. A catalog table names every block type's fields and their kinds; `problems(doc)` checks a document against it without running anything; `build(doc)` makes the `Model` through the public API only (`Model`, `add`, `connect`, `var`). Logic is Python text: one `code` block per model and `{"code": "..."}` expressions in fields, evaluated in one fresh namespace per build.

**Tech Stack:** Python 3 stdlib (`json`, `inspect`), pytest. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-02-model-file-design.md`. Read it first; this plan argues from it.

## Global Constraints

- No engine behavior change. `.py` models keep byte-identical traces; the full suite (`uv run pytest -q`) and `uv run vz validate` (0 FAIL) stay green.
- No new dependency.
- The loader builds models only through `Model(seed)`, `model.add`, `model.connect`, `model.var`, and public attributes.
- Every error names its place as `where: message` (`door.choose: ...`, `pools.doctors.period: ...`, `code: line 3: ...`). No silent skip of an unknown key or a bad value.
- No em dashes or en dashes anywhere. No `Co-Authored-By` or AI attribution in commits. Git author email `harshit@hsbhandari.com`.
- Lazy and minimal: no abstraction nobody asked for. Mark a deliberate shortcut with a `ponytail:` comment naming its ceiling and upgrade path.
- TDD: the failing test first, in every task.
- Do not create subagents or extra review runs from inside a task.

## Review Focus

1. A path that is not JSON, not a JSON object, or empty: `load` raises `ModelFileError` naming the path, never a traceback from `json`. (Task 2)
2. Code that fails at build: a syntax error in the `code` block, a `NameError` in a field expression, an expression that raises. Reported at `code: line N` or `block.field`, with the other problems still listed. (Task 3)
3. Wrong JSON shape in a value: a string where a number goes, `{"dist": "expo"}` with no args, an unknown dist name, a dict with no known tag, `resources` naming a pool that does not exist. Reported at the field. (Task 1)
4. Clashing or dangling ids: two blocks with one id, a pool and a block sharing an id, a connection to a missing block or port, an output connected twice. Every one reported, not only the first. (Tasks 1 and 2)
5. Loading one file twice gives two independent models: no shared namespace, entity class, or state, and running one does not change the other. (Task 3)

---

## File structure

| File | Responsibility |
|---|---|
| `src/vz/modelfile.py` (new) | `CATALOG`, `problems`, `build`, `load`, `ModelFileError` |
| `src/vz/core/trace.py` (modify `_jsonable`) | header shows a code field's text |
| `src/vz/core/model.py` (modify `Model.__init__`) | `run_defaults` attribute |
| `src/vz/cli.py` (modify `load_model`, `cmd_run`, `run` arguments) | `.json` models, run defaults from the file |
| `tests/modelfile/` (new) | `test_catalog.py`, `test_problems.py`, `test_build.py`, `test_code.py`, `test_cli.py`, `test_pairs.py` |
| `examples/*.vz.json`, `examples/dogfood/*.vz.json` (new) | the eight models as files |

---

### Task 1: Catalog and the static check

**Files:**
- Create: `src/vz/modelfile.py`, `tests/modelfile/__init__.py` (only if sibling test dirs have one), `tests/modelfile/test_catalog.py`, `tests/modelfile/test_problems.py`

**Interfaces:**
- Produces:
  - `Field = namedtuple("Field", "kind options", defaults=((),))`
  - `CATALOG: dict[str, dict[str, Field]]`, keyed by the 15 block class names plus `"ResourcePool"`. Each value maps a constructor parameter name (not `id`) to its `Field`.
  - Kinds: `number`, `int`, `flag`, `time`, `choice`, `string`, `list`, `pool`, `pools`, `quantities`, `alternatives`, `entity`, `code`, `schedule`, `failures`.
  - `DISTS: tuple` of the ten names in `vz.dist` (`const, expo, uniform, tri, normal, lognormal, erlang, gamma, weibull, empirical`).
  - `problems(doc) -> list[dict]`, each `{"where": str, "message": str}`. Pure: runs no model code, builds nothing.
  - `class ModelFileError(SimError)` with `.problems: list[dict]`; `str(e)` is one `where: message` line per problem.

**Field kinds per parameter** (the catalog's content; `options` come from the engine's own tuples, imported, never retyped):

| Kind | Parameters |
|---|---|
| `number` | `capacity` (every block and pool), `priority` on Seize and Service, `period` |
| `int` | `limit`, `n`, `size`, `copies`, `inputs`, `outputs` |
| `flag` | `lost`, `preempt`, `permanent`, `open` |
| `time` | `interarrival`, `delay`, `timeout` (all blocks that have it) |
| `choice` | `on_full` (`ON_FULL`), `discipline` (`DISCIPLINES`), `policy` (`POLICIES`), `on_preempted` (`PREEMPTED`), `release` (`RELEASE`; also accepts a list of pool ids), `clock` (`CLOCKS`) |
| `string` | Queue `priority` (an attribute name) |
| `list` | `probs` |
| `quantities` | `resources` on Seize and Service: a pool id, or `{pool id: quantity}` |
| `alternatives` | `alternatives`: a list of `quantities` |
| `pools` | Release `resources`, Wait `signal_on`: a pool id or list of pool ids |
| `entity` | `entity` on Source and Batch: an entity type name |
| `code` | everything that only takes a callable: `accept`, `on_enter`, `on_exit`, `on_blocked`, `choose`, `where`, `close`, `on_batch`, `clone`, `need`, `condition`, `on_free`, `on_at_head`, `process`, `start`, `unit_attrs` |
| `schedule` | pool `schedule`: a list of `[t, k]` pairs |
| `failures` | pool `failures`: a list of two `time` values |

**Rules `problems` enforces:**
- Top level: `vz_model` must be `1`; allowed keys are exactly `vz_model, name, seed, run, entities, vars, code, pools, blocks, connections`; `run` allows exactly `until, warmup, replications`.
- A block: `id` (non-empty string), `type` in `CATALOG`, optional numeric `x`, `y`, and only keys in that type's catalog. A parameter the constructor requires (no default in `inspect.signature`) must be present.
- `{"code": "<string>"}` is accepted in every field of every kind (a constant such as `DAY` is code too). A `code` kind accepts nothing else. Code text is not parsed here.
- Otherwise the value must fit the kind. `time` is a number >= 0, `{"dist": name, "args": [...]}` with `name` in `DISTS`, or `{"rate_schedule": [[t, rate], ...], "period": number or absent}`. `on_full` also accepts `{"port": "block_id.port_name"}`.
- Ids are unique across blocks and pools together. Pool ids used in a field exist. Entity type names are unique identifiers; a field of kind `entity` names a declared type. Var names are unique.
- A connection has exactly `from, out, to, in`; `from` and `to` are block ids that exist.
- Every problem is collected; the function never raises on a bad document, including a `doc` that is not a dict.

- [ ] **Step 1: Write the failing catalog test** in `tests/modelfile/test_catalog.py`

```python
import inspect
import pytest
import vz.blocks as blocks
from vz.core.block import Block
from vz.modelfile import CATALOG
from vz.resources import ResourcePool

CLASSES = [c for c in vars(blocks).values() if inspect.isclass(c) and issubclass(c, Block) and c is not Block
           and not c.__name__.startswith("_")] + [ResourcePool]

def ctor_params(cls):
    names = set()
    for c in cls.__mro__:
        if "__init__" in vars(c):
            names |= {n for n, p in inspect.signature(c.__init__).parameters.items()
                      if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}
    return names - {"self", "id", "kw"}

@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_catalog_covers_every_constructor_parameter(cls):
    assert set(CATALOG[cls.__name__]) == ctor_params(cls)

def test_catalog_has_no_unknown_types():
    assert set(CATALOG) == {c.__name__ for c in CLASSES}
```

- [ ] **Step 2: Run it.** `uv run pytest tests/modelfile/test_catalog.py -q`. Expected: FAIL, `No module named 'vz.modelfile'`.

- [ ] **Step 3: Write `Field`, `DISTS`, `CATALOG`, `ModelFileError`** in `src/vz/modelfile.py`. Shared block fields (`capacity, on_full, accept, on_enter, on_exit, on_blocked`) are one dict merged into each block entry. If `ctor_params` shows a parameter the table above does not list, give it the kind its docstring implies and note it in the commit message.

- [ ] **Step 4: Run it.** Expected: PASS (17 tests).

- [ ] **Step 5: Write the failing problems tests** in `tests/modelfile/test_problems.py`. Use this base document and one test per rule above:

```python
import copy
from vz.modelfile import problems

MM1 = {"vz_model": 1, "seed": 1,
       "blocks": [{"id": "arrivals", "type": "Source", "interarrival": {"dist": "expo", "args": [2.0]}},
                  {"id": "queue", "type": "Queue"},
                  {"id": "server", "type": "Delay", "delay": {"dist": "expo", "args": [1.0]}, "capacity": 1},
                  {"id": "done", "type": "Sink"}],
       "connections": [{"from": "arrivals", "out": "out", "to": "queue", "in": "inp"},
                       {"from": "queue", "out": "out", "to": "server", "in": "inp"},
                       {"from": "server", "out": "out", "to": "done", "in": "inp"}]}

def bad(change):
    doc = copy.deepcopy(MM1); change(doc)
    return {p["where"] for p in problems(doc)}

def test_a_good_document_has_no_problems():
    assert problems(MM1) == []

def test_unknown_block_key():
    assert bad(lambda d: d["blocks"][1].update(disipline="lifo")) == {"queue.disipline"}

def test_every_problem_is_reported():
    def change(d):
        d["blocks"][1]["discipline"] = "sideways"
        d["blocks"][2]["delay"] = "soon"
        d["blocks"][3]["type"] = "Drain"
    assert bad(change) == {"queue.discipline", "server.delay", "done.type"}
```

Add, in the same style, one test each for: wrong `vz_model` (`where` is `vz_model`); unknown top-level key; unknown `run` key (`run.reps`); missing required parameter (`arrivals.interarrival`); `{"dist": "expo"}` without `args`; unknown dist name; negative time; `{"code": 5}` (code must be a string); a non-code value in a `code` kind (`queue.accept`); duplicate block id; a pool and a block sharing an id; `resources` naming a missing pool; an undeclared entity type; duplicate var name (`vars.on_hand`); a connection to a missing block (`connections[0].to`); a connection with a missing key; `problems([])` and `problems(None)` return one problem with `where` `""` and do not raise. Assert the exact `where` set each time.

- [ ] **Step 6: Run them.** `uv run pytest tests/modelfile/test_problems.py -q`. Expected: FAIL, `cannot import name 'problems'`.

- [ ] **Step 7: Write `problems(doc)`.** One checker per kind in a dict keyed by kind; each takes `(value, ctx)` and returns a message or `None`.

- [ ] **Step 8: Run.** `uv run pytest tests/modelfile -q`. Expected: all PASS.

- [ ] **Step 9: Commit.** `git add src/vz/modelfile.py tests/modelfile && git commit -m "modelfile: catalog of block fields and a static check for model documents"`

---

### Task 2: Build a model from a document (no code yet)

**Files:**
- Modify: `src/vz/modelfile.py`, `src/vz/core/model.py` (`Model.__init__`)
- Create: `tests/modelfile/test_build.py`, `examples/mm1.vz.json`, `examples/dogfood/factory_line.vz.json`

**Interfaces:**
- Consumes: `CATALOG`, `problems`, `ModelFileError` (Task 1).
- Produces:
  - `build(doc: dict) -> Model`. Raises `ModelFileError` holding every problem from `problems(doc)`; if there are none, builds, and raises `ModelFileError` holding every build problem.
  - `load(path) -> Model`: reads the JSON file and calls `build`. A file that is missing, not JSON, or not an object raises `ModelFileError` with `where` set to the path.
  - `Model.run_defaults: dict`, `{}` unless built from a file; then the document's `run` (keys `until`, `warmup`, `replications`, only those present).
  - `resolve(value, field, ns)`: internal, turns one document value into the Python value. Task 3 extends it for `code` and `port`.

**Build order (spec, "Build order"):** `Model(seed=doc.get("seed", 0))`; vars; entity types (`type(name, (Entity,), {attr: traced(default)})`); pools; blocks; connections (`getattr(model.blocks[from], out)` to `getattr(model.blocks[to], inp)`). A `ValueError`, `TypeError`, or `SimError` from a constructor or `connect` becomes a problem at that block (`where` is the block id) or connection (`connections[i]`), and building goes on, so one run reports them all. A missing port name is a problem at `connections[i].out` or `.in`.

`quantities` resolve to what the constructor takes: a bare pool id gives the pool, `{"a": 1, "b": 2}` gives `{pool_a: 1, pool_b: 2}`. Schedules and rate schedule steps become lists of tuples.

- [ ] **Step 1: Write `examples/mm1.vz.json`** (the `MM1` document from Task 1 plus `"name": "mm1"`) **and `examples/dogfood/factory_line.vz.json`.** Read `examples/dogfood/factory_line.py` and write the same model by hand: its loop over stations becomes one pool, one Queue, and one Service per station, with the same ids, in the same order the `.py` adds them. It uses no callables. Add `x`, `y` only if you like; they are optional.

- [ ] **Step 2: Write the failing tests** in `tests/modelfile/test_build.py`

```python
import json, runpy
from pathlib import Path
import pytest
from vz.modelfile import ModelFileError, build, load

ROOT = Path(__file__).parents[2]

def rows(model, until, reps=2):
    t = model.run(until=until, replications=reps).trace
    return t.to_pylist()

@pytest.mark.parametrize("stem,until", [("examples/mm1", 500), ("examples/dogfood/factory_line", 3000)])
def test_file_gives_the_same_rows_as_python(stem, until):
    py = runpy.run_path(str(ROOT / f"{stem}.py"))["model"]
    assert rows(load(ROOT / f"{stem}.vz.json"), until) == rows(py, until)

def test_run_defaults_come_from_the_file():
    doc = json.loads((ROOT / "examples/mm1.vz.json").read_text())
    doc["run"] = {"until": 50, "replications": 3}
    assert build(doc).run_defaults == {"until": 50, "replications": 3}

def test_entity_types_are_traced_classes():
    doc = json.loads((ROOT / "examples/mm1.vz.json").read_text())
    doc["entities"] = [{"name": "Job", "attrs": {"size": 2}}]
    doc["blocks"][0]["entity"] = "Job"
    created = [r for r in rows(build(doc), 20, reps=1) if r["kind"] == "create"]
    assert created and all('"size": 2' in r["data"] for r in created)

def test_constructor_and_connection_errors_are_all_reported():
    doc = json.loads((ROOT / "examples/mm1.vz.json").read_text())
    doc["blocks"][2]["capacity"] = 0                  # Delay refuses capacity < 1
    doc["connections"][0]["out"] = "exit"              # no such port
    doc["connections"].append(dict(doc["connections"][1]))  # queue.out connected twice
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert {p["where"] for p in e.value.problems} == {"server", "connections[0].out", "connections[3]"}

@pytest.mark.parametrize("text", ["", "not json", "[1, 2]"])
def test_a_file_that_is_not_a_model_names_the_path(tmp_path, text):
    p = tmp_path / "m.vz.json"; p.write_text(text)
    with pytest.raises(ModelFileError) as e:
        load(p)
    assert e.value.problems[0]["where"] == str(p)

def test_a_missing_file_names_the_path(tmp_path):
    with pytest.raises(ModelFileError):
        load(tmp_path / "nope.vz.json")
```

If the `create` row keeps traced attributes somewhere other than `data`, read one real row first and assert on where it is; keep the intent (the declared default reaches the trace).

- [ ] **Step 3: Run.** `uv run pytest tests/modelfile/test_build.py -q`. Expected: FAIL, `cannot import name 'build'`.

- [ ] **Step 4: Write `resolve`, `build`, `load`; add `self.run_defaults = {}` to `Model.__init__`.**

- [ ] **Step 5: Run.** `uv run pytest tests/modelfile -q`. Expected: all PASS. If `factory_line` rows differ, the file is wrong (order of `add`, a parameter), not the comparison: diff the first differing row.

- [ ] **Step 6: Commit.** `git add -A src/vz tests/modelfile examples && git commit -m "modelfile: build a Model from a document; mm1 and factory_line as files give the same rows"`

---

### Task 3: Logic (the code block, code fields, ports)

**Files:**
- Modify: `src/vz/modelfile.py`, `src/vz/core/trace.py` (`_jsonable`)
- Create: `tests/modelfile/test_code.py`, `examples/clinic.vz.json`

**Interfaces:**
- Consumes: `build`, `resolve` (Task 2).
- Produces: `build` now handles `doc["code"]`, `{"code": "..."}`, and `{"port": "block.port"}`.

**Behavior:**
- One fresh namespace per `build`: `{"__name__": doc.get("name", "model"), "model": model}` plus everything `from vz import *` and `from vz.blocks import *` give, plus `ResourcePool`, plus the declared entity types by name. Check `vz.__all__` and `vz.blocks.__all__` exist; if not, take the public names of each module.
- After vars and entity types, `exec(compile(doc["code"], "<name>.code", "exec"), ns)`. A `SyntaxError` or any exception is a problem at `code: line N` (N from the exception's traceback or `lineno`), and the build stops there with what it has collected, because every field may depend on it.
- `{"code": text}` resolves to `eval(compile(text, "<block.field>", "eval"), ns)`. Any exception is a problem at `block.field` with the exception type and message; building goes on.
- If the result is callable, set `result.vz_source = text` (skip quietly when the object refuses attributes). `trace._jsonable` returns `o.vz_source` when a callable has one, before its current rule. Rows are untouched.
- `{"port": "overflow.inp"}` (only in `on_full`): the block is built with `on_full="block"`, and after every block exists `block.on_full` is set to that `InPort`. A missing block or port is a problem at `block.on_full`.
- An entity class may also be defined in `code` (for attributes that are not traced). A field of kind `entity` then takes `{"code": "Patient"}`.

- [ ] **Step 1: Write `examples/clinic.vz.json`** from `examples/clinic.py`: `Patient` declared under `entities`, the two Source factories and the priority rules as `{"code": "lambda ..."}` with the same text as the `.py`.

- [ ] **Step 2: Write the failing tests** in `tests/modelfile/test_code.py`. Reuse `rows`, `ROOT` from `test_build.py` (move them to `tests/modelfile/conftest.py` or import them).

```python
def test_clinic_file_gives_the_same_rows_as_python():
    py = runpy.run_path(str(ROOT / "examples/clinic.py"))["model"]
    assert rows(load(ROOT / "examples/clinic.vz.json"), 2000) == rows(py, 2000)

def doc_with(**block1):   # MM1 with the queue block changed, plus optional top-level code
    ...

def test_code_block_names_are_seen_by_fields():
    doc = mm1(code="MEAN = 2.0\ndef gap(e, t, rng):\n    return rng.expovariate(1 / MEAN)\n")
    doc["blocks"][0]["interarrival"] = {"code": "gap"}
    assert any(r["kind"] == "create" for r in rows(build(doc), 50, reps=1))

def test_a_constant_is_code_in_a_number_field():
    doc = mm1(code="CAP = 1\n"); doc["blocks"][2]["capacity"] = {"code": "CAP"}
    assert build(doc).blocks["server"].capacity == 1

def test_syntax_error_in_code_block_is_located():
    with pytest.raises(ModelFileError) as e:
        build(mm1(code="X = 1\ndef broken(:\n"))
    assert e.value.problems[0]["where"] == "code: line 2"

def test_field_errors_are_located_and_all_reported():
    doc = mm1()
    doc["blocks"][1]["accept"] = {"code": "no_such_name"}
    doc["blocks"][2]["delay"] = {"code": "1 +"}
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert {p["where"] for p in e.value.problems} == {"queue.accept", "server.delay"}

def test_on_full_port_reroutes():
    doc = mm1()
    doc["blocks"][1].update(capacity=1, on_full={"port": "done.inp"})
    m = build(doc)
    assert m.blocks["queue"].on_full is m.blocks["done"].inp

def test_on_full_port_to_a_missing_block_is_a_problem():
    doc = mm1(); doc["blocks"][1]["on_full"] = {"port": "nowhere.inp"}
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert e.value.problems[0]["where"] == "queue.on_full"

def test_two_builds_share_nothing():
    doc = mm1(code="SEEN = []\n", entities=[{"name": "Job", "attrs": {"size": 1}}])
    doc["blocks"][1]["on_enter"] = {"code": "lambda e, b: SEEN.append(e.id)"}   # match Block.on_enter's real arity
    a, b = build(doc), build(doc)
    ra = rows(a, 50, reps=1)
    assert rows(b, 50, reps=1) == ra and rows(a, 50, reps=1) == ra

def test_header_shows_the_code_text():
    doc = mm1(); doc["blocks"][1]["accept"] = {"code": "lambda e, b: True"}   # match accept's real arity
    graph = build(doc).run(until=5).meta["graph"]
    assert next(b for b in graph["blocks"] if b["id"] == "queue")["accept"] == "lambda e, b: True"
```

Before writing the two lambdas marked "real arity", read how `Block` calls `on_enter` and `accept` and use that signature.

- [ ] **Step 3: Run.** `uv run pytest tests/modelfile/test_code.py -q`. Expected: FAIL (code values rejected or unresolved).

- [ ] **Step 4: Implement** the namespace, the `code` block, code and port resolution, `vz_source`, and the `_jsonable` line.

- [ ] **Step 5: Run.** `uv run pytest tests/modelfile tests/golden tests/determinism -q`. Expected: all PASS.

- [ ] **Step 6: Commit.** `git add -A src/vz tests/modelfile examples && git commit -m "modelfile: logic as Python text (code block, code fields, reroute ports); header shows the text"`

---

### Task 4: CLI

**Files:**
- Modify: `src/vz/cli.py` (`load_model`, `cmd_run`, the `run` subcommand's arguments)
- Create: `tests/modelfile/test_cli.py`

**Interfaces:**
- Consumes: `load`, `ModelFileError`, `Model.run_defaults`.
- Produces: `vz run model.vz.json [flags]`.

**Behavior:**
- `load_model(path)`: a path ending `.json` goes to `modelfile.load`; anything else is unchanged.
- `--until`, `--reps`, `--warmup` default to `None`. Each resolves as: the flag if given, else `model.run_defaults`, else the old default (`1000.0`, `1`, `0.0`). The `.py` path has empty `run_defaults`, so its behavior is unchanged. The table title shows the resolved values.
- A `ModelFileError` exits with status 2 (match how the CLI exits on other bad input) and prints `path:` then one `  where: message` line per problem. No traceback.
- Update the `model` argument's help to `python file defining a module-level \`model\`, or a .vz.json model file`.

- [ ] **Step 1: Write the failing tests** in `tests/modelfile/test_cli.py`, in the style of `tests/serve/test_cli_serve.py` or the existing CLI tests (read one first for how `main` is called and output captured):

```python
def test_run_a_model_file(capsys):            # main(["run", "examples/mm1.vz.json", "--until", "200"]) prints the block table with "queue"
def test_run_defaults_from_the_file(tmp_path, capsys):   # file with run {"until": 77, "replications": 2}: title shows until=77.0 reps=2
def test_flags_win_over_the_file(tmp_path, capsys):      # same file, --until 55: title shows until=55.0 reps=2
def test_python_models_keep_their_defaults(capsys):      # main(["run", "examples/mm1.py"]): title shows until=1000.0 reps=1 warmup=0.0
def test_a_bad_file_lists_every_problem(tmp_path, capsys):  # two problems in: SystemExit, both "where: message" lines printed, "Traceback" absent
```

Write each body with real assertions on the captured output.

- [ ] **Step 2: Run.** `uv run pytest tests/modelfile/test_cli.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run.** `uv run pytest tests/modelfile tests/unit -q` and `uv run vz run examples/mm1.vz.json --until 5000 --warmup 500 --reps 10`. Expected: PASS; the table matches `uv run vz run examples/mm1.py --until 5000 --warmup 500 --reps 10` number for number.

- [ ] **Step 5: Commit.** `git add -A src/vz tests/modelfile && git commit -m "cli: vz run takes a .vz.json model; run defaults come from the file, flags win"`

---

### Task 5: The proof, and the docs

**Files:**
- Create: `examples/assembly.vz.json`, `examples/dogfood/{hospital_ed,call_center,inventory_sS,warehouse}.vz.json`, `tests/modelfile/test_pairs.py`
- Modify: `tests/modelfile/test_build.py` and `test_code.py` (drop the three pair tests now covered), `README.md`, `AGENTS.md` (layout row for `src/vz/modelfile.py`, a commands line), the spec's Status line and a "Built" section, `BUILD-LOG.md`

**Interfaces:**
- Consumes: `load` (Tasks 2 and 3).

**How to write each file:** keep every id and the order blocks and pools are added in the `.py`. Module-level constants, tables, helper functions, and Custom generators go into `code` with the same bodies; where the `.py` reads a Python variable for a block, pool, or var (`dock.contents`, `on_hand.add(..)`, `svcs[g]`), the `code` reads `model.blocks["dock"]`, `model.vars["on_hand"]`, `model.blocks[f"answer_{g}"]`. Entity classes whose attributes are all `traced` go under `entities`; any other class stays in `code`. A throwaway script to draft the JSON is fine; do not commit it.

- [ ] **Step 1: Write the failing test** in `tests/modelfile/test_pairs.py`

```python
PAIRS = [("examples/mm1", 500), ("examples/assembly", 2000), ("examples/clinic", 2000),
         ("examples/dogfood/factory_line", 3000), ("examples/dogfood/hospital_ed", 3000),
         ("examples/dogfood/call_center", 3000), ("examples/dogfood/inventory_sS", 500),
         ("examples/dogfood/warehouse", 3000)]

@pytest.mark.parametrize("stem,until", PAIRS, ids=lambda v: str(v).split("/")[-1])
def test_file_gives_the_same_rows_as_python(stem, until):
    py = runpy.run_path(str(ROOT / f"{stem}.py"))["model"]
    assert rows(load(ROOT / f"{stem}.vz.json"), until) == rows(py, until)

def test_every_python_example_has_a_file():
    stems = {p.with_suffix("") for d in ("examples", "examples/dogfood") for p in (ROOT / d).glob("*.py")}
    assert stems == {ROOT / s for s, _ in PAIRS}
```

`rows` runs 2 replications. If a model's rows are few at its `until` (under 1000), raise that `until`.

- [ ] **Step 2: Run.** `uv run pytest tests/modelfile/test_pairs.py -q`. Expected: 3 pass, 5 fail (files missing), `test_every_python_example_has_a_file` passes.

- [ ] **Step 3: Write the five files**, one at a time, running its pair test after each. A mismatch means the file differs from the `.py`; find the first differing row and fix the file. If a model cannot be said in the format at all, stop and report which construct: that is a spec gap, not something to work around in the loader.

- [ ] **Step 4: Run everything.** `uv run pytest -q` and `uv run vz validate`. Expected: the earlier count (734 passed, 1 xfailed) plus the new tests, 0 failed; validate 0 FAIL.

- [ ] **Step 5: Docs.** README: a short "Model files" section with the `mm1.vz.json` content and `vz run examples/mm1.vz.json`. AGENTS.md: the layout row and command. Spec: Status `implemented`, and a "Built (decisions and deviations)" section listing anything that differs from the spec. BUILD-LOG: one entry.

- [ ] **Step 6: Commit.** `git add -A && git commit -m "modelfile: all eight example models as files, same rows as Python; docs"`
