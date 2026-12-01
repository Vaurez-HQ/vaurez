# vz Replay UI: design spec (Phase 2)

Date: 2026-12-01
Status: implemented (2026-12-01, branch `replay-ui`)
Builds on: `docs/superpowers/specs/2026-11-30-vz-core-design.md` (roadmap item 2)

## Intent

Visual proof. The people we sell vz to believe the numbers when they watch the system run: entities arrive, queue, get served, leave, and the charts move with what they see. The Replay UI opens a trace file and plays the run back the way AnyLogic shows a running model in its process flowchart view.

## Goals

- `vz serve trace.parquet` opens a local web app showing the model's flowchart (built from the trace header) with entities as dots moving through it.
- Play, pause, speed, scrub forward and backward, jump to any time.
- Every block shows its live state: contents, busy units against total, blocked. The bottleneck is visible without being told.
- Dashboards (queue length, utilization, throughput, waits) are drawn up to the playhead only, in step with the animation.
- Click a dot to see that entity's journey: where it went, how long it waited, how it left.
- Pick the replication to replay (default 0).

## Non-goals (later phases)

- Floor plan or 2D/3D spatial view (Phase 5).
- Editing the model (Phase 3 canvas), live runs (Phase 4), the Tauri shell (Phase 6).
- Performance plan stages; trace row compaction (decided only if the UI proves it needs it).

## Anti-goals (a failure even if it works)

- The picture disagrees with the numbers. Every count, dot, and chart point comes from the trace, never from a guess or an interpolation of state.
- Choppy playback on a busy model at high speed.
- Loading the whole trace into the browser.

## Constraints

- Desktop readiness (core spec): the frontend talks to the backend only over localhost HTTP and WebSocket; the backend is a standalone process (`vz serve --port X`); all file I/O goes through the backend.
- The trace is the single source of truth. No engine change; seeds stay byte-identical.
- The backend is Python (FastAPI) in the `vz` package; the frontend is React.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Everything as SVG in React | simplest; stutters past a few thousand moving dots |
| B | Everything on a WebGL canvas (PixiJS) | smoothest; hand-built blocks, zoom, and hit-testing, nothing reused by the Phase 3 editor |
| **C (picked)** | Blocks in React Flow, dots on a 2D canvas layer above it | React Flow gives nodes, edges, pan, zoom; the same diagram becomes the Phase 3 editor; the canvas keeps dots smooth; dot clicks need our own lookup |

Harshit picked C on 2026-12-01.

## Design

### Loading: chunks around the playhead (decided)

Like chunk loading in a game: the backend streams the part of the trace near the playhead and keeps the browser fed as playback moves. A jump to a random time is a fresh request for that window, with a short load.

State at t comes from **snapshots**: when it opens a trace, the backend replays it once and keeps the full state (which entities are in which block, which units are busy, pool capacity and failures, blocked ports, vars) every N rows. A jump sends the nearest snapshot at or before t plus the rows from there to t; the browser applies them. Playing forward applies the next rows. So the browser only ever handles "here is the state" and "here are the next events".

### Backend (`src/vz/serve/`)

- `vz serve TRACE [--port 8765] [--open]`: reads the trace with `trace.read`, builds the snapshot index, serves the built frontend as static files.
- HTTP:
  - `GET /api/meta`: header (graph, vz version), reps, time range.
  - `GET /api/state?rep&t`: snapshot at or before t plus rows up to t.
  - `GET /api/entity/{id}?rep`: journey (reuses `cli.journey`).
  - `GET /api/series?rep&t0&t1&points`: dashboard series, downsampled (reuses `stats.levels`, `pool_levels`, `var_levels`).
- WebSocket `/ws/play`: the browser sends `{rep, from_t, speed}` or `pause`; the backend sends row batches ahead of the playhead, bounded so the browser holds a small window.
- State is rebuilt by one function shared by snapshots and tests: `apply(state, row)`.

### Frontend (`ui/`, React + TypeScript + Vite; build lands in `src/vz/serve/static/`)

- Flowchart: React Flow, one node type per block kind with an icon and live counters; edges from `graph.connections`. Layout is automatic (left to right) because the trace has no positions.
- Dots: a canvas over the diagram. A dot sits in its block (a row of dots for a queue, slots for a service). A move (exit then enter at the same t) is drawn as a short glide along the edge; sim time does not advance for it.
- Controls: play, pause, speed (sim time per second), a timeline you can drag, a clock, a rep picker.
- Dashboards: charts beside the diagram, drawn up to the playhead.
- Click a dot: a side panel with the journey.

### Correctness check

- State at a random t built from a snapshot plus rows equals state built by applying every row from 0 (property test over the dogfood traces).
- Counts shown at t agree with `stats.levels` and `pool_levels` at t.

## Calls I made (correct any)

- `vz serve` as the command, port 8765, `--open` to launch the browser.
- WebSocket for playback, HTTP for jumps, journeys, and series.
- Automatic left-to-right layout; positions in the model or a layout file come later.
- One replication on screen at a time.
- A move glides along its edge for a short fixed visual time, since moves take no sim time.
- The backend holds the whole trace in memory with pyarrow (`ponytail:` ceiling: traces bigger than RAM; upgrade: read Parquet row groups on demand).
- Charts: uPlot (small, fast with streaming data). Layout: elkjs.

## Built (decisions and deviations)

- Playback uses one WebSocket, `/ws/rows`, not `/ws/play`. The browser sends `{rep, after_seq, count}` and gets `{rows, done}`; the player in the browser owns the clock, speed, and glides. The server stays stateless per request.
- Layout is elkjs. Its edge polylines are drawn as custom React Flow edges (`PolyEdge`), so edges and glide dots share one geometry. Nodes are kept in React Flow state (`useNodesState`); with plain props React Flow never measured them and drew no edges.
- Dots: a canvas child of `<ReactFlow>` sharing its viewport; clicks are caught on the parent and hit-tested in flow coordinates.
- Seeking while dragging the timeline previews the time and commits on release.
- A failed row pull or seek pauses playback with an error banner and keeps the prior state; Retry rebuilds the row stream and re-seeks only when it is not ready.
- Changing the rep returns the clock to t = 0.
- Block counters show contents, blocked, busy over total (capacity summed over the block's pools), and open or closed for gates.
- `uvicorn[standard]` is the serve dependency: plain uvicorn has no WebSocket library and `/ws/rows` answers 404.
- Checked in a real browser on the hospital ED trace (2 reps, until 10000). Screenshots: `docs/replay/flow.png`, `docs/replay/journey.png`.

## Left to the builder

- Snapshot interval N, window size, batch size, glide duration.
- Block icons, colors, and styling.
- The exact state shape sent to the browser.
