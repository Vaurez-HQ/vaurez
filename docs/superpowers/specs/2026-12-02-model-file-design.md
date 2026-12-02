# vz model file: design spec (Phase 3a)

Date: 2026-12-02
Status: implemented (2026-12-02, branch canvas-model-file); plan `docs/superpowers/plans/2026-12-02-model-file.md`
Builds on: `docs/superpowers/specs/2026-11-30-vz-core-design.md` (roadmap item 3), `docs/canvas/phase3-map.md` (the whole Phase 3 map)

## Intent

Phase 3 is the visual canvas: an AnyLogic-style editor. It is too big for one build, so it is split in three (map, "Proposed split"). This spec is the first: the file a canvas model lives in, and the loader that turns it into the same `Model` the Python API builds. No UI here.

It comes first because every later part depends on it. The editor (3b) edits this file. The Run button (3c) runs it. And writing the format forces the hard question, how a model says its logic, before any screen is drawn.

## Goals

- A model is one JSON file, `name.vz.json`: blocks, connections, pools, vars, entity types, parameters, logic, canvas positions, run settings.
- `vz run model.vz.json` works like `vz run model.py`.
- Everything the Python API can build, the file can say. Proof: the five dogfood models and the three examples, rewritten as files, give the same trace rows as their `.py` versions on the same seed.
- A catalog: one table describing every block type, its fields, and each field's kind. The loader checks files against it. The editor (3b) will build its palette and panels from it.
- Every problem in a file is reported with the block and the field (`door.choose: ...`), all problems at once, never a silent wrong model.

## Non-goals (later)

- Any UI (3b, 3c).
- Writing a `.vz.json` from a Python-built model. Its lambdas cannot be turned back into text safely. `.py` models stay as they are.
- A no-code rule builder for logic (see Calls).
- Experiments, sub-flows, time units, custom dashboards (map, unknowns 8 to 11).

## Anti-goals

- A file model that runs differently from the same model in Python.
- A typo in a field name or a value that is skipped without a word.
- A second engine path. The loader only calls the public API (`Model`, `add`, `connect`, `var`).

## Constraints

- No engine change. Seeds stay byte-identical for `.py` models.
- No new dependency. Checking is done against the catalog, not a JSON Schema library.
- Desktop rules from the core spec hold: the file is read and written by the backend.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Declarative only: no code in the file | safe to open; cannot say the hospital ED, the call center, the warehouse, or the inventory model. Fails the proof |
| **B (picked)** | One JSON file; logic is Python text inside it | says everything the API can; one file to save, send, and open; opening a stranger's file runs their code |
| C | JSON for structure, a `.py` file beside it for logic | logic edits well in an IDE; two files that must travel together, and the editor cannot own the model alone |

Harshit decided on a JSON model file on 2026-12-02. Logic as Python text inside it is my call (see Calls).

## Design

### The file

```json
{
  "vz_model": 1,
  "name": "hospital_ed",
  "seed": 1,
  "run": {"until": 10000, "warmup": 0, "replications": 2},
  "entities": [{"name": "Patient", "attrs": {"acuity": 3, "labs": false}}],
  "vars": [{"name": "on_hand", "initial": 50}],
  "code": "TREAT = {1: dist.tri(30, 60, 120)}\n\ndef new_patient(rng):\n    ...",
  "pools": [
    {"id": "doctors", "schedule": [[0, 3], [480, 5], [960, 4]], "period": 1440},
    {"id": "resus_bays", "capacity": 2}
  ],
  "blocks": [
    {"id": "arrivals", "type": "Source", "x": 0, "y": 120,
     "interarrival": {"dist": "expo", "args": [10.0]},
     "entity": {"code": "new_patient"}},
    {"id": "door", "type": "SelectOutput", "x": 220, "y": 120,
     "choose": {"code": "lambda p, b: 0 if p.acuity == 1 else 1"}, "n": 2},
    {"id": "resus", "type": "Service", "x": 440, "y": 40,
     "resources": {"doctors": 1, "nurses": 1, "resus_bays": 1},
     "delay": {"dist": "tri", "args": [30, 60, 120]}, "priority": 100, "preempt": true}
  ],
  "connections": [{"from": "arrivals", "out": "out", "to": "door", "in": "inp"}]
}
```

