# 2D Stage 2 (Replay Floor View) Implementation Plan

**Goal:** a run of a model that has a space plays on its floor in the Replay tab: figures walk their recorded routes, stand in lines and on spots, and resource units stand at their pool or beside their holder.

**Architecture:** the replay state (Python `serve/state.py`, mirrored line for line in `ui/src/replay.ts`) gains a `floor` part, present only when the trace has a space, that says for each entity where it stands, its walk, and its slot. Everything in it is driven by rows, so the two mirrors cannot drift. A DOM-free scene function turns state plus time into figure positions; a canvas component draws them with its own pan and zoom.

**Tech stack:** Python, FastAPI (no new route), TypeScript, React, Canvas 2D. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-06-2d-animation-design.md`, "Floor view: the replay". Built-in figures only; shapes, looks, and JavaScript expressions are stage 3.

**Execution:** branch `orchestrator/vz-editor-launch/2d-animation`, inline, one commit per task, no push.

## Global constraints

- No em or en dashes. No AI attribution in commits. Git author email harshit@hsbhandari.com.
- A trace with no space replays exactly as now: its state has no `floor` key, and the four existing replay fixtures stay byte-identical.
- The page never routes. It draws the `move` row's `paths`; geometry (a point along a polyline) is the only thing computed on both sides, and a fixture made by Python pins it.
- No new dependency. `ponytail:` on each deliberate shortcut.
- `uv run pytest -q`, `npm --prefix ui run test`, `npm --prefix ui run build`, and `npm --prefix ui run e2e` stay green.

## Decisions this plan makes beyond the spec

- **A slot is taken when the walk to a place starts, not when it ends.** The spec gives the spot "on arrival". Reserving at departure makes every slot change happen at a row, so the server's snapshots and the page's state need no clock of their own, and a walker heads for a spot that is already its own. Seen on screen: a spot stays empty for the seconds its owner is walking to it.
- **The static facts the floor state needs** (which block is at which place, which places are lines) ride inside the state's `floor` part. That keeps `apply(state, row)` and `applyRow(s, r)` at two arguments, which a dozen callers use. Cost: a few hundred bytes copied per snapshot.
- **The background image waits for stage 4**, which brings the upload and the route that serves it. Stage 2 draws without one.

## Review focus

1. A trace with no space: the state has no `floor`, and Flow is the only view.
2. Scrubbing backward into the middle of a walk: the figure is at the right point of its route, and its slot is the one it had.
3. A walk cut short (`remove()` mid-walk): the figure stays where it stopped, and its slot is freed.
4. More entities at an area than spots, and more in a line than fit: none is lost, the overflow is drawn and counted.
5. A clone, a batch, and unbatched members: each is drawn where the engine says it is.

---

### Task 1: The floor part of the replay state (Python)

**Files:** Modify `src/vz/serve/state.py`. Tests: `tests/serve/test_floor_state.py`; extend `tests/serve/test_fixture.py` (a `floor` fixture from `examples/dogfood/hospital_floor.py`, 3000 rows, every 1000; `move` and `attr` join `KINDS`).

**Interfaces (produces):** `new_state(meta)["floor"]`, only when `meta["graph"]` has a `space`:

```python
{"of": {block id: place id},     # static: the placed blocks
 "lines": [place ids of kind line],  # static
 "at": {entity: place id},       # where it stands, or is walking to
 "key": {entity: number},        # when it came (or will come) to that place: the order in a line
 "slot": {entity: int},          # its slot at a place that is not a line
 "used": {place id: {slot: entity}},
 "walk": {entity: [t0, time, from, to, paths, block, cut, had]},  # cut: None, or the t it was cut short; had: the slot it left
 "ent": {entity: [type, attrs]}}
