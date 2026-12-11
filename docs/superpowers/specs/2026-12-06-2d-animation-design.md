# vz 2D: space, real movement, and the floor view (Phase 5a)

Date: 2026-12-06
Status: approved by Harshit on 2026-12-06, with spots (attractors) added at his request. Stage 1 (the engine) built 2026-12-06. The section "Shapes, looks, and dynamic properties" and the five-stage build order were added on 2026-12-06 on his decisions; nothing of them is built.
Builds on: `2026-11-30-vz-core-design.md` (roadmap item 5, the trace, the port layer), `2026-12-01-replay-ui-design.md`, `2026-12-02-model-file-design.md`, `2026-12-02-editor-design.md`.

Harshit decided (2026-12-06), later the same day: the animation gets AnyLogic's level of freedom (any shape, any property an expression). The model's logic stays Python; the animation's expressions are JavaScript, run in the page.

Harshit decided (2026-12-06): movement is real. A drawn floor plan, entities walk paths with a distance and a speed that cost sim time, resources are visible at stations, queues are lines of people. "Like AnyLogic's 2D." Everything else below is my call; correct any.

## Intent

Today a model is a flowchart and nothing in it has a place. Moving from one block to the next takes zero sim time, and the replay's gliding dots are for the eye only. A buyer comparing vz with AnyLogic wants to see their floor: people walking from the door to triage, a line forming at the desk, nurses at beds. And the walk must count: a ward 40 m from the lab has longer lab turnarounds than one 5 m away, and the model should say so.

## Goals

- A model can have a **space**: a floor with a scale, places, paths between them, walls, and a background image.
- A **Move** block: an entity walks from where it is to a place, along the paths, and the walk takes `distance / speed` of sim time.
- Blocks and pools can sit at a place. Entities in a block are drawn there; a queue at a line is a line of people; idle resource units are drawn at their pool's place and busy ones beside the entity that holds them.
- A **Floor view** in the replay: the run played on the floor, with the same play, pause, speed, scrub backward, charts, and entity drawer as the flow view.
- A **Floor view** in the editor: draw places, paths, and walls, set the scale, put blocks at places.
- **Freedom over the animation:** shapes drawn anywhere on the floor, a look of the user's own for each entity type and pool, and any property of any of them written as a JavaScript expression over the run, evaluated every frame.
- Both the Python API and the model file (`.vz.json`), giving the same trace rows, as everywhere else.
- **A model with no space is untouched**: the same trace file, header included, byte for byte.

## Non-goals (later, each its own spec)

- Resources that walk (a nurse going to the patient, a forklift, an AGV). In 5a a unit is at its pool's place or beside its holder, and gets there in zero time.
- Entities that get in each other's way: path capacity, congestion, pedestrian physics. Walkers pass through each other.
- Conveyors (spacing, accumulation). The roadmap names them; they are a second movement block on the same space.
- More than one floor, lifts, stairs.
- 3D. The space is built so 3D is another view of it (see "For 3D").
- Free movement off the paths, and routing around walls. Walls are drawn, not solved.
- Controls on the canvas that change a run (sliders, buttons). A replay is of a run that is over; they belong to live mode (roadmap item 4), and the shapes built here carry over to it.
- Code that draws each frame by hand (a custom paint routine), and sprite sheets.
- Python in animation expressions.

## Anti-goals

- Movement that is drawn but not simulated, or simulated but drawn differently. The animation shows the `move` rows of the trace and nothing else.
- A route worked out twice, once in Python and once in TypeScript, that could differ. The engine picks the route and writes it down; the UI only draws it.
- Any change to the port layer. Entities still move between blocks only through ports, in zero time. Walking happens inside a block.
- A valid model of today giving a different trace.

## Approaches considered

### How walking costs time

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | A `Move` block. The entity is inside it while it walks | no change to ports or to any existing block; old models are untouched by construction; the walk is an ordinary block visit, so stats, the journey table, capacity, `remove()`, and hooks already work on it; costs one more block on the canvas per walk |
| B | Travel on connections: when both ends have places, the transfer takes time | no extra block; but an entity in transit is in no block, which breaks the handshake (`exit` then `enter` back to back), the invariants, blocking, and `remove()`. It rewrites the one layer everything rests on |
| C | A `travel=` option on every block | nothing new on the canvas; every block grows a second delay with its own interrupt and blocking rules, and a walk cannot be measured or capped on its own |

A is also what AnyLogic does (MoveTo). B stays possible later as sugar: the editor can insert a Move on a connection.

