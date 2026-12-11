# 2D Stage 1 (Engine) Implementation Plan

**Goal:** a model can have a space, and a `Move` block makes an entity walk through it in `distance / speed` of sim time, recorded as a `move` row, from Python and from a `.vz.json` file.

**Architecture:** `Space` is plain data with a router. A block or pool may name a place; an entity carries a location that is stamped when it is created, enters a placed block, or finishes a walk. `Move` is a block like Delay whose hold time is the route's length over a sampled speed; it writes the route into one `move` row so no reader ever routes. The port handshake keeps its rules.

**Tech stack:** Python 3.12, SimPy, pyarrow, pytest, hypothesis. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-06-2d-animation-design.md` (read it first; it is the authority). Stages 2 to 4 (replay floor, editor floor, report) get their own plans.

**Execution:** branch `orchestrator/vz-editor-launch/2d-animation`, inline, one commit per task, no push.

## Global constraints

- No em or en dashes anywhere. No AI attribution in commits. Git author email harshit@hsbhandari.com.
- **A model with no space gives the trace file it gives today, header included.** `place` and `space` are written to the header only when set.
- A seed gives a byte-identical trace. A route is a pure function of the space; ties go to the route whose path ids sort first.
- Bad user input is a `SimError` (or a `ValueError` at construction) naming the block, never a wrong result.
- Row data is strict JSON: `length` and `time` are finite numbers.
- TDD: the test first. `uv run pytest -q`, `uv run vz validate` (0 FAIL), and `npm --prefix ui run test` stay green.
- Lazy and minimal. A `ponytail:` comment on each deliberate shortcut, naming its ceiling.

## Decisions this plan makes beyond the spec

- **`transfer` in `core/ports.py` gains one line** that stamps the entity's location when the receiving block has a place. No rule of movement changes; it is the only place every entry passes. (The spec's anti-goal is a change to how entities move, which this is not.)
- **A third location form, a free point.** A `via="straight"` walk cut short ends off every path, so a location is `None`, a place id (`str`), `("path id", distance from its `from` end)`, or `(x, y)` wrapped as `("xy", x, y)`. A free point can be left only by `via="straight"`; `via="paths"` from one is a `SimError`. In a `move` row `from` is a place id, `{"path", "at"}`, or `{"x", "y"}`.
- **The hospital floor is a new dogfood model**, `examples/dogfood/hospital_floor`, not a change to `hospital_ed`. `hospital_ed` stays as it is, as a witness that models without a space are untouched.
- **The editor already lists Move** after task 5 (the palette comes from the catalog). Its `to` and every block's `place` show as a plain text box until stage 3 gives them a picker.

## Review focus

1. A model with no space: the same trace file as before this work, header included.
2. An entity with no location reaches a Move (a Source with no place, `Custom.create` in an unplaced block): a `SimError` naming the block and the entity.
3. A walk cut short by `remove()`, then another Move: it starts from the point reached. Removed while blocked at the destination: it is at the destination.
4. No route, a one-way path against its direction, a `to` callable returning something that is not a place, a speed of 0, below 0, or NaN: a `SimError` naming the block.
5. A walk of length 0 (to the place it is at) and a speed of `math.inf`: `time` is 0, the row is valid, nothing divides by zero.

---

### Task 0: Pin today's traces

**Files:** Create `tests/determinism/test_no_space_unchanged.py`.

- [ ] **Step 1:** Before any engine change, compute for `examples/mm1`, `examples/clinic`, `examples/assembly`, and the five dogfood models (the `.py` of each, seed as written, `until` as in `tests/modelfile/test_pairs.py::PAIRS`) the SHA-256 of `trace.dumps(result.meta without "version")` plus every row tuple. Write the eight digests into the test as constants.
- [ ] **Step 2:** `test_models_without_a_space_keep_their_trace` (parametrized) asserts each digest. Run: `uv run pytest tests/determinism/test_no_space_unchanged.py -q`. Expected: 8 passed.
- [ ] **Step 3:** Commit: `test: pin the traces of today's models before the space work`.

This test must pass unchanged after every later task.

### Task 1: Space

