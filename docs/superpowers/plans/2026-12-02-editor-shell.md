# Editor Shell (3b slice 1) Implementation Plan

**Goal:** `vz edit model.vz.json` opens a screen where a model can be built, checked, and saved without typing JSON.

**Architecture:** The editor's state is the JSON document. Python owns the facts (fields, ports, the check) and serves them; TypeScript holds pure document edits, a history of documents, and the React Flow canvas. No code from the document is ever run.

**Tech stack:** FastAPI (the `serve` extra), React 19, `@xyflow/react`, vitest. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-02-editor-design.md`

**Execution:** inline, on branch `canvas-editor` (off `canvas-model-file`).

## Global constraints

- No em or en dashes. No AI attribution in commits. `ponytail:` comments on deliberate shortcuts.
- `.py` models and the eight `.vz.json` files keep identical trace rows (`tests/modelfile/test_pairs.py`).
- The editor server runs no document code: `compile` only.
- A value the editor does not understand is never rewritten.

## Review focus

1. A save over a file changed on disk: 409, nothing written.
2. A document that is not well formed (a block that is not an object, a missing `blocks` key): the check and the screen do not crash.
3. Rename when the id is used in `alternatives`, `release`, `on_full` ports: every reference follows.
4. A request from another origin: refused.
5. Opening and saving an example file untouched: `vz run` gives the same rows.

---

### Task 1: catalog facts in `src/vz/modelfile.py`

**Files:** modify `src/vz/modelfile.py`; test `tests/modelfile/test_describe.py`.

**Produces:**
- Pools accept optional numeric `x`, `y` (checked like a block's, skipped at build).
- `ports(item: dict) -> tuple[list[str], list[str]]`: input and output names from settings alone. Source has no input, Sink no output; SelectOutput has `out0..` from `len(probs)` or `n`; Custom has `inp`/`out` for one, `in0..`/`out0..` otherwise; Queue, Seize, Service, Wait add `timeout_out` when `timeout` is set; Split adds `clones_out`. A count given as code gives no ports. Never raises on a malformed item.
- `describe() -> dict`: `{"types": {name: [{"name", "kind", "options", "default", "required", "shared"}]}, "dists": {name: [param names]}}`. Own fields first, shared block fields last. Defaults JSON-safe (`inf` as the string `"inf"`, a class default as its name).

**Tests:**
- `test_ports_match_the_built_blocks`: for each of the eight example files, `ports(item)` equals the built block's `inputs` and `outputs` names.
- `test_ports_never_raise`: items with wrong-typed `n`, `probs`, `inputs`, a missing type.
- `test_describe_covers_the_catalog`: every type and field present, JSON-serializable, `Source.interarrival` required, `capacity` shared.
- `test_pool_positions`: a pool with `x`, `y` builds; `x: "a"` is a problem.

### Task 2: the editor server and `vz edit`

**Files:** create `src/vz/serve/edit.py`; modify `src/vz/cli.py`; tests `tests/serve/test_edit.py`.

**Produces:**
- `check(doc) -> {"problems": [...], "ports": {id: {"inputs": [...], "outputs": [...]}}}`: `problems(doc)`, plus syntax errors (`code: line N`, `block.field`), plus `block.port: not connected`, `connections[i].out|in: X has no port ...`, `connections[i]: X.out is already connected`.
- `create_app(path: Path, static_dir, host=None) -> FastAPI` with `GET /api/model`, `POST /api/check`, `PUT /api/model` (409 on a stale stamp unless `force`), the host allow-list, and a refusal of requests whose `Origin` is another site.
- `read(path) -> dict`: the document, or a new empty one for a missing path; raises `ModelFileError` for a file that is not a JSON object.
- `vz edit PATH [--port 8766] [--host 127.0.0.1] [--open]`.

**Tests:** open an example; open a missing path (empty model, no file made); check reports a syntax error, an unconnected output, a bad port, a double connection; check survives malformed documents; save then reload round trips; stale stamp gives 409 and leaves the file; `force` overwrites; another origin gets 403; `vz edit` on a non-JSON file exits 1 with the reason.

### Task 3: document edits in `ui/src/edit/doc.ts`

**Files:** create `ui/src/edit/doc.ts`, `ui/src/edit/doc.test.ts`.

**Produces (all pure):** `newId(doc, type)`, `addBlock(doc, type, x, y)`, `addPool(doc, x, y)`, `remove(doc, ids)`, `rename(doc, old, id)`, `connect(doc, from, out, to, inp)`, `disconnect(doc, from, out)`, `setField(doc, id, key, value)` (undefined clears), `move(doc, positions)`, `setTop(doc, key, value)`, and `History` helpers `commit`, `undo`, `redo`.

**Tests:** one per function, plus rename following connections, `resources`, `alternatives`, `release`, `signal_on`, and `on_full` ports; connect replacing an existing connection; remove dropping a block's connections and keeping a pool's references.

### Task 4: the screen

**Files:** create `ui/src/edit/Editor.tsx`, `Canvas.tsx`, `Nodes.tsx`, `api.ts`; modify `ui/src/main.tsx`, `ui/src/index.css`.

- `main.tsx` asks `/api/model`; the editor when it answers, the replay otherwise.
- Top bar, palette (drag or click), canvas (move, connect, delete, select), problems list, debounced check, save with the stale-file prompt, undo and redo (buttons and keys), unsaved-edits warning on unload, auto layout for a file with no positions.

### Task 5: the settings panel

**Files:** create `ui/src/edit/Panel.tsx`, `ui/src/edit/Fields.tsx`.

- Block or pool: id, type, own fields, shared fields in a closed group, each with the slice 1 widget and a code toggle, the field's problems under it.
- Model: name, seed, run, vars, entity types, code.

### Task 6: proof and docs

- By hand: build mm1 from an empty file, save, `vz run`; open and save each example untouched in a copy, compare rows.
- README section, AGENTS.md rows, spec "Built" section, BUILD-LOG entry.
