# Build log

What was done when, newest last. One entry per working block: date and time (IST), what happened, where it lives. Entries before 2026-12-01 18:00 are reconstructed from git history.

## 2026-11-30

- **16:58** Phase 1 core design spec (`docs/superpowers/specs/2026-11-30-vz-core-design.md`).
- **17:17 to 17:26** Plan 1, core kernel: distributions, trace recorder, entities, model, port handshake (block, drop), Source, Sink, Delay, Queue disciplines, SelectOutput, trace invariants on every test run, trace-derived stats with confidence intervals, determinism tests, analytical validation (M/M/1, M/M/c, M/M/c/K, M/D/1, Jackson), `vz run`. PR #1.
- **17:31 to 17:41** Plan 2, resources: pools, Seize and Release, Service with preemption (resume, restart, drop), capacity schedules, unit failures, resource invariants and pool stats, Erlang C and priority-queue validation, clinic example. PR #2.
- **17:52 to 18:32** Plan 3, flow blocks: reroute via `on_full`, `accept`, `on_blocked`, `remove()` from any block, Queue reneging and `on_at_head`, routing policies, Batch and Unbatch, Split and Combine, Hold and Wait with `model.signal()`, Custom, impatience and balking validation, assembly example. PR #3.
- **18:41 to 19:26** Plan 4, tools and verification: JSONL traces, `vz validate`, `vz trace`, `vz report`, Ciw oracle, hypothesis property tests, README, spec synced with the implementation. PRs #4 and #5. Phase 1 complete.
- **19:34** Testing phase plan: A dogfooding, then B performance, then D adversarial (`docs/superpowers/plans/2026-11-30-testing-phase.md`).
- **19:38 to 20:50** Part A, dogfooding: factory line, hospital ED, call center, warehouse, (s, S) inventory (`examples/dogfood/`). 30 findings plus 2 later (`docs/dogfood/findings.md`).
- **20:57 to 23:41** Fix round A (`docs/superpowers/plans/2026-11-30-fixes-a.md`):
  - Phase 1: orphan clones, lost sinks, blocked time, root-entity system metrics, rng for callables, Queue priority.
  - Phase 1.5: per-block test suites at 100% line and branch coverage, mutation testing (96.9% killed).
  - Phase 2: patience for resources, `rate_schedule`, busy failure clock, release after send, `where` filters, `Wait(signal_on, on_free)`, Split copies per entity, `Custom.create`, `model.var`.
  - Phase 3: group by attribute, `mean_wait` and time-of-day bins, custom and var summaries, station states, CLI polish, readable report.
  - 30 of 32 findings fixed; F25 and F26 (speed) handed to Part B.

## 2026-12-01

- **11:19 to 11:31** Part B, performance: benchmarks (`bench/`), baseline (`docs/perf/baseline.md`), deep-dive report (`docs/perf/deep-dive.md`): 360k to 490k rows/s, about 20M rows per 8 GB, quadratic dispatcher, C floor 500x faster.
- **12:01** Performance plan, stages 0 to 6 (`docs/superpowers/plans/2026-12-01-performance.md`), and the spec section on performance architecture. Parked: not started.
- **13:48** PR #6 merged: dogfood, fix round A, and perf on main.
- **14:02 to 14:24** Part D, adversarial (branch `adversarial`): attack tests in `tests/adversarial/`, findings D01 to D20 (`docs/adversarial/findings.md`). Overnight-scale hypothesis run (5000 examples, seed 20261201) finds D21: nested Split/Combine deadlock.
- **14:55** Decisions: zero-time loops raise, deadlocks warn at the end of a run, trace data is strict JSON, schema mismatch refused and version mismatch warns.
- **15:11 to 15:40** Fix round D (`docs/superpowers/plans/2026-12-01-fixes-d.md`): 20 of 21 findings fixed, D20 wontfix (documented). Valid-model traces stay byte-identical to main.
- **17:23** Second hypothesis run finds another Split/Combine case; D21 redone as structural pairing (a Split pairs with the Combines reachable from both its outputs). 702 tests pass.
- **18:00** Third overnight-scale hypothesis run started. This build log started.
- **18:10** AGENTS.md added: repo guide for coding agents, including the rule to keep this log.
- **19:15** Third overnight-scale hypothesis run: 5000 passing, 0 failing in 60 min (`docs/adversarial/hypothesis-run-3.txt`). Part D closed; branch `adversarial` ready for review.
- **21:26** PR #7 merged: Part D (adversarial testing, fix round D, BUILD-LOG, AGENTS.md) on main. Performance plan stays parked.
- **22:25** Replay UI design discussion: visual proof for buyers; chunked loading around the playhead with snapshots; React Flow blocks plus a canvas dot layer (approach C). Draft spec `docs/superpowers/specs/2026-12-01-replay-ui-design.md` on branch `replay-ui`.
- **22:38** Replay UI spec approved; build plan written (`docs/superpowers/plans/2026-12-01-replay-ui.md`, 9 tasks).
- **23:50** Replay UI built and checked in a real browser (playwright-cli) on the hospital ED trace (2 reps, until 10000). It found three bugs the unit tests missed, all fixed: `vz serve` crashed (uvicorn.run takes host and port as keywords; the test mock hid it), plain uvicorn has no WebSocket library so `/ws/rows` answered 404 (serve extra is now `uvicorn[standard]`), and React Flow never measured the nodes so they stayed hidden and drew no edges (nodes now live in `useNodesState`). The journey table rounds times to 2 decimals. Counts at t = 2000 matched `stats.levels` on both reps. Screenshots in `docs/replay/`, spec Status set to implemented, README and AGENTS.md updated. 726 passed, 1 xfailed; UI 17 tests; `vz validate` 0 FAIL. Branch `replay-ui`, not pushed.
- **23:45** Replay UI built on branch `replay-ui` (plan `docs/superpowers/plans/2026-12-01-replay-ui.md`): 9 tasks, each reviewed, then a whole-branch review and one fix wave. `vz serve TRACE` works in the browser; 734 tests and 20 UI tests pass. Rulings and follow-ups in `docs/replay/followups.md`. Not pushed.
- **23:46** PR #8 merged: Replay UI (Phase 2) on main. Harshit reviews after merge; design pass for demo visuals pending.