**Files:** Create `src/vz/space.py`, `tests/unit/test_space.py`.

**Interfaces (produces):**

```python
class Place:   # id, kind ("point" | "area" | "line"), and the kind's own fields; .anchor -> (x, y)
class Path:    # id, a (place id), b (place id), points (inner points), oneway, .length
class Space:
    def __init__(self, *, speed=1, unit="m", width=None, height=None, image=None): ...
    places: dict[str, Place]; paths: dict[str, Path]; walls: list
    def point(self, id, x, y, *, anchor=None) -> Place
    def area(self, id, x, y, w, h, *, spots=(), anchor=None) -> Place
    def line(self, id, points, *, spacing=1, anchor=None) -> Place
    def path(self, a, b, *, points=(), oneway=False, id=None) -> Path     # a, b: Place or id; id defaults to "p1", "p2", ...
    def wall(self, points) -> None
    def route(self, start, to) -> tuple[list[str], float]     # (path ids in order, length); start is a location
    def straight(self, start, to) -> float
    def reached(self, start, paths, to, distance) -> location  # where a walker is `distance` along that walk
    def xy(self, location) -> tuple[float, float]
    def to_json(self) -> dict
    @classmethod
    def from_json(cls, d) -> "Space"
```

Anchors: a point is its own; an area's is its centre; a line's is its last point. Constructors raise `ValueError` for a duplicate id (places and paths share one id space), a path end that is not a place, `w`, `h`, or `spacing` not above 0, a spot outside its area, a line with fewer than 2 points. `route` and `straight` raise `SimError` with "no route from A to B" (or "is off the paths at (x, y)" for a free point with `route`).

- [ ] **Step 1: tests.** In `tests/unit/test_space.py`:
  - `test_anchors`: point (2, 3) gives (2, 3); area (10, 10, 4, 2) gives (12, 11); line [(0, 0), (0, 5)] gives (0, 5); `anchor=(1, 1)` wins.
  - `test_path_length`: path between points (0, 0) and (3, 4) is 5; with `points=[(3, 0)]` it is 7.
  - `test_route_is_the_shortest`: a square of four points with a diagonal; the route across uses the diagonal and its length.
  - `test_route_tie_goes_to_the_smaller_path_ids`: two equal routes; path ids `["p1", "p2"]` win over `["p3", "p4"]`, run twice.
  - `test_oneway`: a one-way path is not walked backward; with no other way, `SimError` "no route".
  - `test_route_from_a_point_on_a_path`: start `("p1", 2.0)` on a path of length 5 to its `b` end is `(["p1"], 3.0)`; to its `a` end is `(["p1"], 2.0)`; backward on a one-way path is refused.
  - `test_route_to_where_it_is`: `route("a", "a") == ([], 0.0)`.
  - `test_reached`: half way along a two-path route gives the right `(path id, distance)`; the full length gives the place id; on a straight walk gives `("xy", x, y)`.
  - `test_json_round_trip`: `Space.from_json(sp.to_json()).to_json() == sp.to_json()`, and `to_json` has no keys for things not set.
  - `test_bad_input`: each `ValueError` above.
- [ ] **Step 2:** Run them: all fail on the missing module.
- [ ] **Step 3:** Implement. Dijkstra over places with heap key `(length, tuple of path ids)`; a start on a path adds two edges from that point to the path's ends.
- [ ] **Step 4:** Run: `uv run pytest tests/unit/test_space.py -q`, all pass.
- [ ] **Step 5:** Commit: `space: places, paths, and a router`.

### Task 2: Places on blocks, locations on entities

**Files:** Modify `src/vz/core/block.py`, `core/entity.py`, `core/model.py`, `core/ports.py`, `resources/pool.py`, `blocks/batching.py`, `blocks/custom.py` if it creates outside `new_entity`. Test: `tests/unit/test_locations.py`.

**Interfaces (produces):**
- `Block(..., place=None)` and `ResourcePool(..., place=None)`: a `Place` or a place id; stored as the id in `.place`. `params()` includes `"place"` only when set.
- `Entity.at = None` (class default): the location.
- `Model.space = None`; `graph()` includes `"space": space.to_json()` only when set.
- `Block._elaborated(self)`: called once per block at the end of `Model._elaborate`; a no-op in the base.
- `Model._elaborate` raises `SimError` for a block or pool whose place is not in the space (`"{id}: no place 'x' in the model's space"`), and for a place set on a model with no space.