```

Entity keys are strings, as in `where`. Rules, each driven by one row:

| Row | Effect |
|---|---|
| `create` | `ent`; then arrive at the block's place. A clone (`clone_of`) copies its original's location instead; a batch with members and no placed block copies its first member's |
| `attr` | merged into `ent[k][1]` |
| `enter` a placed block | if `at[k]` is not that place: leave, then arrive there |
| `move` | leave; `walk[k]`; arrive at `to` with key `t + time` |
| `exit` from the walk's block | before `t0 + time`: `cut = t`, leave. Otherwise the walk is dropped |
| `batch` | leave (it is inside the batch) |
| `unbatch` | copy the batch entity's location |
| `destroy`, `drop` | leave; forget `walk` and `ent` |

Arrive: `at`, `key`, and, unless the place is a line, the lowest free slot. Leave: free the slot, forget `at` and `key`. Copy a location: arrive at the same place, or share the same cut walk.

- [ ] Tests for each rule on hand-made rows; `snapshot + rows == linear replay` on the hospital floor at several times; the state of a trace with no space has no `floor`.
- [ ] Implement; regenerate fixtures with `VZ_WRITE_FIXTURE=1` and check with `git status` that only `floor.json` is new.
- [ ] Commit: `replay state: where each entity stands and walks, for traces with a space`.

### Task 2: The mirror (TypeScript)

**Files:** Modify `ui/src/replay.ts`, `ui/src/replay.test.ts` (add `floor` to the parity cases).

- [ ] Add the fixture to the test; it fails. Port the rules line for line. `npm --prefix ui run test` passes.
- [ ] Commit: `replay.ts: the floor part, line for line with state.py`.

### Task 3: Geometry and the scene (TypeScript, no DOM)

**Files:** Create `ui/src/floor/geometry.ts`, `ui/src/floor/scene.ts`, their tests, and `ui/src/__fixtures__/space.json` (made by a new case in `tests/serve/test_fixture.py`: for the hospital floor, anchors of every place, and for 30 `move` rows the point at a quarter, half, and all of the walk, from `Space.xy(Space.reached(...))`).

**Interfaces (produces):**

```ts
anchor(place): Pt
routePoints(space, from, paths, to): Pt[]      // the polyline a move row's walk follows
pointAt(points, distance): Pt
slotPoint(place, index): Pt                    // a spot, then a grid cell, or a ring round a point
scene(meta, state, t): { figures: Figure[]; units: Unit[]; counts: Record<placeId, number> }
// Figure: { eid, x, y, heading, walking, blocked, type, attrs }   Unit: { pool, index, x, y, busy, failed }
```

Standing figures: at a line, in order of `key`, `spacing` apart from the head, bunched at the tail past its end; elsewhere at `slotPoint`. A figure is walking while `t < t0 + time` and the walk is not cut; a cut walk stands at the point reached. Units: idle ones at their pool's place (unit `i` on spot `i` when no block is on that place, else a grid), a busy one beside its holder, failed ones greyed at the pool's place, units past the capacity not drawn.

- [ ] Tests: the Python fixture for `anchor`, `routePoints` plus `pointAt`; line order and overflow; spots then grid; a cut walk; units idle, busy, failed, off shift.
- [ ] Commit: `floor: geometry and the scene, checked against Python's points`.

### Task 4: The view

**Files:** Create `ui/src/floor/Floor.tsx`; modify `ui/src/App.tsx` (a `Flow | Floor` switch shown when the trace has a space, Floor first), `ui/src/index.css`, `ui/e2e/editor.spec.ts`, `ui/playwright.config.ts` (also copy `examples/dogfood/hospital_floor.vz.json`).

- The floor: walls, areas as soft rooms with their name, lines as a faint track, points as a small mark, paths as light dashes, spots as rings. Pan by drag, zoom by wheel about the pointer, fit on open, a fit button.
- Figures: head and shoulders, turned to the heading; a dot when a figure would be under 5 px. Colour by entity type, or by an attribute picked from a `colour by` list (the attributes seen in `ent`). Blocked: a ring. Units: squares in the pool's colour.
- A crowded place shows its count. Hovering a place lists its blocks and how many are in each. Clicking a figure opens the entity drawer.
- The canvas carries `data-figures` (how many it drew last frame), for the browser test.
- [ ] Browser test: open `hospital_floor`, accept the trust question, Run, the Replay tab shows `Floor` selected and a canvas whose `data-figures` rises above 0 after Play; switching to `Flow` shows the flowchart nodes.
- [ ] Commit: `Replay: the Floor view`.

### Task 5: Docs and the full check

- [ ] The 2D spec's "Built" section for stage 2; `AGENTS.md` (the `ui/src/floor/` row); `README.md` (the Floor view, and drop "not drawn yet"); `BUILD-LOG.md`.
- [ ] `uv run pytest -q`; `npm --prefix ui run test`; `npm --prefix ui run build`; `npm --prefix ui run e2e`; look at the hospital floor in a browser at three zooms, scrub backward into a walk, click a figure.
- [ ] Commit, then stop for Harshit's look.