### How the floor is drawn

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Our own Canvas 2D renderer with its own pan and zoom | no new dependency; the replay's dots already work this way; fine to about 20,000 figures a frame |
| B | PixiJS (WebGL) | faster past that; a new dependency and a second render stack before anyone needs it |
| C | React Flow with custom nodes | reuses pan, zoom, and selection; it is a graph tool, and walls, images, polylines, and thousands of figures all fight it |

`ponytail:` Canvas 2D; move the figure layer to WebGL if a model with tens of thousands of walkers drops frames. The 3D view will bring three.js on its own.

## Design

### The space

One per model. Coordinates are in distance units (the unit is the user's: metres, feet), x to the right, y down, as on a drawing.

| Thing | What it is |
|---|---|
| `unit` | a label for the distance unit, shown on the ruler. Default `"m"` |
| `speed` | the default walking speed, distance units per time unit. Default 1 |
| `width`, `height` | the floor's size, for the first view and the editor's page |
| `image` | an optional background: a file beside the model file, with `x`, `y`, and `width` in distance units (height follows the picture) |
| **places** | where things are. Each has an `id` and a kind |
| **paths** | polylines between two places. `from`, `to`, optional inner `points`, optional `oneway` |
| **walls** | polylines. Drawn only |

Place kinds:

- **point** (`x`, `y`): a spot. Several entities there stack, with a count.
- **area** (`x`, `y`, `w`, `h`, optional `spots`): a room, a ward, a waiting room. Entities stand on a grid inside it, in arrival order, unless it has spots.
- **line** (`points`, `spacing`): a queue line. The first point is the head. Entities stand along it head first, `spacing` apart; past the tail they bunch with a count.

Every place has an **anchor**, the point paths attach to and walkers arrive at: a point is its own anchor, an area's is its centre, a line's is its tail. `anchor: [x, y]` overrides it.

**Spots** (AnyLogic's attractors) are exact standing points inside an area: beds in a ward, chairs in a waiting room, desks. `spots` is an ordered list of `[x, y]`, each inside its area.

- An entity that comes to be at the area (it enters a block placed there, or its Move there ends) takes the free spot earliest in the list and keeps it until it is no longer at that place.
- With every spot taken, the rest stand on the grid in the space left, and take no spot later: a spot is given on arrival only.
- A pool placed on an area with spots, with no block on that area, stands its idle unit `i` on spot `i`.
- Spots change nothing in the simulation. A walk still ends at the area's anchor and its length is to the anchor; the figure is then drawn on its spot. So spots are not in any trace row: who has which spot follows from the rows by the rule above, and the server's state and the page's state both apply it.

Paths join only at places. A junction is a point place with no block on it. So the path network is a plain graph: places are nodes, paths are edges, an edge's length is its polyline's length.

### Where an entity is

Every entity has a location: nothing, a place, or a point part way along a path (a path id and a distance from its `from` end).

- Created in a block that has a place (Source, Custom, Split, Batch): it is at that place. A clone starts where its original is. A batch entity starts at the Batch block's place, or where its first member is. Unbatched members come out where the batch is.
- Entering a block that has a place: it is at that place. If it was somewhere else and no Move came between, it jumps there in zero time. That is allowed (a model may not care about one walk) and the Floor views draw such a connection dashed.
- Entering a block with no place: it stays where it was.
- After a Move: it is at the Move's destination.

### Move

`Move(id, to=None, *, speed=None, via="paths", **block_kw)`. One input, one output.

- **`to`**: a place, or `callable(entity[, rng]) -> place` (the nearest free bed, the shortest line). Left out, it is the place of the block this Move's output is connected to, which makes the common case need no settings: `Source(place=door) -> Move -> Queue(place=waiting)`.
- **`speed`**: a number, a Dist, or `callable(entity, t[, rng])`, sampled once as the walk starts (a wheelchair is slower than a walker). Left out, the space's `speed`. It must be a real number above 0; `math.inf` means the walk takes no time.
- **`via`**: `"paths"` (the shortest route over the path network, by length; ties go to the route whose path ids sort first, so a seed always gives the same route) or `"straight"` (one straight line, for a model with no paths drawn).
- When an entity enters, Move works out the route and its length `L`, samples the speed `v`, records one `move` row, holds the entity for `L / v`, sets its location to the destination, and sends it on. If the next block is full, the entity waits blocked at the destination, like any block's blocked entity.
- **Removed mid-walk** (`remove()`, a timeout elsewhere): the entity's location is the point it had reached, `L * (now - t0) / T` along the route. A later Move starts from that point.
- Capacity, `on_full`, `accept`, and the hooks are the Block ones. `capacity=5` on a Move is a corridor that holds five.

Errors, each naming the block: an entity with no location reaches a Move ("give the block that creates it a place"); no route from where it is to `to`; `to` is not a place of this model; a Move in a model with no space.

### Trace

- **Header.** `graph.space` holds the space as written (places, paths, walls, speed, unit, size, image file name). A block or pool with a place lists `place` in its params. Both keys are absent when not set, so a model with no space has the header it has today.
- **One new kind, `move`.** Recorded by the Move block as a walk starts: `entity`, `block`, and `data = {"from": place id or {"path", "at"}, "to": place id, "paths": [path ids in order, [] for straight], "length": L, "time": T}`. `time` may be 0.
- Nothing is recorded at arrival: it is at `t + time`, unless an `exit` of that entity from that block comes first, which is a walk cut short.
- A jump (entering a placed block from elsewhere) needs no row: the `enter` and the header say it.

Invariants added: a `move` row only at a Move block, for an entity that is in it, at most once per visit; `length` and `time` are numbers >= 0; `to` and every path id exist in the header's space; consecutive paths share a place.

Stats added, from `move` rows after warmup: per Move block `mean_distance` and `mean_speed`; system `mean_distance` per departed root entity. Time spent walking is already the Move block's time in block.

### Model file

- A new top key `space`, shaped as the table above:
  ```json
  "space": {"unit": "m", "speed": 1.4, "width": 60, "height": 40,
            "image": {"file": "ed-floor.png", "x": 0, "y": 0, "width": 60},
            "places": [{"id": "door", "kind": "point", "x": 2, "y": 20},
                       {"id": "desk_line", "kind": "line", "points": [[12, 20], [12, 30]], "spacing": 0.6},
                       {"id": "beds", "kind": "area", "x": 30, "y": 8, "w": 14, "h": 10,
                        "spots": [[32, 10], [36, 10], [40, 10], [32, 16], [36, 16], [40, 16]]}],
            "paths": [{"id": "p1", "from": "door", "to": "desk_line"},
                      {"id": "p2", "from": "desk_line", "to": "beds", "points": [[22, 24]]}],
            "walls": [{"points": [[0, 0], [60, 0], [60, 40], [0, 40], [0, 0]]}]}
  ```
- `place` joins the fields every block has, and the pool's. Its kind is new: `place`, a choice among the space's place ids.
- `Move` joins the catalog: `to` (kind `place`, or Python), `speed` (kind `time`), `via` (choice).
- The static check (`problems`, which runs no code) covers: ids unique across places and paths; a path's ends are places; sizes and spacing above 0; every spot inside its area; a block's `place` and a Move's `to` exist; a Move with no `to` whose output leads to a block with no place; a Move that some Source reaches with no placed block on the way, the Source included (those entities would have no location); a Move with `via: "paths"` whose `to` no path touches; the image file's name (no folders, a picture's suffix).

### Python API

```python
from vz.blocks import Move
from vz.space import Space

sp = m.space = Space(speed=1.4, unit="m", width=60, height=40)
door = sp.point("door", 2, 20)
line = sp.line("desk_line", [(12, 20), (12, 30)], spacing=0.6)
beds = sp.area("beds", 30, 8, 14, 10, spots=[(32, 10), (36, 10), (40, 10)])
sp.path(door, line)
sp.path(line, beds, points=[(22, 24)])

src  = m.add(Source("arrivals", dist.expo(10), place=door))
walk = m.add(Move("to_desk"))                    # to: the next block's place
q    = m.add(Queue("desk", place=line))
```

`Space` is plain data plus `route(a, b)` and `length(...)`. It lives in `src/vz/space.py`; Move in `src/vz/blocks/move.py`. A user who wants another routing rule subclasses `Space` and overrides `route`.

### Floor view: the replay

The Replay tab gets a switch, **Flow | Floor**. Floor shows when the trace has a space and is then the default. `vz serve` gets it too: it is the same app.

- **The floor:** the image, walls, places (areas as soft rooms with their name, lines as a faint track, points as a small mark), and paths as light dashed lines. Pan by drag, zoom by wheel, fit on open.
- **Entities:** a figure each (a head and shoulders shape; a plain dot when zoomed far out). Colour is by entity type, or by a traced attribute picked from a "colour by" list (acuity, priority).
  - Walking: drawn along the `move` row's route at `length * (t - t0) / time`, facing the way it walks.
  - In a block with a place: standing at that place by its kind's rule (line, spot or grid, stack).
  - In a block with no place: standing where it last was.
  - Blocked: a small mark on the figure. The flow view's "n blocked" becomes visible people who cannot go on.
- **Resources:** each unit is a figure of another shape and colour. Idle units stand in their pool's place, on its spots if it has them. A busy unit stands beside its holder. A failed unit is greyed at the pool's place. Units past the current shift capacity are not drawn. A pool with no place is not drawn.
- **Places** show a count when crowded; hovering one lists the blocks on it and how many are in each.
- Clicking a figure opens the entity drawer that exists; the charts stay at the side.
- **Scrub backward** works as now: the server's snapshots (`serve/state.py`) and the page's state (`ui/src/replay.ts`) both learn the `move` row and keep, per entity, its location and its walk in progress.
- A trace with no image file to hand (opened with `vz serve` from elsewhere) draws without the background and says so once.

A line shows entities in the order they came. For a queue whose discipline is not FIFO that is not the order they will leave in; see "Left open".

### Floor view: the editor

The Edit tab gets the same switch, **Logic | Floor**. Logic is the flowchart, unchanged. Floor edits the space and what sits where.

- **Tools:** select, point, area, line, spot, path, wall, image, scale. The spot tool adds a spot with a click inside an area, or fills the area with rows of them ("6 spots, 2 rows"); spots drag like any shape. Drawing a path is a drag from one place to another; a click on the way adds a bend. Shapes move, reshape by their handles, and delete, with the undo history, copy, and right-click menu the flowchart has.
- **Scale:** click two points on the picture and type the real distance between them; the image is resized to fit. A ruler shows the unit.
- **Putting things at places:** drag a block or pool from a list at the side onto a place, or pick `place` in its settings panel. A place shows the names of what is on it.
- **Move** is in the palette, in a new group, Space. Selecting a Move on the floor highlights its destination and the route from the place of the block before it.
- The problems list, the status line, and Run work the same in both views. A problem about a place or path selects it on the floor.
- Every space edit is a pure function in `ui/src/edit/doc.ts`, like every other edit.
- The server serves a model's background image from the model's folder, and takes an upload into it: picture suffixes only (`png`, `jpg`, `jpeg`, `webp`, `svg`), a size cap, never outside the folder (`inside` stays the gate). An SVG is only ever shown through `<img>`, so nothing in it runs.

### Shapes, looks, and dynamic properties

*Added 2026-12-06. Harshit's decision: the model's logic is Python, the animation's is JavaScript.*

**Shapes.** The space gains `shapes`: things drawn on the floor that are not places. Kinds: `line`, `polyline`, `rect`, `oval`, `text`, `image`, `chart` (a small live chart of a block's contents, a pool's busy units, an exit's count, or a variable), and `group` (shapes that move, turn, and scale together). Every shape has `x`, `y`, `rotation`, `scale`, `opacity`, `visible`, `fill`, `stroke`, `stroke_width`, and `z` (what is on top), plus its kind's own (`w`, `h`, a corner radius; `points`; `text`, its size and alignment; an image `file`). `repeat` draws a shape several times, each copy knowing its index `i`. Places keep their built-in drawing and gain `style` (fill, outline, label, shown or not).

**Looks.** An entity type and a pool may each have a `look`: a group of shapes drawn where the entity (or unit) is, turned to face the way it walks if asked. With no look, the built-in figure.

**Any property may be a JavaScript expression,** evaluated in the page on every frame. In the file it is `{"js": "<expression>"}`, beside `{"code": ...}` which stays Python and stays the model's. In the Python API it is `js("<expression>")` from `vz.space`. In the editor, a property has a `js` switch as a model field has a `py` switch. What the expression can name depends on where it sits:

| Where | Names | Example |
|---|---|---|
| a shape | `s` | `fill: s.pool("doctors").busy == s.pool("doctors").capacity ? "red" : "green"` |
| a repeated shape | `s`, `i` | `visible: i < s.block("waiting").contents` |
| an entity's look | `e`, `s` | `fill: s.t - e.since > 60 ? "crimson" : "steelblue"` |
| a unit's look | `u`, `s` | `opacity: u.failed ? 0.3 : 1` |

- `s` is the run at the moment on screen, read only: `s.t`; `s.block(id)` with `.contents`, `.entities`, `.blocked`, `.open`; `s.pool(id)` with `.busy`, `.capacity`, `.failed`, `.units`; `s.var(name)`; `s.out(sink)`.
- `e` is an entity: its traced attributes by name, `e.id`, `e.type`, `e.block`, `e.x`, `e.y`, `e.heading`, `e.since` (when it entered its block), `e.created`, `e.blocked`, `e.walking`, `e.holding`. `u` is a unit: `u.index`, `u.busy`, `u.holder`, `u.failed`, and its attributes.
- The whole of JavaScript's expression language and `Math` are there. Because it runs each frame, anything may depend on `s.t` and move smoothly.
- An expression reads the run as replayed, so what Python computed reaches it through what the run recorded: traced attributes, model variables, `model.emit`.
- An expression is compiled once. One that throws, or gives a value of the wrong kind, marks its shape with the error and falls back to the property's default; the animation never stops for it.

**Clicks.** `on_click` on a shape or a look is a JavaScript statement with `view` to act on: `view.open(e)` (the entity's drawer), `view.chart(id)`, `view.select(id)` (the block in the editor), `view.seek(t)`, `view.speed(x)`, `view.play()`, `view.pause()`. It can move the replay; it cannot change the run, which is over.

**Where it lives.** Shapes, looks, and their expressions are part of the space, so they are in the model file and in the trace header. A trace alone plays with its full animation.

**Trust.** These expressions are code from the file and run in the page that can save files and start runs. The page asks before the first evaluation, as it asks before Run, once per file and tab; `vz serve` asks too. Until the answer is yes, shapes draw with their defaults. The expressions run in strict mode with the page's own names shadowed, which stops accidents and is not a security wall.

### Approaches considered for dynamic properties

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | JavaScript expressions, evaluated in the page each frame | true per-frame freedom, smooth in time, clicks that act, and a trace that carries its own animation; the user writes animation in a second language |
| B | No expressions: a property binds to a traced attribute or a variable | one language, nothing new to run; every dynamic look needs model code, and changing a look means running the model again |
| C | Python expressions over the recorded run, worked out by a child process into tracks | one language; values change at events or at sampled times only; a pass over the trace per look change; no code on click |
| D | Python in the page (Pyodide) | one language and per-frame; a download of several megabytes, slow frames, and the run's state copied into a second Python |

Harshit first asked for one language, which pointed at C, then chose A with the split made plain: Python is for what the model does, JavaScript for how it looks. A includes B: binding to an attribute is the expression `e.colour`.

### For 3D

Nothing here is 3D, but three choices keep it cheap: coordinates are real distances, not pixels; the route is in the trace, so a 3D view needs no routing; places and walls are plain geometry a 3D view can extrude.

## Tests

- **Golden:** a deterministic walk (known lengths and speed, exact `move` rows and arrival times); a route with a tie; a walk cut short and the next Move starting from the point reached; a jump; `via="straight"`; speed from a callable.
- **Analytical:** M/M/1 with a walk of fixed length before the queue and after it: time in system is W plus the two walk times, against the closed form, as a `vz validate` case. A corridor (`capacity` on a Move) as an M/D/c/c loss system against Erlang B.
- **Invariants** for `move`, with a broken trace per rule.
- **Determinism:** the same seed gives the same file. **Unchanged models:** every golden, dogfood, and example trace is byte-identical to `main`, header included.
- **Property:** the hypothesis recipes gain a random small space and Move stages; all invariants hold.
- **Model file:** the Python and `.vz.json` twins of the dogfood model below give the same rows; each static-check rule has a test.
- **Dogfood:** `hospital_ed` gets a floor (door, triage desk and its line, lab, treatment beds, resus bay, exit) in both forms, with EXPECTED numbers written before it runs.
- **Spots:** one fixture of rows gives the same spot per entity from `serve/state.py` and from `ui/src/replay.ts`: first free on arrival, kept until leaving, overflow to the grid, a scrub backward landing on the same answer.
- **Shapes and expressions:** each shape kind draws; a property as a constant and as JavaScript; `s`, `e`, `u`, and `i` hold what the spec says at a known moment of a fixture run; `repeat`; an expression that throws marks its shape and the rest plays on; nothing is evaluated before the trust answer; a click moves the replay; the static check accepts `{"js": text}` and refuses a non-string; the trace rows are the same with and without a drawing.
- **UI:** unit tests for position along a route, the place layouts, and the state mirror of `move`; Playwright for draw a place and a path, put a block on a place, run, see the Floor view, scrub back.

## Build order

Four stages, each one usable on its own, each ending in a look by Harshit.

1. **Engine:** `Space`, locations, `Move`, the `move` row, invariants, stats, the model file, validate cases, the hospital floor. Ends with `vz run` and `vz trace` showing real walks. *Built.*
2. **Replay Floor view,** with the built-in figures. Ends with the hospital run playing on its floor.
3. **Shapes, looks, and expressions:** the shape model in the file and the Python API, the page drawing shapes and evaluating their JavaScript each frame, clicks, and the trust question. Ends with the hospital floor dressed by hand-written shapes and looks.
4. **Editor Floor view:** the floor tools, the shape tools, and a property panel where any property switches to JavaScript. Ends with a floor and its animation made from nothing in the browser.
5. **The report:** walking distances in the tables. Small.

Stages 3 and 4 are about as much work as stages 1 and 2 together.

## Decisions I made that you may want to change

- **Resources do not walk in 5a.** "Resources visible at stations" reads as static to me. Walking staff and vehicles are the next spec, and the biggest gap against AnyLogic after this.
- **No congestion.** Walkers pass through each other; a corridor's limit is a Move's `capacity`.
- **A place-less hop is a jump, not an error.** It keeps old models valid as places are added one by one.
- **The background image is a file beside the model**, not inside the JSON. Model files stay small and diffable; a trace moved alone loses its picture.
- **Paths join only at places.** Simpler than free junctions; a junction costs one click.
- **A model file's JavaScript runs in the editor's own page,** behind one question per file. A sandboxed frame is the stronger wall if model files from strangers become common.
- **Spots are for the eye.** They do not change a walk's length or any number. That keeps them out of the engine and the trace.

## Left open

- A line's order follows arrival, not the queue's discipline. The trace does not say who is next; a `pick` row would.
- Spots the model can use: a walk that ends at the spot itself, a model that picks the spot (this patient to bed 4), a spot per resource unit that the entity goes to. All three need the spot in the engine and the trace.
- Routing by time when paths have their own speed limits; one-way paths are in, speed limits are not.
- The straight line of `via="straight"` ignores walls.
- Insert a Move from a connection's right-click menu.
- Performance of the figure layer past about 20,000 on screen.
- The cost of many expressions on many entities each frame; evaluating only what is on screen is the first step, and caching what does not read `s.t` the next.
- More shape kinds (curves, arcs, polygons with holes) and gradients.
- A user's own chart kinds on the canvas.

## Built: stage 1, the engine (decisions and deviations)

Plan: `docs/superpowers/plans/2026-12-06-2d-stage1-engine.md`.

- **One line in the port layer.** `transfer` stamps the entity's location when the block it enters has a place. No rule of movement changed. It is the one point every entry passes, and a hook in each block would have been fifteen places to forget one.
- **A third kind of location, a free point.** A `via="straight"` walk cut short ends off every path, so a location may also be `("xy", x, y)`, written `{"x", "y"}` in a `move` row's `from`. It can be left only by another straight walk; a paths walk from it is an error naming the point.
- **A path in a model file must carry an id.** The Python API numbers paths (`p1`, `p2`, skipping ids in use); `move` rows name paths, so a file's ids must not depend on list order.
- **Ties between equal routes** go to the smaller tuple of path ids as the search meets them. That is exact for exactly equal lengths and always the same for a given space.
- **`time` is 0** for a walk of no length or at infinite speed; a speed must be above 0, and a constant that is not is refused when the block is made.
- **The static check's three Move rules** run on plain values only. A `to` or `place` written as Python is left to the build and the run, which name the block when it is wrong.
- **The hospital floor is a new dogfood model**, `examples/dogfood/hospital_floor` (`.py` and `.vz.json`), not a change to `hospital_ed`, which stays as it was. It has 8 beds, so a patient waits in the waiting room for a bed, walks to it, and waits there for staff. Results against what was written down first: `docs/dogfood/hospital_floor.md`.
- **The editor lists Move already**, in a Space group, since its palette comes from the catalog. `to` and `place` show as a plain text box until stage 3.
- **Found on the way:** the random-model tests caught path numbering failing when places were themselves named `p1`, `p2`. Fixed, with a test.
- **Checked:** every model with no space gives the trace file it gave before this work (`tests/determinism/test_no_space_unchanged.py`, digests taken first).

### Left open after stage 1

- A walker blocked at its destination stands at the place's anchor, which is also where the next walker arrives.
- `vz run` shows a distance column; the HTML report has nothing on walking yet (stage 4).
- Spots are in the space and its JSON, but nothing reads them until the Floor views (stages 2 and 3).

## Built: stage 2, the replay's Floor view (decisions and deviations)

Plan: `docs/superpowers/plans/2026-12-06-2d-stage2-replay-floor.md`.

- **The replay state has a `floor` part**, only for a trace with a space: where each entity stands, its walk, its slot, its type and attributes. `serve/state.py` and `ui/src/replay.ts` mirror it line for line, and a fixture made from the hospital floor pins them to each other at every checkpoint. A trace with no space has no `floor` key and replays as before.
- **A slot is taken when the walk starts, not when it ends.** Every change then comes from a row, so the snapshots and the page need no clock of their own. Seen on screen: a spot stays empty while its owner walks to it.
- **A walk is drawn from where the figure stood to where it will stand.** The route itself is the `move` row's; the page adds a leg from the slot it left and a leg to the slot it has. Those two legs are not in the walk's length, so a figure goes a little faster on screen than its speed. It is on its spot exactly when the engine says it arrived. A figure leaving a line starts at the line's head.
- **The page never routes.** `ui/src/floor/geometry.ts` only measures along polylines; a fixture of Python's own points (anchors, and points along real walks) pins it.
- **Figure size is guessed from the drawing**: the tightest line spacing, else a sixtieth of the extent. Stage 3 gives a shape its own size.
- **Idle units** stand on their place's spots when no block shares the place, else in a row along the room's top edge. Which idle units are off shift is not in the trace: the lowest numbered ones are drawn.
- **Every place shows its count** when it has anyone, not only when crowded.
- **Not built here:** the background image (stage 4 brings the upload and the route that serves it).
- **Found on the way:** overflow grid cells could land on a spot; the grid now skips cells a spot covers.

### Left open after stage 2

- A line draws in arrival order; for a priority queue that is not the order of leaving (as the spec says).
- More in an area than its spots and grid cells: the grid wraps onto itself; the count tells.
- Entities cut short at the same point are drawn on top of each other.

## Built: stage 3, shapes, looks, and expressions (decisions and deviations)

Plan: `docs/superpowers/plans/2026-12-07-2d-stage3-shapes-looks.md`.

- **The shape model.** `space.shapes` (a list), `space.looks` (`entities` by type name, `pools` by pool id), and `style` on a place. Kinds: `line`, `polyline`, `rect`, `oval`, `text`, `image`, `chart`, `group`. In Python: `rect`, `oval`, `line`, `polyline`, `text`, `image`, `chart`, `group`, and `js` from `vz.space`, then `Space.draw(...)`, `Space.look(entity=... or pool=..., shapes=[...], face=, on_click=)`, and `style=` on a place. One checker (`shape_problems`) serves the API, which raises, and the model file's static check, which reports and never raises.
- **Units.** Lengths are in the space's unit and scale with the zoom; `stroke_width` is in screen pixels; `rotation` is in degrees. A `rect` is placed by its top left, an `oval` by its centre, a look's shapes round (0, 0), where the figure is.
- **`z`.** Below 0 a shape draws under the built-in floor; from 0 to 100 over it and under the figures; above 100 over the figures.
- **A drawing changes no row.** The engine never reads it; a test runs one model with and without a drawing and compares rows. With nothing drawn the header has no new key.
- **One name list for every expression:** `s`, `e`, `u`, `i`, with what does not apply left undefined. Built-in names of `e` (`id`, `block`, `since`, ...) win over a traced attribute of the same name.
- **`e.since` and `e.created` are in the replay state** (`ent` grew two fields in both mirrors), so a scrub gives the same values as playing there.
- **An expression that fails** (does not parse, throws, or gives the wrong kind of value) puts a red mark on its shape with the message on hover; the property takes its default and everything else plays on. `s.block`, `s.pool`, and `s.var` throw on a name the model does not have, so a typo says so.
- **Trust is one answer per file and tab,** shared with Run's question: a file trusted to run its Python is trusted to draw. A file with JavaScript and no Python asks when its replay opens. A "no" keeps every property at its constant or default for the tab. `vz serve` has no file to name, so it keeps the answer per drawing (a SHA-256 of the shapes, looks, and places): another trace served at the same address asks again. (Found by review: it first kept one answer for every trace.)
- **Clicks.** `on_click` on a shape, a group (its shapes inherit it), or a look runs with `view`, `e`, `u`, `s`, `i`. `view.select(id)` shows the block in the Edit tab in `vz edit` and does nothing in `vz serve`. A look with no `on_click` still opens the drawer, as the built-in figure does.
- **`chart`** draws the existing series (a block's contents, a pool's busy units, an exit's count, a variable) up to the moment on screen, with the value now.
- **Not built here:** an `image` shape draws as an outlined box with its file name until stage 4 brings the route that serves a picture from the model's folder. `u` has no attributes of its own: the trace records none for a unit.
- **The hospital floor is dressed** in both twins: beds under the treatment spots, a title and a clock, live counts that turn red, a lab box that opens the lab's chart, a chart of busy doctors, patients coloured by acuity who turn red after 30 minutes waiting for a bed, and looks for doctors and nurses.

### Left open after stage 3

- Every expression of every shape is evaluated every frame, on screen or not.
- `stroke_width` is not corrected for a shape's own `scale`.
- A `repeat` is capped at 10,000 copies.
- The editor shows none of this yet: shapes and looks are written by hand until stage 4.

## Built: stage 4, the editor's Floor view (decisions and deviations)

Plan: `docs/superpowers/plans/2026-12-07-2d-stage4-editor-floor.md`.

- **A `Logic | Floor` switch in the Edit tab.** Floor is its own canvas, not React Flow, and draws the floor with the same code as the replay (`ui/src/floor/draw.ts`), so a floor looks the same where it is made and where it plays. A model with no space shows "Start a floor".
- **Every space edit is a pure function** on the document (`ui/src/edit/space.ts`), so undo, redo, drafts, auto save, the check, and Run needed nothing new. A drag is one edit, so one undo.
- **Tools:** select, point, area, line, spot, path, wall; rect, oval, text, chart, stroke (a drawn line); scale and image. Select moves what is picked, reshapes by handles (an area's corners, each point of a line, wall, or path bend, a shape's far corner), nudges by arrows, and deletes.
- **Removing a place** takes its paths with it and clears it from every block, pool, and Move that named it, in one edit. **Renaming a place** follows it everywhere it is named. Resizing an area drops the spots left outside, since the check refuses a spot outside its area.
- **Blocks go on places from the panel:** a place lists what stands there with a list to add one, and `place` (and a Move's `to`) in a block's settings is now a list of the floor's places.
- **The panel shows what is picked on the floor:** the space, a place, a path, a wall, a spot, a shape; with nothing picked, the space and the looks. A problem about a place or a path picks it on the floor.
- **The `js` switch.** Every drawing property has a value box and a `js` switch, as a model field has `py`. The editor never runs a file's JavaScript: the floor draws the property's constant or default and puts a `js` tag on the shape. Expressions run only in the replay, behind the trust question.
- **Looks** are edited as a list: per entity type and per pool, the look's shapes with the same property rows, `face`, and `on_click`.
- **Pictures.** `POST /api/picture` and `GET /api/picture` put and serve a picture beside the model file: picture suffixes only, a bare file name, 20 MB at most, never outside the model's folder (a link out is refused), an SVG served with a sandboxing policy and shown only as an image. The Image button uploads one as the background; Scale takes two clicks and the real distance between them and resizes the picture, not the drawing. The replay in `vz edit` draws it; `vz serve` on a trace alone draws without it and says so once. `image` shapes draw their picture too.
- **A Move picked in the flowchart** shows on the floor where it walks from and to.

### Left open after stage 4

- The route a Move would take is not drawn in the editor, only its two ends: routing is the engine's.
- Dragging a block from a side list onto the floor; copy, paste, and a right-click menu on the floor.
- A look's shapes are edited as property rows, not in a small drawing of their own.
- A shape placed by an expression cannot be dragged, and is drawn at its default position in the editor.
- The snap is a tenth of the unit, whatever the floor's scale.
- Place labels and the names of what stands there can run into each other on a crowded floor.

## Built: stage 5, the report

- **The summary tables already carried walking:** `mean_distance` and `mean_speed` are stats, and the report's Blocks and System tables list every stat, so they were there from stage 1, as bare columns.
- **A Walking section,** only when the model has a Move, after the summary and before the charts: each Move block (walks, mean distance, mean speed, mean time walking, with the confidence intervals of the summary), each route walked (from, to, how many walks in all replications, its length), and the distance per entity that left. Lengths carry the floor's unit. Walks before the warmup are left out, as in the stats.
- Tables only. A histogram of distance per entity would need the stats to hand out each entity's total, which they keep to themselves today.

That is the last of the five stages of this spec.

