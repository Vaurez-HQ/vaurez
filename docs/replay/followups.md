# Replay UI: rulings and follow-ups

Built 2026-12-01 with one implementer and one reviewer per task, then a whole-branch review and one fix wave. This file keeps what the build ledger decided and what it left for later.

## Rulings made during the build
- Fixture test only compares; `VZ_WRITE_FIXTURE=1` writes. A test that writes its own expected file can never fail.
- Dots use the `layout()` geometry (ELK node boxes and edge points); edges are drawn as ELK polylines so dots stay on the lines.
- `/api/state` with t below 0 clamps to 0 and returns the rows at t=0.
- Fixtures cover every row kind `apply` handles (asserted in `tests/serve/test_fixture.py`).
- Block counters: Service busy counts units held by entities in the block; Seize busy is pool level (the holder has already moved on).
- Player: when starved, the clock holds at the last applied row; it stops at the end; a seek discards a stale pull; a failed pull or seek pauses with an error and keeps the prior state.
- One loop drives the player; Dots keeps its own draw-only loop.

## Follow-ups (minor, deferred by review)
- Per-frame work: `setView` and the React Flow node rebuild run every frame even when paused.
- Visual polish for demos: dots about 2 px at fit zoom, small flowchart, one contents chart for all blocks, failed units not shown on block counters.
- Server: the cache lock is held on cache hits; the per-rep table cache keeps a second copy in memory; `--host 0.0.0.0` is open to DNS rebinding (warn on start).
- Pull path assumes contiguous seq; assert it in `Index`.
- "Cumulative out" counts destroys at Combine and Unbatch; restrict to Sinks and drops or retitle.
- Slider: commits on any key; pointercancel or blur can leave the preview stuck.
- Layout failure only logs to the console; surface it in the error banner.
- Small parity and robustness gaps: TS `repair` of an absent unit, `RowStream` closed before open, `charts` picks series by title string, cwd-relative example paths in tests, Starlette TestClient deprecation warning.