## 2026-12-02

- **Phase 3 discussion started.** Harshit decided a canvas model lives in its own JSON file. The whole phase is mapped in `docs/canvas/phase3-map.md` (seven parts, twelve unknowns, split into 3a model file, 3b editor, 3c run and results). Draft spec for 3a: `docs/superpowers/specs/2026-12-02-model-file-design.md`, awaiting approval. Replay design notes kept in `docs/replay/design-pass.md` for 3c. Branch `canvas-model-file`, not pushed.
- **Model file (3a) spec approved; plan written.** `docs/superpowers/plans/2026-12-02-model-file.md`, 5 tasks: catalog and static check, build, logic as Python text, CLI, the eight example models as files with the same rows as Python. Spec tightened while planning: code is allowed in every field, `on_full` can name a port, `problems` runs no code and `build` reports the rest. Branch `canvas-model-file`, not pushed.
- **Model file (3a) built.** `src/vz/modelfile.py` (catalog, static check, build, logic as Python text) and `vz run model.vz.json`. The proof holds: all eight example models (mm1, clinic, assembly, and the five dogfood models) are written as `.vz.json` files and give the same trace rows as their `.py` versions, 2 replications each (`tests/modelfile/test_pairs.py`). Spec Status set to implemented, with a "Built" section of rulings; README has a Model files section; AGENTS.md updated. 928 passed, 1 xfailed; `vz validate` 0 FAIL. Branch `canvas-model-file`, not pushed.
- **Model file (3a) final review fixed.** Sixteen findings from the whole-branch review, one wave, test first: ids are identifiers, attr defaults are plain values, numbers are finite, dist args and run values are checked, `load` refuses duplicate keys and NaN/Infinity and reads a BOM, `build` copies the document and reports any exception or `SystemExit` from document code located. Spec Built section updated. 981 passed, 1 xfailed; `vz validate` 0 FAIL. Branch `canvas-model-file`, not pushed.
- **Model file (3a) done on branch `canvas-model-file`.** Final re-review clean: all 16 findings addressed, ready to merge. Verified here: 981 passed, 1 xfailed; `vz validate` 0 FAIL. Rulings and follow-ups for the editor spec: `docs/canvas/model-file-followups.md`. Not pushed; waiting for Harshit.
- **Editor (3b) started.** Harshit approved the screen (palette, canvas, settings panel, problems list), pools on the canvas, and three slices. Spec `docs/superpowers/specs/2026-12-02-editor-design.md`, slice 1 plan `docs/superpowers/plans/2026-12-02-editor-shell.md`.
- **Editor slice 1 built on branch `canvas-editor`** (off `canvas-model-file`), inline. `vz edit model.vz.json`: palette, drag, connect, move, delete, rename, undo and redo, save with a stale-file guard, a check after every edit that runs no code, and a generated settings panel for every block type. Checked in a real browser: MM1 built from nothing, saved, and run; the hospital ED file edited and saved gives the same 13,237 rows as its `.py`. 1044 passed, 1 xfailed; 32 UI tests. Not pushed. Next: Harshit looks at the running editor, then slice 2 (rich widgets).
- **Editor slices 2 and 3 built on branch `canvas-editor`**, inline, after Harshit saw slice 1 running ("looks great", no notes). Slice 2 (plan `docs/superpowers/plans/2026-12-02-editor-widgets.md`): a widget for every field kind, a distribution preview sampled by the server from the engine's own distributions, and the format additions (`code` as lines, `notes`, `null` for a Custom `process`). Slice 3: copy, paste, and duplicate over a multi-node selection. Checked in a real browser on the hospital ED file; an edited and saved file gives the same 13,237 rows as its `.py`. 1056 passed, 1 xfailed; 41 UI tests. Not pushed. 3b is complete; next is the PR for `canvas-model-file` and `canvas-editor` when Harshit says, then the 3c spec.
