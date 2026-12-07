# 2D Stage 3 (Shapes, Looks, JavaScript Expressions) Implementation Plan

**Goal:** a floor can carry drawn shapes, entity and unit looks, and place styles, with any property a JavaScript expression evaluated in the page each frame, and clicks that act on the replay. Ends with the hospital floor dressed by hand-written shapes and looks.

**Architecture:** shapes, looks, and styles are plain data in the space (model file, Python API, trace header). The engine never reads them, so trace rows do not change. The page compiles each expression once, builds read-only `s`, `e`, `u` views over the replay state, and draws shapes in the Floor view's canvas. Nothing is evaluated before a trust answer.

**Tech stack:** Python, TypeScript, React, Canvas 2D. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-06-2d-animation-design.md`, "Shapes, looks, and dynamic properties".

**Execution:** branch `orchestrator/vz-editor-launch/2d-stage3`, inline, one commit per task, no push.

## Global constraints

- No em or en dashes. No AI attribution in commits. Git author email harshit@hsbhandari.com.
- Trace rows are the same with and without a drawing. A space with no shapes, looks, or styles has the header it has today (the keys are absent when empty).
- Model logic stays Python (`{"code": ...}`); only drawing properties take `{"js": ...}`.
- No new dependency. `ponytail:` on each deliberate shortcut.
- `uv run pytest -q`, `npm --prefix ui run test`, `npm --prefix ui run build`, `npm --prefix ui run e2e` stay green.

## The shape model (decided here)

```json
"space": {
  "shapes": [{"kind": "rect", "id": "bed1", "x": 38, "y": 25, "w": 2, "h": 1, "fill": {"js": "..."}}],
  "looks": {"entities": {"Patient": {"shapes": [...], "face": true, "on_click": "view.open(e)"}},
            "pools": {"doctors": {"shapes": [...]}}},
  "places": [{"id": "waiting", "kind": "area", "style": {"fill": "#eef", "stroke": "#99c", "label": "Waiting", "visible": true}}]
}
```

- Kinds: `line` and `polyline` (`points`, relative to `x`, `y`; `closed`), `rect` (`w`, `h`, `radius`; `x`, `y` its top left), `oval` (`w`, `h`; `x`, `y` its centre), `text` (`text`, `size`, `align`: left, center, right), `image` (`file`, `w`, `h`), `chart` (`of`: one of `{"block"}`, `{"pool"}`, `{"out"}`, `{"var"}`; `w`, `h`), `group` (`shapes`).
- Every shape: `id` (optional, for messages), `x`, `y`, `rotation` (degrees), `scale`, `opacity`, `visible`, `fill`, `stroke`, `stroke_width`, `z`, `repeat`, `on_click`.
- Lengths are in the space's unit and scale with the zoom; `stroke_width` is in screen pixels.
- `z`: below 0 draws under the built-in floor; 0 up to 100 over it and under the figures; above 100 over the figures. Default 0.
- A look's shapes are placed relative to the figure (or unit), which is at (0, 0); `face: true` turns them to the heading.
- Python: module functions in `vz.space` that return shape dicts (`rect`, `oval`, `line`, `polyline`, `text`, `image`, `chart`, `group`) and `js(text)`; `Space.draw(*shapes)`, `Space.look(entity=None, pool=None, *, shapes, face=False, on_click=None)`, and `style=` on `point`, `area`, `line`.
- One checker, `shape_problems(shape, where) -> list[(where, message)]` in `space.py`, used by `Space.draw` (raises) and by the model file's static check (reports).

## Decisions this plan makes beyond the spec

- **The trust answer is one per file,** shared with Run's: a file already trusted to run Python is trusted to draw. A file with JavaScript and no Python asks when its floor first shows. `vz serve` asks once per tab.
- **`image` shapes are accepted and checked but drawn as an outlined box** until stage 4, which brings the route that serves a picture from the model's folder.
- **`chart` shapes** read the existing `/api/series` route, once per replication.
- **`u` has no attributes** beyond `index`, `pool`, `busy`, `holder`, `failed`: the trace records none for a unit.
- **The replay state's `ent` grows two fields,** `created` and `since`, in both mirrors, so `e.since` and `e.created` survive a scrub.
- **`view.select(id)`** works in `vz edit` (goes to the Edit tab with that block selected) and does nothing in `vz serve`.

## Review focus

1. An expression that throws, or returns the wrong kind: its shape is marked, the default is drawn, the rest plays on.
2. Nothing is evaluated before the trust answer, and a "no" keeps defaults for the tab.
3. A scrub backward: `e.since`, `e.created`, and every `s` value match a forward play to the same time.
4. A file with shapes but junk in them (`{"js": 5}`, unknown kind, `repeat: -1`): the static check names the place, never raises.
5. A model with a drawing gives the same trace rows as the same model without it.

---

### Task 1: Shapes, looks, and styles in the space (Python)

**Files:** `src/vz/space.py`, `src/vz/modelfile.py`; tests `tests/unit/test_shapes.py`, `tests/modelfile/test_space_file.py`.

- [ ] Tests: each builder's dict; `draw` refuses an unknown kind, a non-string `js`, a negative `repeat`, a wrong-typed property; `to_json` round trip through `from_json`; a space with nothing drawn has today's JSON; `problems` reports each bad shape, look, and style by path and never raises on junk; a model with and without a drawing gives equal rows.
- [ ] Implement. Commit: `space: shapes, looks, and place styles, with js() for any property`.

### Task 2: `created` and `since` in the replay state

**Files:** `src/vz/serve/state.py`, `ui/src/replay.ts`, their tests; regenerate `floor.json`.

- [ ] `ent[k] = [type, attrs, created, since]`; `since` moves on `enter` and `unbatch`. Commit: `replay state: when an entity was created and entered its block`.

### Task 3: Expressions and the run's views (TypeScript, no DOM)

**Files:** `ui/src/floor/expr.ts`, `ui/src/floor/run.ts`, tests.

```ts
compile(text: string, names: string[]): (...args) => unknown   // cached; strict; page names shadowed
runView(meta, state, t, scene): S        // s.t, s.block(id), s.pool(id), s.var(name), s.out(id)
entityView(s, figure): E                 // attrs by name, id, type, block, x, y, heading, since, created, blocked, walking, holding
unitView(s, unit): U                     // index, pool, busy, holder, failed
```

- [ ] Tests on the floor fixture at a known row: `s`, `e`, `u` hold what the spec says; a syntax error and a throw are caught; `window`, `document`, `fetch` are not reachable by name.
- [ ] Commit: `floor: JavaScript expressions and the s, e, u views`.

### Task 4: Drawing shapes, looks, styles, clicks, and trust

**Files:** `ui/src/floor/shapes.ts` (resolve a property, draw a shape tree, collect hit regions and errors), `ui/src/floor/Floor.tsx`, `ui/src/App.tsx`, `ui/src/edit/Editor.tsx` (trust key, `view.select`), `ui/src/index.css`; tests `ui/src/floor/shapes.test.ts`.

- [ ] Tests (a recording fake canvas): each kind draws; constant and `js` properties; `repeat` with `i`; a throwing property marks the shape and uses the default; nothing evaluated when not trusted; `z` order; a look replaces the built-in figure.
- [ ] The view: shapes by `z`, looks, place styles, an error mark with its message on hover, `on_click` with `view` (`open`, `chart`, `select`, `seek`, `speed`, `play`, `pause`), the trust question.
- [ ] Commit: `Floor view: shapes, looks, expressions, and clicks`.

### Task 5: The dressed hospital, the browser test, docs, the full check

- [ ] `examples/dogfood/hospital_floor.py` and `.vz.json`: beds drawn on the treatment spots and coloured by use, a title, live counts as text, a patient look coloured by acuity that reddens with waiting, staff looks. Rows unchanged (`tests/modelfile/test_pairs.py`).
- [ ] Browser test: run the hospital floor, accept, see a shape count above 0 on the canvas (`data-shapes`), click a patient, the drawer opens.
- [ ] Spec "Built: stage 3", `README.md`, `AGENTS.md`, `BUILD-LOG.md`; the four checks; a look in a browser.
- [ ] Commit, then stop for Harshit's look.
