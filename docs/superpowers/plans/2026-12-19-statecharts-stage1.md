# Statecharts stage 1: engine, model file, stats, experiments, Bass

Spec: `docs/superpowers/specs/2026-12-19-statecharts-design.md`. Base: `main` at `51604a6`. One worker, inline, test first, one commit per task.

Baseline: before any change, a digest (header without the version, and every row) of every example and dogfood model in both forms (2 replications) and of every validation case on seeds 11, 12, and 13 was taken on `51604a6` (71 digests), and `vz validate` output was saved. Both are compared again at the end.

## Tasks

1. **Spec and plan.** Copy the spec unchanged; this plan.
2. **Declarations** (`src/vz/core/statechart.py`): `state`, `final`, `branch`, `transition`, `statechart`, checked when declared (unknown state, no initial, two triggers, a branch transition with a trigger, a transition out of a final state, internal with two states, a branch with no default and no condition, a composite with no initial). Exported from `vz`.
3. **Agent charts, timed triggers.** A chart on an agent type: the first leaf in the `create` row's attrs, entry actions, then `on_startup`; timeout and rate; guards; exit, action, entry order across composites; cancel on exit; internal; final; branch; `.state` and `in_state`; an `attr` row per change; same-time order (inner first, then declaration order); removal stops a chart.
4. **Conditions, messages, arrival, Main.** `send` from agents and Main to an agent, a population, or `random()`; delivery after the current action, in send order; `on_message`; arrival after `on_arrival`; conditions checked after every action until none fires, 1000 rounds the limit; `model.statechart` for Main with `custom` rows. Name clash with a param or var.
5. **Header and invariants.** `graph.statecharts` (agent type to chart to leaf states) only when a model has charts; invariants check a chart's `attr` value against it.
6. **Stats and experiments.** `per_rep` gains `("population", name, "<chart>.<state>.mean")` and `.final`; experiments accept those names in the `population` scope and check the chart and state against the model. `Population.random` stops copying the agents on every draw (Bass draws once per contact).
7. **Model file.** `statecharts` on an agent type and at the top level: `problems()` (each item in the spec, never raises), `build`, `describe()`.
8. **Golden and property.** One hand-computed golden trace; random statecharts pass the invariants and give the same rows on one seed twice; `problems()` never raises on any JSON value.
9. **Analytical** (in `tests/analytical/`, so `vz validate` is unchanged): Bass acceptance 1 (advertising only, Binomial mean at three times, 400 replications, seeds 1, 2, 3) and 2 (two state chain, time share b / (a + b)).
10. **Bass.** `docs/dogfood/bass.md` with EXPECTED numbers first; `examples/dogfood/bass.py` and `bass.vz.json` (equal rows, added to the pairs test); `bench/bass.py` for acceptance 3 and 6 (the mean curve of 30 replications within 2% of N of the closed form at ten times, and the wall time). Acceptance 4 is task 3 and 4's trigger tests, each with a hand-computed trace.
11. **Close.** Identity against the baseline digests; full suite; `vz validate` unchanged; UI unit and browser tests (the UI is untouched; the browser test that opens every example opens Bass too); "Built: stage 1" in the spec; two `BUILD-LOG.md` entries (the Phase 7 stage 3 merge, and this stage); one pull request, not merged.
