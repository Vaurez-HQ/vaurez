# vz editor: design spec (Phase 3b)

Date: 2026-12-02
Status: approved in discussion 2026-12-02 (screen layout, pools on the canvas, three slices); slice 1 built 2026-12-02 on branch `canvas-editor`, plan `docs/superpowers/plans/2026-12-02-editor-shell.md`
Builds on: `docs/superpowers/specs/2026-12-02-model-file-design.md` (3a), `docs/canvas/phase3-map.md` (parts B, C, D), `docs/canvas/model-file-followups.md`

## Intent

The screen where someone builds a `.vz.json` without typing JSON: a palette, a canvas, a settings panel for the thing selected, and the model's own settings. It edits the file 3a defined and nothing else. Running the model from the screen is 3c.

## Goals

- `vz edit model.vz.json` opens the editor on that file. A path that does not exist starts an empty model, written on the first save.
- Every block type and every field in `CATALOG` can be set from the screen. Nothing needs a text editor.
- Problems show while editing, on the block and in a list, before any run.
- Save writes a file `vz run` accepts. Opening and saving a file without touching it changes nothing in it but layout positions it lacked.
- Undo and redo cover every edit.

## Non-goals (later)

- Run, progress, results, and the Edit and Replay switch (3c).
- A rule builder without code, sub-flows, time units, experiments (map, unknowns 1, 8 to 10).
- Opening `.py` models.
- A file browser, recent files, several models open at once. One process edits one file.

## Anti-goals

- An edit the user did not make. The editor never rewrites a value it does not understand: an unknown or malformed value stays as it is and shows as a problem.
- Losing work: a save that silently overwrites a file changed on disk, or a tab closed with unsaved edits and no warning.
- Running the document's code. Opening a file in the editor is safe; the trust question starts at Run (3c).
- A second copy of the engine's rules in TypeScript. What a block's fields and ports are comes from Python.

## Constraints

- No new dependency in slices 1 and 3. React Flow (already used by the replay) is the canvas. Slice 2 may add one code editor library; that is decided in its plan.
- The server is local, same rules as `vz serve`: only this machine's host names, and no request from another site's page.
- The engine and 3a's behavior do not change, except the format additions listed below, all backward compatible.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | A hand-written panel per block type (15 panels) | each panel can be tuned; 15 places to change when a block gains a field, and they drift from the catalog |
| **B (picked)** | Panels generated from the catalog: one widget per field kind | a new field appears with no UI work; a block that deserves a special panel gets one later, as an exception |
| C | A form library driven by a JSON Schema | a new dependency and a second description of the fields beside the catalog |

For state: the editor's state is the JSON document. Every edit is a pure function from a document to a new document. Undo is the list of past documents. The alternative, a separate editor model converted to JSON on save, is a second format to keep in step, for nothing.

## Design

### The screen

```
+----------+-------------------------------+----------------+
| Palette  |  canvas                       | Settings       |
|  Source  |   [arrivals]->[door]->[resus] |  of the thing  |
|  Queue   |                  \->[triage]  |  selected      |
|  Service |   (doctors) (nurses)          |                |
|  ...     |                               |  nothing       |
|  Pool    |                               |  selected:     |
|          |                               |  the model     |
+----------+-------------------------------+----------------+
| Problems: door.choose: needs n                            |
+-----------------------------------------------------------+
```

- A top bar: the file name, a mark for unsaved edits, Save, Undo, Redo.
- **Palette:** the 15 block types and Pool. Drag one onto the canvas, or click it to add at the middle of the view.
- **Canvas:** blocks are nodes with one handle per port, named when there are several. Pools are nodes with no handles. Drag to move, drag from an output to an input to connect, Delete to remove. A node with a problem has a red edge.
- **Settings:** the selected block or pool: its id (rename), its type, then its fields. The block's own fields come first; the fields every block shares (capacity, on_full, accept, the hooks) sit in a closed group below. With nothing selected: the model (name, seed, run settings, vars, entity types, code).
- **Problems:** the list from the check. Clicking one selects its block.

### Fields

A field left empty is left out of the file and takes the Python default, which shows as the placeholder. Any field can be switched to code, a Python expression, with a small toggle.

| Kind | Slice 1 | Slice 2 |
|---|---|---|
| number, int, string | input | the same |
| flag | checkbox | the same |
| choice | select | plus the reroute target for `on_full` and the pool list for `release` |
| time | constant, or a distribution with its named parameters | plus a preview of the shape, and the rate schedule table |
| entity | select of the declared types | the same |
| code | text area | a code editor with errors in place |
| pools, quantities, alternatives | JSON text | pool pickers with quantities |
| list, schedule, failures | JSON text | tables |
| vars, entity types (model) | JSON text | tables |

JSON text in slice 1 is a stopgap so that every field is settable from day one: the text is parsed when the field loses focus, and text that is not JSON is not written.

### Editing rules

