# Editor Widgets (3b slice 2) Implementation Plan

**Goal:** every field in the editor has a real widget; nothing is typed as JSON.

**Architecture:** the same as slice 1. Widgets are pure views over the document value: each shows a value and writes a new one. A value whose shape a widget does not know still falls back to JSON text and is never rewritten. The distribution preview is sampled by the server from the engine's own distributions, so no formula is copied into TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-02-editor-design.md` (the slice 2 column of the fields table, and "Format additions").

**Execution:** inline, on branch `canvas-editor`.

## Global constraints

Those of slice 1 (`docs/superpowers/plans/2026-12-02-editor-shell.md`).

## Calls made here

- **No code editor library.** The code box stays a text area: monospace, Tab indents, grows with the text, the syntax error and its line under it. Cost if wrong: no syntax colours; CodeMirror is the upgrade and touches one component.
- **The editor writes `code` as a list of lines** when the code is edited. A file whose code is one string keeps it until then.

## Review focus

1. A widget shown a value of an unknown shape: JSON text, no rewrite.
2. A pool that was deleted but is still referenced: shown, and removable, in the pickers.
3. `code` as a list: `vz run`, the check, and line numbers in errors agree with the string form.
4. The preview for parameters the distribution refuses (`expo(0)`): a message, not a crash.
5. The eight example files still check clean and give the same rows.

---

### Task 1: format additions and the preview (Python)

**Files:** `src/vz/modelfile.py`, `src/vz/serve/edit.py`; tests `tests/modelfile/test_additions.py`, `tests/serve/test_edit.py`.

- `code` is a string or a list of strings (lines, joined with a newline). A list holding anything else is a problem at `code`.
- `notes`: an optional top-level string, ignored by the build.
- `null` for a Custom block's `process` (a block that only has `start`).
- `modelfile.sampler(value) -> Dist`: the distribution for a `{"dist", "args"}` value; `ValueError` with the check's message for anything else.
- `POST /api/preview` with a time value: `{"bins": [24 counts], "lo", "hi", "mean"}` from 2000 samples on a fixed seed, `hi` at the 99th percentile; `{"error": message}` when the value is not a distribution or the distribution refuses its parameters.

### Task 2: widgets (TypeScript)

**Files:** `ui/src/edit/Widgets.tsx` (new), `ui/src/edit/Fields.tsx`, `ui/src/edit/Panel.tsx`, `ui/src/edit/values.ts` (new, pure) with `values.test.ts`.

Pure helpers in `values.ts`, each tested: `asPoolList`, `asQuantities` (an id or an object to ordered `[id, qty]` rows, null for an unknown shape), `fromQuantities`, `asPairs`, `inputPorts(ports, self)`, `codeText` and `codeLines`.

| Field | Widget |
|---|---|
| pools (`Release.resources`, `Wait.signal_on`), `release` as a list | a checkbox per pool |
| quantities | rows of pool and quantity, add and remove |
| alternatives | a quantities editor per option, add and remove an option |
| `on_full` | block, drop, or reroute to an input port picked from a list |
| list (`probs`) | number rows with their sum |
| schedule, rate schedule | a two-column table |
| failures | two time widgets, behind a switch |
| time | as slice 1, plus the rate schedule and a preview of the distribution |
| vars | name and initial value rows |
| entity types | a card per type: name, attribute rows |
| code | text area that indents with Tab and grows; model `code` shown joined, written as lines |
| notes | text area in the model panel |

### Task 3: proof and docs

Browser run on the hospital ED and call center files: every field shows a widget, no JSON box; edit one of each kind, save, `vz run`. Spec "Built: slice 2", BUILD-LOG.
