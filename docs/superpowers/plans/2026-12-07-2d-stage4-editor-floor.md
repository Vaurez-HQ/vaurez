# 2D Stage 4 (The Editor's Floor View) Implementation Plan

**Goal:** a floor and its animation made from nothing in the browser: draw places, spots, paths, and walls, put blocks and pools on places, draw shapes and looks with any property switchable to JavaScript, and set a background picture to scale.

**Architecture:** the Edit tab gets a `Logic | Floor` switch. Floor is one canvas (the same drawing code as the replay's floor, moved into a shared module) with tools, handles, and its own pan and zoom. Every edit is a pure function on the document in `ui/src/edit/space.ts`, so undo, drafts, auto save, the check, and Run work unchanged. The settings panel shows what is selected on the floor. The server gains two routes for a model's pictures.

**Tech stack:** TypeScript, React, Canvas 2D, FastAPI. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-06-2d-animation-design.md`, "Floor view: the editor", and "Shapes, looks, and dynamic properties" for the property panel.

**Execution:** branch `orchestrator/vz-editor-launch/2d-stage4`, inline, one commit per task, no push.

## Global constraints

- No em or en dashes. No AI attribution in commits. Git author email harshit@hsbhandari.com.
- Every space edit is a pure function from a document to a new one, tested without a browser.
- A document with no `space` opens and edits exactly as now; the Floor view offers to start one.
- The editor never evaluates a drawing's JavaScript: the Floor view draws constants and defaults, and shows a `js` badge on a property that is an expression. Expressions run only in the replay, behind the trust question.
- Pictures: suffixes `png`, `jpg`, `jpeg`, `webp`, `svg` only, a size cap, never outside the served folder (`inside` stays the gate), an SVG shown only through `<img>` or a canvas.
- No new dependency. `ponytail:` on each deliberate shortcut.
- `uv run pytest -q`, `npm --prefix ui run test`, `npm --prefix ui run build`, `npm --prefix ui run e2e` stay green.

## Decisions this plan makes beyond the spec

- **The floor editor is its own canvas, not React Flow.** The flowchart's nodes are boxes with ports; a floor is free geometry in real units. Sharing the replay's drawing code keeps Edit and Replay looking the same.
- **Removing a place removes the paths that touch it and clears it from every block, pool, and Move that named it,** in the same edit, so one undo brings all of it back and the document never holds a dangling name.
- **Renaming a place** renames it everywhere it is named, like renaming a block.
- **New places get ids by kind:** `point1`, `area1`, `line1`; paths `p1`, `p2`.
- **The scale tool rescales the picture, not the drawing:** it sets the image's `width` so the two clicked points are the typed distance apart.
- **Blocks go on places from the panel** (a `place` list in a block's settings, and a list of unplaced blocks in a place's settings); dragging a block from a side list onto the floor is left for a later round.

## Review focus

1. A document with no space, and one whose space is junk the static check flags: the Floor view must not crash the editor.
2. Undo after each tool's edit returns the exact document before it (the same object shape, no stray keys).
3. Removing or renaming a place that blocks, pools, Moves, and paths name.
4. A drag that ends outside the canvas, or on nothing: no edit, no half-made item.
5. An upload with a wrong suffix, too big, or a name with folders in it: refused, nothing written.

---

### Task 1: Space edits as pure functions

**Files:** `ui/src/edit/space.ts`, `ui/src/edit/space.test.ts`.

```ts
spaceOf(doc): SpaceDoc | undefined
startSpace(doc): Doc                                   // {unit: 'm', speed: 1, places: []} when there is none
newPlaceId(doc, kind): string;  newPathId(doc): string
addPlace(doc, place): Doc
setPlace(doc, id, patch): Doc                          // x, y, w, h, points, spacing, anchor, style; undefined removes a key
renamePlace(doc, old, id): Doc                         // also in paths, blocks' and pools' place, Moves' to
movePlace(doc, id, dx, dy): Doc                        // its spots, points, and anchor move with it
addSpot(doc, area, pt): Doc;  fillSpots(doc, area, n, rows): Doc;  moveSpot(doc, area, i, pt): Doc;  removeSpot(doc, area, i): Doc
addPath(doc, from, to, points?): Doc;  setPath(doc, id, patch): Doc
addWall(doc, points): Doc;  setWall(doc, i, points): Doc
removeFromSpace(doc, sel: Sel[]): Doc                  // places (with their paths and every mention), paths, walls, shapes
setSpace(doc, patch): Doc                              // unit, speed, width, height, image
addShape(doc, shape): Doc;  setShape(doc, i, patch): Doc;  moveShape(doc, i, dx, dy): Doc
setLook(doc, group: 'entities' | 'pools', name, look | undefined): Doc
// Sel: {place: id} | {path: id} | {wall: i} | {shape: i} | {spot: [area id, i]}
```

- [ ] Tests for each, with the document before left untouched, and every result passing the Python static check's shape (keys only the model file allows).
- [ ] Commit: `editor: space edits as pure functions on the document`.

### Task 2: The Floor view with the place tools

**Files:** `ui/src/floor/draw.ts` (the floor's static drawing, moved out of `Floor.tsx`, used by both views), `ui/src/edit/FloorEdit.tsx`, `ui/src/edit/Editor.tsx` (the `Logic | Floor` switch, selection, keys), `ui/src/index.css`.

- Tools: select, point, area, line, spot, path, wall. A click places a point; a drag draws an area; clicks add a line's or a wall's points and a double click or Enter ends it, Escape drops it; a click in an area adds a spot; a drag from one place to another draws a path, and a click on empty floor on the way adds a bend.
- Select: click to pick, drag to move, handles on an area's corners and on each point of a line or wall, Delete removes, arrows nudge.
- Pan by dragging empty floor with the select tool (or the middle button), zoom by wheel, Fit.
- A place shows the names of the blocks and pools on it.
- With no space: "This model has no floor yet" and a Start button.
- [ ] Commit: `editor: the Floor view, with tools for places, spots, paths, and walls`.

### Task 3: The panel for the floor

**Files:** `ui/src/edit/FloorPanel.tsx`, `ui/src/edit/Fields.tsx` (a `place` field becomes a list of the space's places), `ui/src/edit/Editor.tsx`.

- Nothing selected: the space (unit, speed, width, height). A place: its id, numbers, spacing, "6 spots, 2 rows", the blocks and pools on it with a list to add one. A path: one way. A problem about a place or path selects it on the floor.
- [ ] Commit: `editor: settings for the floor, and place as a list in a block's settings`.

### Task 4: Shapes and looks, with the js switch

**Files:** `ui/src/edit/FloorEdit.tsx`, `ui/src/edit/FloorPanel.tsx`, `ui/src/edit/ShapeFields.tsx`.

- Shape tools: rect, oval, line, text, chart. A shape moves and deletes like a place; rect and oval have corner handles.
- A property row is a value box with a `js` switch beside it, as a model field has a `py` switch; a property that is an expression shows a `js` badge on the floor and draws its default.
- Looks: a list of the model's entity types and pools, each with its shapes edited in a small drawing of its own, round (0, 0).
- [ ] Commit: `editor: shape tools, looks, and a js switch on every drawing property`.

### Task 5: The background picture

**Files:** `src/vz/serve/edit.py` (`POST /api/picture`, `GET /api/picture`), `src/vz/serve/app.py` (`GET /api/picture` for a run's folder when known), tests; `ui/src/floor/draw.ts` (the background and `image` shapes), the image and scale tools.

- [ ] Server tests for each refusal in the constraints; the replay draws the picture, and says once when it is not to hand.
- [ ] Commit: `floor: a background picture, uploaded, served, and set to scale`.

### Task 6: Finish

- Selecting a Move highlights its destination and its route; the browser test from the spec (draw a place and a path, put a block on a place, run, see the Floor view, scrub back); the spec's "Built: stage 4", `README.md`, `AGENTS.md`, `BUILD-LOG.md`; the four checks; a look in a browser.
- [ ] Commit, then stop for Harshit's look.