- A new block's id is its type in lower case, then `_2`, `_3` when taken. Ids are unique across blocks and pools (3a).
- Rename changes the id everywhere the document refers to it as data: connections, pool references (`resources`, `alternatives`, `release`, `signal_on`), and `on_full` ports. Code that names it (`model.blocks["old"]`) is not changed; the panel says so when the code mentions the old id.
- An output connects to one input. Connecting an output that is already connected replaces the old connection.
- Deleting a block deletes its connections. Deleting a pool leaves its references; they show as problems.
- When a setting removes a port (a timeout cleared, `n` lowered), its connections stay and show as problems. The editor does not delete what the user did not delete.
- Moving a node is one undo step, made when the drag ends.
- A file with no positions is laid out automatically on open (the replay's layout). Those positions are written at the first save.

### The check

The server checks the document after every edit (debounced) and answers with problems and each block's ports. It runs no code.

- everything `modelfile.problems` reports;
- Python syntax errors in `code` and in code fields (compiled, not run);
- an output that is not connected; a connection that names a port the block does not have; an output connected twice.

A problem is `{"where", "message"}` as in 3a. The screen maps a problem to a node by the first part of `where`.

### Ports

`modelfile.ports(item)` gives a block item's input and output port names from its settings alone, without building it. A test builds every example model and compares these names with the real blocks' ports, so the rule cannot drift from the engine.

### Server and CLI

- `vz edit PATH [--port] [--host] [--open]`, in `src/vz/serve/edit.py`, serving the same built UI as `vz serve`. The page asks the server which screen to show.
- `GET /api/model`: the path, the document, a stamp of the file on disk, and the catalog (`modelfile.describe()`: per type, its fields in panel order with kind, options, default, and whether required; the distributions and their parameter names).
- `POST /api/check`: a document in, `{problems, ports}` out.
- `PUT /api/model`: `{doc, stamp}`. Writes the file whole (a temporary file, then a rename), two-space JSON. If the file on disk no longer matches the stamp, it answers 409 and writes nothing; the screen offers Overwrite. A document with problems is still saved: work in progress must not be lost.
- A file that exists but is not a JSON object stops `vz edit` with the reason. The editor does not open what it would have to throw away.

### Format additions (backward compatible)

- Slice 1: optional `x` and `y` on pools.
- Slice 2: `code` may be a list of lines; a `notes` string; `null` for a Custom block's `process`. Each is taken up with the widget that needs it.

### Slices (one plan and one PR each)

1. **Shell.** The server, `vz edit`, the screen above, palette, drag, connect, move, delete, rename, undo, save, the check, and the slice 1 column of the fields table.
2. **Rich widgets.** The slice 2 column, and the format additions that go with it.
3. **Copy and paste, multi-select, polish.** Includes the look: this is the pass where Harshit's design notes on the running editor land.

### Tests

- Python: `ports` against the built example models; `describe` covers every catalog field; the check's three additions; the server's open, check, save, stale stamp, missing file, and other-origin refusal; `vz edit` on a bad file.
- TypeScript (vitest): every document edit as a pure function (add, remove, rename with all its references, connect and replace, set and clear a field, move), and the history.
- By hand, at the end of slice 1: build `examples/mm1.vz.json` from an empty file in the editor, save, and `vz run` it; open each of the eight example files, save untouched, and check `test_pairs` still passes.

## Calls I made (correct any)

- **The problem to node mapping reads `where`**, not a new structured path. Cost if wrong: a block whose id is a top-level key (`run`, `vars`) gets the model's problems shown on it. A structured path is the upgrade.
- **Field names are the Python names** (`on_full`, `interarrival`), not friendlier labels. They match the docs and the code a user writes. Cost if wrong: slice 3 adds a label table.
- **The static check does not find a wrong name inside a rule** (`p.acuty`). That needs the code to run, which is 3c's Run. Cost if wrong: none; it is the same today.
- **Stale file on save is detected, not merged.** Overwrite or reload.
- **`n` or a port count given as code has no known ports** until it is a number. Cost if wrong: such a block cannot be connected on the canvas; nobody has needed it yet.
- **One editor process, one file.** The app that owns projects and runs is 3c's question (map, unknown 6).

## Left to the builder

- Node size and look, the palette's order and grouping.
- The debounce time and the history depth.
- Whether the id clash on rename is refused in the field or shown as a problem.

## Built: slice 1 (decisions and deviations)

- **Checked in a real browser** (playwright-cli): MM1 built from an empty file, saved, and run with `vz run`; the hospital ED file opened, edited (rename, delete, undo, palette drag), and saved; a save over a file changed on disk refused, then overwritten on request.
- **Round trip.** The hospital ED file, opened, one node moved, and saved, is the same document plus positions, and gives the same 13,237 trace rows as the `.py` model.
- **File text.** A save writes one top-level key per line and, under `entities`, `vars`, `pools`, `blocks`, and `connections`, one object per line, so a diff shows the block that changed.
- **New blocks start valid.** A Source lands with `interarrival: 1`, a Delay with `delay: 1`, a SelectOutput with `probs: [0.5, 0.5]`, a Custom with `process: None`. A new pool has capacity 1.
- **An id clash on rename is refused in the field** (also a name that is not an identifier). A Python keyword passes the field and shows as a problem.
- **A file whose lists are not lists of objects with distinct ids is not opened on the canvas.** The page says why and lists the problems; it is fixed in a text editor.
- **Positions for a file without them** are held in the editor from the moment it opens and written with the first save. Save is off until there is an edit, so opening and closing a file never writes it.
- **Several nodes can be selected and deleted or moved together** (React Flow's own shift-click and shift-drag). The panel shows the model while more than one is selected. Copy and paste stay in slice 3.
- **Two React Flow traps met:** `useUpdateNodeInternals` returns a new function per render (as an effect dependency it loops), and the `fitView` prop did nothing here, so the canvas fits once itself when the nodes are measured.
- **Dev:** `VZ_API=http://127.0.0.1:8766 npm --prefix ui run dev` points the Vite dev server at `vz edit`.

### Left open after slice 1

- The page picks the editor or the replay by asking `/api/model` (one extra request for the replay). 3c's single app removes it.
- A timeout written as code that evaluates to `None` still shows a `timeout_out` port.
- Keyboard undo is the canvas's only outside a text box; inside one it is the text's own.
- The look is plain on purpose. Harshit's notes on the running editor go into slice 3.
