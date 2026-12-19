# AGENTS.md

Guide for coding agents working in this repo. Read it before changing anything.

## What vz is

A discrete-event simulator on SimPy, built to compete with AnyLogic. Phase 1 is the headless core: a domain-neutral block library, resource pools, and a trace that records every event. Stats, reports, and validation all derive from the trace. Built since: the Replay UI (`vz serve`), model files (`.vz.json`), the model editor with Run, Replay, and Results (`vz edit`), and experiments (`vz experiment`). Later phases: performance work (planned, parked), live mode, 2D/3D, desktop, and verticals.

**The trace is the single source of truth.** Every movement goes through ports and every seize, release, and preemption goes through the dispatcher, so user code is recorded and invariant-checked like built-in blocks. A seed gives a byte-identical trace; keep it that way.

## Layout

| path | what |
|---|---|
| `src/vz/core/` | `agent.py` (agent layer: `Agent`, `param`, `var`, `event`, populations, `Main`, `after`, agent movement; spec `docs/superpowers/specs/2026-12-19-agent-layer-design.md`), `statechart.py` (statecharts: `statechart`, `state`, `branch`, `final`, `transition`, messages and `send`, conditions settled after each action; spec `docs/superpowers/specs/2026-12-19-statecharts-design.md`), `data.py` (data elements: `dataset`, `statistics`, `histogram_data`, `output`, each add a `custom` row; charts' form and source checks; spec `docs/superpowers/specs/2026-12-19-charts-data-design.md`), `model.py` (Model, Var, Main's elements, `chart`, run loop), `ports.py` (offer/accept handshake, the only place entities move), `block.py` (Block base), `trace.py` (schema, recorder, read/write), `entity.py`, `callables.py` (rng-by-arity convention), `errors.py` |
| `src/vz/blocks/` | Source, Sink, Delay, Move, Queue, SelectOutput, Seize, Release, Service, Batch, Unbatch, Split, Combine, Hold, Wait, Custom |
| `src/vz/resources/` | `pool.py` (pools, schedules, failures), `dispatch.py` (requests, grants, preemption) |
| `src/vz/dist.py` | distributions, `as_sampler`, `rate_schedule` |
| `src/vz/space.py` | `Space`: places (point, area, line), paths, walls, and `route` (the shortest way over the paths). A block or pool takes `place=`; an entity carries its location in `.at`; `blocks/move.py` walks it and records a `move` row. Spec: `docs/superpowers/specs/2026-12-06-2d-animation-design.md` |
| `src/vz/stats.py`, `report.py`, `cli.py`, `invariants.py` | summaries, HTML report, `vz` CLI, trace invariants |
| `src/vz/experiments.py` | `run_experiment`: Parameter Variation, Monte Carlo, and Sensitivity Analysis as lists of cases, each an ordinary `Model.run` on a fresh model; inputs bound to model file settings or passed to a Python factory; `results.json`, `replications.csv`, `summary.csv`. `vz experiment` in `cli.py` prints from it. Spec: `docs/superpowers/specs/2026-12-11-experiments-design.md` |
| `src/vz/modelfile.py` | model files (`.vz.json`): `CATALOG` of block fields, `problems` (static check, runs no code), `build` and `load` (the same `Model` the Python API builds) |
| `src/vz/serve/` | `vz serve`: FastAPI app (`app.py`), state replay and snapshots (`state.py`), chart series and what each model chart draws (`series.py`: `chart_data`); serves the built UI from `static/` (gitignored). `vz edit`: the editor server (`edit.py`: serves one working folder and only the `.vz.json` files in it, `inside` is the gate; list, open, check without running code, save, save as, rename, and run: one child process per run, `runner.py`, then the replay routes and the report on the last run; and the experiments beside a model: recipe files, `choices`, one experiment run at a time as a child process, the kept result `<name>.vzexp`) |
| `ui/` | Replay UI (with the Dashboard of the model's charts: `Dashboard.tsx`, `dashboard.ts`, the TypeScript port of `chart_data`) and, in `ui/src/edit/`, the model editor (`doc.ts` and `space.ts`: every edit as a pure function on the document; `FloorEdit.tsx`: the floor editor; `analysis.ts`: charts as pure edits; `follow.ts`: a rename followed into chart sources) and, in `ui/src/floor/`, the replay's Floor view (`geometry.ts` and `scene.ts`: no DOM, pinned to Python by fixtures; `expr.ts`, `run.ts`, `shapes.ts`: a drawing's JavaScript, what it can read, and how shapes draw; `Floor.tsx`: the canvas): React, TypeScript, Vite, React Flow, elkjs, uPlot; vitest tests; Playwright browser tests in `ui/e2e/`; builds into `src/vz/serve/static/` |
| `src/vz/validation/` | analytical cases behind `vz validate` |
| `tests/` | `blocks/` (one suite per block), `unit/`, `golden/`, `analytical/`, `oracle/` (Ciw), `property/` (hypothesis), `determinism/`, `invariants/`, `adversarial/`, `modelfile/`, `experiments/` |
| `examples/`, `examples/dogfood/` | small examples; eight dogfood models (`hospital_floor` is the one with a space and blocks; `kanjurmarg` is an agent model with no blocks, checked against an AnyLogic reference by `bench/kanjurmarg.py`; `bass` is a statechart model checked against the Bass curve by `bench/bass.py`), each with its EXPECTED numbers written before it ran; each `.py` has a `.vz.json` twin that gives the same trace rows (`tests/modelfile/test_pairs.py`); four `hospital_floor_*.vzexp.json` experiment recipes |
| `bench/` | performance benchmarks and floors |
| `docs/superpowers/specs/2026-11-30-vz-core-design.md` | the design spec; every behavior decision lands here |
| `docs/superpowers/plans/` | one plan per phase or fix round |
| `docs/dogfood/`, `docs/adversarial/` | findings ledgers |
| `docs/perf/` | baseline and deep-dive performance reports |
| `BUILD-LOG.md` | what was done when |

## Commands

```sh
uv sync                                 # install (dev)
uv run pytest -q                        # full suite, about 90 s; invariants checked on every Model.run
npm --prefix ui ci && npm --prefix ui run build   # build the replay UI (needed by `vz serve`)
npm --prefix ui run test                # UI unit tests (vitest)
npm --prefix ui run e2e                 # browser tests (Playwright; build the UI first; starts its own `vz edit` on port 8790)
uv run pytest tests/adversarial         # attack tests
uv run vz validate                      # analytical cases on 3 fixed seeds: expect 0 FAIL
uv run vz run examples/mm1.py --until 1000 --reps 5
uv run vz run examples/mm1.vz.json --until 1000 --reps 5   # the same model as a file
uv run vz experiment examples/dogfood/hospital_floor_variation.vzexp.json --out /tmp/variation   # a recipe: variation, monte_carlo, or sensitivity
uv run vz edit examples/mm1.vz.json --open                  # the model editor (needs the UI build)
uv run vz edit examples --open                              # the same, on a folder: the start screen
VZ_HYP_EXAMPLES=5000 VZ_HYP_UNTIL=200 VZ_HYP_DEPTH=3 VZ_HYP_WIDTH=4 \
  uv run pytest tests/property --hypothesis-seed=20261201   # overnight-scale property run, about 25 min
```

## Workflow

- Each phase goes: spec section, then a plan in `docs/superpowers/plans/`, then execution. A fix round works from a findings ledger.
- TDD. A finding gets a test first; a known bug is a `strict` xfail asserting the wanted behavior, so a fix flips it.
- Defaults keep behavior. Valid models must keep byte-identical traces: check the golden tests and compare the dogfood traces against `main` before merging an engine change.
- Every new trace kind gets invariants, a golden test, and a spec note.
- Mark ledger rows `fixed <sha>`, `wontfix <reason>`, or `open`.
- Statistical checks use the 99% CI on fixed seeds. Never tune a seed to make a test pass; check a suspect result on 3 seeds.
- Work on a branch. Push, PR, and merge to `main` only when the maintainer asks; merges are merge commits.

## BUILD-LOG.md

Keep `BUILD-LOG.md` current. At every stop (a phase or fix round done, a PR merged, a decision made, an overnight run's result) append one short entry, newest last: date and time, what happened, and where it lives (plan, ledger, PR, commit). Commit it with the work or right after.

## Writing and commits

- No em dashes or en dashes anywhere: code, comments, docs, commit messages. Use a period, comma, colon, semicolon, or parentheses.
- Commit messages say what changed and why. No `Co-Authored-By` or other AI attribution lines.
- Git author email: harshit@hsbhandari.com.
- Short, plain sentences in docs. Put long material in a file under `docs/`, not in chat.
- Lazy and minimal: no abstraction nobody asked for, no new dependency if avoidable. Mark a deliberate shortcut with a `ponytail:` comment naming its ceiling and the upgrade path.

## Rules for user-facing behavior

- Bad user input is an error with a clear message naming the block, never a silent wrong result or a hang. Prefer `SimError(f"{block.id}: ...")`.
- User callables may take the replication rng as one extra trailing positional argument (`vz.core.callables.call`).
- Trace row data is strict JSON. Sampled times are numbers >= 0 (`math.inf` allowed).