- `vz_model` is the format version. An unknown version is refused.
- A block's keys are `id`, `type`, optional `x` and `y`, and the constructor's parameters under their Python names. A key left out takes the Python default.
- `run` holds the defaults for until, warmup, and replications. Command line flags win over it.

### Values

| In the file | Becomes |
|---|---|
| number, string, true or false, null, list | the same Python value |
| `{"dist": "expo", "args": [10.0]}` | `dist.expo(10.0)`; any of the ten distributions |
| `{"rate_schedule": [[0, 0.5], [480, 0]], "period": 1440}` | `dist.rate_schedule(...)` |
| a pool id, in a field the catalog marks as a pool | that pool |
| `{"doctors": 1, "nurses": 2}` in `resources`; a list of those in `alternatives` | pools with quantities |
| `{"code": "..."}`, in any field | the value of that Python expression (a rule, a helper's name, or a constant such as `DAY`) |
| `{"port": "overflow.inp"}`, in `on_full` | that block's input port (reroute when full) |
| an entity type name, in a field the catalog marks as an entity factory | that class |

### Logic

Two places hold Python:

1. **`code`**, one block of Python for the whole model: constants, tables, helper functions, Custom block generators. It is the same thing as AnyLogic's "additional class code".
2. **`{"code": "..."}`** in any field: one Python expression. Its value is passed to the constructor as it is. So a rule is `lambda p, b: 0 if p.acuity == 1 else 1`, and a helper is used by its name, `new_patient`.

Both see: `model`, everything `from vz import *` and `from vz.blocks import *` give (`dist`, `Entity`, `traced`, the block classes), the entity types by name, and the names the `code` block defines. Blocks, pools, and vars are reached as `model.blocks["id"]`, `model.pools["id"]`, `model.vars["name"]`.

Because an expression gives the exact object the Python API would get, the engine's own rules (the rng passed by arity, the checks in each constructor) apply unchanged. That is what makes the same-rows proof possible.

### Entity types

`entities` declares types without code: a name and attributes with defaults. Each attribute is traced. `{"name": "Patient", "attrs": {"acuity": 3}}` is the same as

```python
class Patient(Entity):
    acuity = traced(3)
```

A Source's `entity` is a type name (every entity starts with the defaults) or a `code` factory (attributes drawn at random).

### Build order

1. Check the document against the catalog. Collect every problem.
2. Make the `Model`, the vars, the entity types.
3. Run the `code` block.
4. Make the pools, then the blocks, then the connections. A constructor's own error is caught and reported under that block.

### The catalog

One Python table, `vz.modelfile.CATALOG`: for each block type and for pools, the fields, each with its kind (number, time, choice and its options, flag, pool, pools with quantities, entity factory, code, list). Code is allowed in every field. Defaults are read from the constructor signatures, not repeated. A test fails if a constructor gains a parameter the catalog lacks.

### API and CLI

- `vz.modelfile.problems(doc) -> list` of `{"where": "door.choose", "message": "..."}`. It checks the document against the catalog and runs no code. The editor will call this.
- `vz.modelfile.build(doc) -> Model` and `load(path) -> Model`: raise `ModelFileError` (a `SimError`) holding every problem, from the check and from building (a constructor's refusal, code that fails).
- `vz run`: a path ending `.json` goes through `load`.
- The trace header's graph shows a code field as its text, so a replay can show the rule.

### Proof and tests

- `examples/*.vz.json` and `examples/dogfood/*.vz.json` sit beside the `.py` files. A test runs each pair on the same seed and compares every trace row.
- One test per value kind, per problem kind (unknown key, unknown type, bad pool id, bad code, wrong version, constructor error), and the catalog-covers-constructors test.

## Calls I made (correct any)

- **Logic is Python text, written by someone who can write one line of Python.** The first user of the editor is an analyst of the kind who uses AnyLogic today, where fields take Java. A no-code rule builder can be added later on top: it would write these same expressions. Cost if wrong: a non-programmer cannot build a model with rules until that builder exists.
- **A field's code is a whole expression (`lambda p, b: ...`), not a bare body.** One mechanism, exact. The editor may hide the `lambda` part in 3b. Cost if wrong: uglier files, no change in what can be built.
- **Custom blocks live in the `code` block** and a Custom block names its generator. Cost if wrong: none for 3a; 3b decides how to edit them.
- **Opening a file runs its code**, same trust as `vz run model.py`. The warning for a stranger's file belongs to the app (3b). Cost if wrong: none on the command line.
- **One-way.** Files load into models; models do not save to files. The editor edits the JSON document itself.
- **Random attributes at creation need a `code` factory for now.** A no-code "attribute drawn from a distribution" needs a decision about distributions over choices; it is unknown 3 in the map and fits 3b.
- **Extension `.vz.json`**, module `src/vz/modelfile.py`, version key `vz_model`.
- **Positions are optional.** A file without them is laid out automatically, as the replay does now.

## Left to the builder

- The catalog's exact shape.
- How problems from `code` (a syntax error, a name that does not exist) are worded and located.
- Whether the dogfood JSON files are written by hand or with a throwaway script.

## Built (decisions and deviations)

- **The proof holds.** All eight models (`examples/{mm1,clinic,assembly}` and the five dogfood models) have a `.vz.json` beside the `.py`. `tests/modelfile/test_pairs.py` runs each pair for 2 replications and compares every trace row; a second test fails when the `.py` examples and the `PAIRS` list differ, so a new `.py` example must get a file and a row. No model needed a construct the format lacks.
- **Ports are looked up by name** in a block's `inputs` and `outputs`, not by attribute. Connections use the names `Model.graph()` writes: `out0`, `out1`, `timeout_out`, `clones_out`.
- **Pools with quantities.** `resources` is a pool id or `{pool id: quantity}`; a Python list of pools `[a, b]` is `{"a": 1, "b": 1}` in the same order. `alternatives` is a list of those.
- **Code is field-level.** A list mixing plain items and code is one `{"code": "[...]"}` for the whole field (call center's `where`).
- **A required field with no value** is `{"code": "None"}`: `null` stands for the Python default only where that default is `None`. A Custom block with only a `start` generator says `"process": {"code": "None"}`.
- **Var initial values are numbers**, not code.
- **What `code` can reach when it runs.** Vars exist (inventory binds `model.vars[...]` at the top of `code`); pools and blocks do not yet, so `code` reaches them inside functions, at run time (`model.blocks["dock"]`, `model.pools["agents"]`). A `.py` model that builds blocks in a loop (call center) is written out block by block.
- **Entity types.** `entities` takes types whose attributes are all traced. A class with an untraced attribute (inventory's `Customer.filled`) is written in `code`.
- **Names refused.** Entity attribute names that shadow engine names (`id`, `block`, `held`, ...), and entity type names that are Python keywords or shadow a namespace name (`model`, `dist`, a block class), are problems.
- **Numbers** are type-checked by the static check and range-checked by the constructor at build. A number must be finite (`NaN` and infinities are refused, in a file or in a document built in memory).
- **Ids are Python identifiers**, not keywords, for blocks and pools alike. So a port reference has exactly one dot: `"block.port"`.
- **Strict JSON.** `load` refuses a duplicate key (the last one would win silently) and the non-standard constants `NaN`, `Infinity`, `-Infinity`. A UTF-8 byte order mark is fine.
- **Entity attr defaults** are a number, string, bool, `null`, or a list of those. An object is refused: a default is never code or a distribution.
- **Run values are range-checked:** `until` > 0, `warmup` >= 0 and below `until` when both are given, `replications` an int >= 1.
- **Dist args are checked:** each is a number and the count matches the distribution (`tri` takes 3); `empirical` takes one non-empty list of numbers.
- **A build never changes the document**, and `code` may not redefine a declared entity type. Any exception from the document's code, including `SystemExit`, is a located problem.
- **Header text.** A callable's text reaches the trace header only for callables the document itself made, not for shared vz objects. The proof compares rows, not headers.
- **CLI.** A bad model file exits `vz run` with status 1, like a bad `.py` model. The CLI tests are in `tests/modelfile/test_run_cli.py`.