- [ ] **Step 1: tests.**
  - `test_created_at_its_source_place`, `test_entering_a_placed_block_stamps_it`, `test_entering_an_unplaced_block_keeps_it` (read `entity.at` from an `on_enter` hook).
  - `test_clone_starts_where_its_original_is`, `test_batch_starts_at_the_batch_block_or_its_first_member`, `test_unbatched_members_come_out_where_the_batch_is`.
  - `test_header_has_place_and_space_only_when_set`: a placed model's graph has both; a plain model's graph equals what it was (compare key sets: no `place`, no `space`).
  - `test_unknown_place_is_refused`, `test_place_without_a_space_is_refused`.
- [ ] **Step 2:** Run: fail.
- [ ] **Step 3:** Implement. Stamps: `Model.new_entity` (the creating block's place), `ports.transfer` (the one line), Split (clone gets `original.at`), Batch (batch entity), Unbatch (members). Add `"at"` to `_ENTITY_NAMES` in `modelfile.py`.
- [ ] **Step 4:** Run these and `tests/determinism/test_no_space_unchanged.py`: pass. Then `uv run pytest -q`: green.
- [ ] **Step 5:** Commit: `space: blocks and pools sit at places, entities carry a location`.

### Task 3: Move and the `move` row

**Files:** Create `src/vz/blocks/move.py`; modify `src/vz/blocks/__init__.py`, `src/vz/core/trace.py` (`KINDS`). Tests: `tests/blocks/test_blk_move.py`, `tests/golden/test_golden_move.py`.

**Interfaces (produces):**

```python
VIA = ("paths", "straight")
class Move(Block):
    def __init__(self, id, to=None, *, speed=None, via="paths", **kw): ...
    inp, out
```

- `to`: a Place, a place id, `callable(entity[, rng])` returning either, or None (the place of the block `out` is connected to, fixed in `_elaborated`).
- `speed`: number, Dist, or `callable(entity, t[, rng])`, through `as_sampler`; None is the space's speed. The sampled value must be above 0 (`math.inf` allowed).
- On entry: `paths, L = space.route(entity.at, to)` (or `[], space.straight(...)`), `T = 0.0 if L == 0 or v == inf else L / v`, then `model.record("move", entity, self, data={"from", "to", "paths", "length": L, "time": T})`, hold `T`, set `entity.at = to`, send.
- `_removing`: before the interrupt, an unfinished walk sets `entity.at = space.reached(start, paths, to, L * (now - t0) / T)`.
- `params()` adds `to`, `speed`, `via`. Constructor `ValueError`: `via` not in `VIA`; a constant speed not above 0.
- `_elaborated` `SimError`s: no space; `to` is None and the next block has no place; a static `to` that is not a place.

- [ ] **Step 1: golden test.** `Source(interarrival=1, limit=1, place=a) -> Move("walk", to=b, speed=2) -> Sink`, with `a` at (0, 0), `b` at (6, 8), one path. Expected rows: create at 1.0; exit, enter; `move` at 1.0 with `{"from": "a", "to": "b", "paths": ["p1"], "length": 10.0, "time": 5.0}`; exit, enter, destroy at 6.0. Extend `tests/helpers.py::events` only if it drops `data`; otherwise assert the `move` row's data from the table.
- [ ] **Step 2: block tests** in `tests/blocks/test_blk_move.py`:
  - `test_to_defaults_to_the_next_blocks_place`.
  - `test_speed_from_a_callable_and_from_the_space`.
  - `test_via_straight` (no paths drawn; length is the straight line).
  - `test_capacity_is_a_corridor` (`capacity=1`, second walker blocks at the Source).
  - `test_blocked_at_the_destination_is_at_the_destination`.
  - `test_cut_short_then_walks_on_from_where_it_was`: removed at half time into a second Move; that Move's `from` is `{"path": "p1", "at": 5.0}` and its time is half.
  - `test_straight_cut_short_is_a_free_point`, and a paths Move from it is a `SimError` "off the paths".
  - Review focus 2, 4, 5, one test each: `test_no_location`, `test_no_route`, `test_to_callable_returns_no_place`, `test_bad_speed` (0, -1, NaN: parametrized), `test_zero_length_and_infinite_speed`.
- [ ] **Step 3:** Run: fail.
- [ ] **Step 4:** Implement, mirroring `Delay` (`_procs`, `_hold`, `_removing`).
- [ ] **Step 5:** Run both files, then `uv run pytest -q` (the catalog test will name `Move` as missing from `CATALOG`: add the entry now if it fails the suite, the rest of the file work is task 5).
- [ ] **Step 6:** Commit: `Move: a walk that takes distance over speed, recorded as a move row`.

### Task 4: Invariants, stats, `vz run`

**Files:** Modify `src/vz/invariants.py`, `src/vz/stats.py`, `src/vz/cli.py`. Tests: `tests/invariants/test_move_invariants.py`, `tests/unit/test_move_stats.py`.

- [ ] **Step 1: invariant tests.** A valid Move trace passes. One broken trace per rule, each expecting `InvariantError`: a `move` row at a block that is not a Move; for an entity not in that block; twice in one visit; `time` below 0; `length` not a number; a path id not in the header's space; `to` not a place; two consecutive paths that share no place.
- [ ] **Step 2: stats tests.** For the golden model run with 3 walkers of known lengths and speeds: per Move block `mean_distance` and `mean_speed` (distance over time, walks of time 0 left out), and system `mean_distance` per departed root; warmup drops earlier walks. Keys take the shape of the block and system metrics already in `summarize`.
- [ ] **Step 3:** Run: fail. Implement. `check` reads Move block ids and the space from the header.
- [ ] **Step 4:** `vz run` shows a `distance` column in the block table when any block has `mean_distance` (as `mean_blocked` does).
- [ ] **Step 5:** Run: `uv run pytest -q` green. Commit: `move rows: invariants, distance stats, and the vz run column`.

### Task 5: The model file

**Files:** Modify `src/vz/modelfile.py`, `ui/src/look.tsx` (a glyph and family for `Move`). Tests: extend `tests/modelfile/test_problems.py`, `test_build.py`, `test_catalog.py`, `test_describe.py`.

**Interfaces (produces):**
- `_TOP` gains `"space"`. `_BLOCK` and `ResourcePool` gain `"place": Field("place")`. `CATALOG["Move"] = {**_BLOCK, "to": Field("place"), "speed": _TIME, "via": Field("choice", VIA)}`. `ABOUT["Move"] = ("Space", "Walks each entity to a place; the walk takes distance over speed.")`.
- `_CHECKS["place"]`: a string that is a place id of the document's space.
- `build`: `model.space = Space.from_json(doc["space"])` before pools and blocks; a `place` value resolves to its id.

- [ ] **Step 1: tests,** one per static rule of the spec, each asserting the `where` and a phrase of the message:
  - `space` not an object; an unknown key in it, in a place, in a path.
  - a place with no id, a duplicate id across places and paths, an unknown kind.
  - `w`, `h`, `spacing` not above 0; a spot outside its area; a line with one point.
  - a path whose end is not a place.
  - the image: a file name with a folder in it, a suffix that is not `png`, `jpg`, `jpeg`, `webp`, or `svg`.
  - a block's `place` and a Move's `to` naming no place; a `place` or a Move in a document with no `space`.
  - a Move with no `to` whose output leads to a block with no place.
  - a Move some Source reaches with no placed block on the way.
  - a Move with `via: "paths"` whose `to` no path touches.
  - `test_build_gives_the_python_model`: a document and its Python twin give equal rows.
- [ ] **Step 2:** Run: fail. Implement. The space check is its own function, `_space_problems(space, add) -> set of place ids`, called from `problems`; the three Move rules run after the connections are read.
- [ ] **Step 3:** `ui/src/look.tsx`: `Move` in the `flow` family with a glyph (a dashed track ending in an arrowhead). Run `npm --prefix ui run test` and `npm --prefix ui run build`.
- [ ] **Step 4:** Run: `uv run pytest tests/modelfile -q` and the full suite: green.
- [ ] **Step 5:** Commit: `model file: space, place, and Move`.

### Task 6: Validation cases and property tests

**Files:** Modify `src/vz/validation/cases.py`, `tests/property/` (the recipe strategy and builder). Test: `tests/analytical/test_cases.py` picks the cases up by itself.

- [ ] **Step 1:** Case `mm1_walk`: Source (expo, lambda 0.5, at `door`) to a Move (length 3, speed 1.5, so 2.0), a Queue, a 1-capacity Delay (expo, mu 1), a Move (length 4, speed 2, so 2.0), a Sink. Check `mean_time_in_system` against `1 / (mu - lambda) + 4.0 = 6.0`, and the Move's `mean_distance` against 3 and 4 with `tol`.
- [ ] **Step 2:** Case `corridor_erlang_b`: Source (expo, lambda 2) to `Move(capacity=3, on_full="drop")` of length 6 at speed 4 (1.5 per walk) to a Sink. Check `loss_fraction` against Erlang B with offered load 3 and 3 servers, `4.5 / 13`, using `mmck(2, 1 / 1.5, 3, 3)`.
- [ ] **Step 3:** Run `uv run vz validate --case mm1_walk --case corridor_erlang_b`: no FAIL on seeds 11, 13, 17. A FAIL is a bug to find, never a seed to change.
- [ ] **Step 4:** Property recipes: a recipe may carry a small random space (2 to 5 points, a connected set of paths), a placed Source, and Move stages between other stages. The existing properties (invariants, same seed same trace, stats agree with the trace, no `SimError` from a valid recipe) must hold. Run `uv run pytest tests/property -q`.
- [ ] **Step 5:** Commit: `validate: a walk before and after M/M/1, and a corridor as Erlang B`.

### Task 7: The hospital floor, docs, and the full check

**Files:** Create `examples/dogfood/hospital_floor.py` and `.vz.json`; modify `tests/modelfile/test_pairs.py` (`PAIRS`), `docs/superpowers/specs/2026-11-30-vz-core-design.md` (the kinds table and a short "Space and movement" section pointing at the 2D spec), the 2D spec ("Built" section: the decisions above), `AGENTS.md` (layout rows for `space.py` and `blocks/move.py`), `README.md`, `BUILD-LOG.md`.

- [ ] **Step 1:** Write `hospital_floor.py` from `hospital_ed.py` plus a floor in metres: `door`, `triage_line` and `triage_desk`, `waiting` (an area with spots), `lab`, `treatment` (an area with 8 spots), `resus` (an area with 2), `exit`, and paths between them. Moves: door to triage, triage to waiting or resus, waiting to treatment, treatment to exit, and the lab sample's walk. Walking speed `dist.tri(0.9, 1.3, 1.6)` m/s scaled to the model's time unit (minutes). **Write the EXPECTED block in its docstring before running it:** the added mean time in system (total route length over mean speed), the mean distance per patient, and that every count metric of `hospital_ed` moves by no more than its CI.
- [ ] **Step 2:** Run it on 3 seeds; record the results against EXPECTED in `docs/dogfood/` beside the other models' notes. A miss is investigated before anything is tuned.
- [ ] **Step 3:** Write the `.vz.json` twin; add the pair to `PAIRS`; `uv run pytest tests/modelfile/test_pairs.py -q`.
- [ ] **Step 4:** Docs as listed.
- [ ] **Step 5: the full check.** `uv run pytest -q`; `uv run vz validate` (0 FAIL); `npm --prefix ui run test`; `npm --prefix ui run build`; `npm --prefix ui run e2e`; `uv run vz run examples/dogfood/hospital_floor.py --until 3000 --reps 5` and `uv run vz trace` on its output filtered to `--kind move`. `tests/determinism/test_no_space_unchanged.py` still passes with its digests untouched.
- [ ] **Step 6:** Commit: `dogfood: the hospital on a floor; docs for space and Move`. Stop for Harshit's look.
