# Experiments in the editor, stage 1 (server): plan

Spec: `docs/superpowers/specs/2026-12-19-editor-experiments-design.md`. Base: `main` at `f142dc5`. Branch `orchestrator/vz-15/editor-experiments`. Test first, one commit per task. No UI change in this stage.

Baseline, taken on an exported copy of `f142dc5` before any change: the trace digests (every example and dogfood model in both forms, every validation case), `vz validate` output, and the result files of the five shipped recipes (`vz experiment --out`).

## Tasks

1. **Engine helpers in `src/vz/experiments.py`**, no number changes:
   - `run_experiment` gains `on_rep(case, rep)`, passed to `Model.run` (progress per replication).
   - The checks at the head of `run_experiment` move into one function; `check_recipe(model_path, spec)` returns `{"problems": [...], "cases": n}` from it and never raises.
   - `choices(doc)`: inputs (Main params; every scalar leaf of a pool's, a block's, or the space's catalog fields, kept only when `_bind` accepts it) with the current value, and metrics per scope (system; each block with the metrics its type measures; each pool; each traced var of Main; each population, with `<chart>.<leaf>.mean` and `.final` per statechart of its agent).
   - `swings(result)`: per metric and axis of a sensitivity result, the low and high mean (baseline included), sorted by swing.
   - `dumps_recipe(spec)`: the file text in the shipped recipes' layout (a key per line; one input and one metric per line). Each shipped recipe read and dumped gives its own bytes.
   Tests: `tests/experiments/test_exp_editor.py`: every choice binds; every shipped recipe's inputs and metrics are offered; the problems of a wrong recipe; `on_rep` order; same results with and without the callbacks.
2. **File routes in `src/vz/serve/edit.py`**: `GET /api/experiments`, `GET/PUT/DELETE /api/experiment`, `POST /api/experiment/rename`, `GET /api/experiment/choices`. Each takes `file=` (the open model) as every model route does. Names are bare file stems checked like model names. PUT with content equal to the file's (JSON equality that keeps 1 and true apart and key order) writes nothing. Tests: `tests/serve/test_experiments.py`.
3. **Run and results**: `python -m vz.serve.runner --experiment RECIPE OUT` reports `{"cases","reps"}`, `{"case","rep"}`, `{"finished"}`, `{"done"}` or `{"error"}` lines. The server runs one at a time and not beside a model run (and a model run not beside it), writes into a hidden temporary folder beside the recipe, and on success swaps it in as the kept result `<name>.vzexp/`; cancel kills the child and keeps the last result. `GET /api/experiment/run`, `DELETE /api/experiment/run`, `GET /api/experiment/result` (settings, cases without replications, summary, distributions, swings, whether the recipe or model changed since), `GET /api/experiment/result.csv?table=replications|summary`. Tests: progress, cancel, refusal with problems, refusal beside a model run, results equal to `run_experiment` on the same copy.
4. **Close**: full suite, UI unit and browser tests, UI build, `vz validate` and digests against the baseline, the five recipes' result files against the baseline; "Built: stage 1" in the spec; build log; one pull request, not merged.
