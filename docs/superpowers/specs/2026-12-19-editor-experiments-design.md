# Experiments in the editor (Phase 9): design

Date: 2026-12-19. Author: the orchestrator, under Harshit's standing grant for Phases 7 to 10. Builds on Phase 6 (experiments: `src/vz/experiments.py`, `vz experiment RECIPE --out DIR`, spec `docs/superpowers/specs/2026-12-11-experiments-design.md`) and Phases 7 and 8.

## Intent

Parameter Variation, Monte Carlo, and Sensitivity Analysis run today from the Python API and the command line only. A recipe is a `.vzexp.json` file written by hand. In AnyLogic an experiment is an item in the project tree with a properties page and a Run button, and its results are charts on screen. The team will not write JSON. This phase puts experiments in the editor: make one, set it up from pick lists, run it, watch progress, read the results, and keep them.

## Goals

1. The Model tree lists the experiments of the open model; an experiment is made, renamed, duplicated, and deleted there.
2. An experiment page: mode, run settings, inputs picked from what the model has, values per input, metrics picked from what the model can report.
3. Run from the screen with progress and cancel, in a child process, as an ordinary run does today.
4. Results on screen per mode, with a table and CSV download.
5. The file written is the existing recipe format, so the command line and the editor run the same file and give the same numbers.

## Non-goals (later)

- New experiment modes (optimization, calibration, compare runs). Optimization is its own phase.
- Parallel replications (the performance plan).
- Charts placed on the model's canvas (Phase 10).
- Experiments over a Python factory model; the editor works on model files.

## Anti-goals

- A second recipe format, or editor-only settings in a side file.
- A change to `run_experiment`'s numbers. The engine side is done; this phase is a face for it.
- Running in the server's own process.

## Constraints

- Existing traces and `vz validate` output unchanged. Every shipped recipe gives the same result files as on `main` before this phase.
- A recipe opened and saved with no edit is written back byte for byte, or not written at all.
- House rules in `AGENTS.md`.

## Approaches considered

1. **An experiment page in the centre of the editor, opened from the Model tree, over the existing recipe file** (chosen). Nearest to AnyLogic, and one format.
2. **A fourth top tab "Experiments" beside Edit, Replay, Results.** Simple, but hides experiments from the tree, where every other model item lives, and gives nowhere natural for several experiments.
3. **Experiments stored inside the model file.** One file to share, but it breaks the command line's recipe files and the rule of one format.

## Design: files

- An experiment of model `M.vz.json` is any `*.vzexp.json` in the same folder whose `model` is `M.vz.json`. Its name in the tree is the file name without the ending.
- New experiments are written as `<name>.vzexp.json` beside the model. Rename renames the file. Delete asks first (it removes a file) and moves nothing else.
- Results are kept beside the recipe in the folder the run stores its last run today, one result per experiment, replaced by the next run. The builder follows what `/api/run` already does for the last run and says where in the Built section.

## Design: server

In `src/vz/serve/edit.py`, beside the run routes:

| Route | Does |
|---|---|
| `GET /api/experiments` | the experiments of the open model: name, mode, whether a result is kept |
| `GET /api/experiment?name=` | the recipe, and `problems` (never raises) |
| `PUT /api/experiment?name=` | check and save; unchanged content writes nothing |
| `POST /api/experiment/rename`, `DELETE /api/experiment?name=` | as named |
| `GET /api/experiment/choices` | what the open model offers: inputs (Main params; pools with their capacity and schedule paths; block fields that take a number or a distribution parameter) each with its current value, and metrics (per block, pool, var, population, and system, the names `per_rep` gives) |
| `POST /api/experiment/run?name=` | start in a child process; one at a time, and not while a model run is going |
| `GET /api/experiment/run` | state: going with cases done of total and replications done, finished, cancelled, or failed with its message |
| `DELETE /api/experiment/run` | cancel |
| `GET /api/experiment/result?name=` | the kept result: settings, cases, summary rows, distributions, and for sensitivity the swings |
| `GET /api/experiment/result.csv?name=&table=` | the files `vz experiment --out` writes |

`choices` is the one new piece of logic: it reads the model's `describe()` and the experiment binding rules in `experiments.py`, so the editor offers only what `_bind` accepts. A recipe written by hand with a binding the list does not offer still opens and runs; the page shows that input as text.

## Design: editor

- **Model tree**: a group **Experiments** under the model, with one row per experiment and its mode icon. Right click on the group: New experiment (Parameter Variation, Monte Carlo, Sensitivity Analysis). Right click on a row: rename, duplicate, delete.
- **Experiment page** (a tab in the centre named after the experiment, beside Main and the agent types). Sections that fold, in the Properties manner:
  - **General**: mode, until, warmup, seed, replications.
  - **Inputs**: a table. Add picks from `choices`; each row shows the input's name, what it binds, and the model's current value. Per mode the value column is: a list or a from, to, step range (Variation; the page shows how many cases the grid makes); a distribution with its numbers (Monte Carlo sampled), or nothing (Monte Carlo over seeds); low and high (Sensitivity).
  - **Metrics**: a table. Add picks scope, item, and metric from `choices`; the name is editable.
  - **Problems** for the recipe show in the bottom dock with the model's.
- **Run experiment** button on the page; progress as "case 3 of 5, replication 12 of 30" with Cancel. The top Run button stays the model's run.
- **Results** on the same page, below the setup, once a result is kept:
  - Variation: per metric, mean with its confidence interval against the input (a line for one numeric input; bars per case otherwise), and the summary table.
  - Monte Carlo: per metric, a histogram with mean and the 5 and 95 percent marks, and the summary table.
  - Sensitivity: per metric, a tornado chart (inputs sorted by swing), and the table.
  - Download CSV for each table. A result made from an older version of the recipe says so ("setup changed since this result").
- Charts use `uplot`, already in the UI. No new dependency.

## Acceptance

1. **Kanjurmarg scenarios** built from nothing in the editor in a browser test (Parameter Variation over `multiplier`, the five metrics): the saved file is equal as JSON to `examples/dogfood/kanjurmarg_scenarios.vzexp.json`; run on screen, its summary numbers equal `vz experiment` on the shipped recipe, to the last digit.
2. **Hospital**: the three shipped `hospital_floor` recipes (variation, monte carlo, sensitivity) open, show their inputs and metrics from the pick lists, save unchanged byte for byte, and one of each mode runs on screen at a reduced size (fewer replications, set in the test's copy) with results equal to the command line's for the same copy.
3. **Cancel** stops a running experiment within a few seconds and leaves the last kept result in place.
4. **A wrong recipe** (unknown input, a metric the block cannot give, an empty grid) shows its problem in the dock and Run is refused with that message.
5. Every existing example and recipe: traces and result files unchanged.

## Tests

Server (each route; `choices` against `_bind` for every input kind, so nothing offered is refused and every shipped recipe's inputs are offered), unit (the page's state: grid count, range to list, mode switch keeps what still applies), browser (the acceptance above), and the existing suites.

## Stages (one pull request each, in order)

1. Server: routes, `choices`, the child process run with progress and cancel, results.
2. Editor: tree, page, run, results, acceptance.

## Calls (made by the orchestrator on 2026-12-19; Harshit may overturn any)

- Experiments stay separate recipe files beside the model, shown in the tree by matching their `model` key.
- The experiment page is a centre tab, not a fourth top tab.
- One experiment runs at a time, and not during a model run.
- One kept result per experiment, replaced by the next run.
- No new modes in this phase.
- Two staged pull requests by one worker.

## Left open

- Optimization and calibration; comparing two results; parallel runs.
- What the builder decides beyond this goes in a "Built" section per stage.

## Built: stage 1 (server)

Built on 2026-12-19 on branch `orchestrator/vz-15/editor-experiments` from `f142dc5`, plan `docs/superpowers/plans/2026-12-19-editor-experiments-stage1.md`. Code: `src/vz/experiments.py` (the engine side), `src/vz/serve/edit.py` (routes), `src/vz/serve/runner.py` (the child process). Tests: `tests/experiments/test_exp_editor.py`, `tests/serve/test_experiments.py`. No UI change. Calls made beyond the text above:

- **Every route takes `file=`**, the open model, as every model route does; the server serves a folder, so it has no one open model. `name` is the bare experiment name; a name with a slash or a NUL, or starting with a dot, is refused (400).
- **The kept result is the folder `<name>.vzexp` beside the recipe**, holding the three files `vz experiment --out` writes. `/api/run` keeps its last run in a temporary folder that goes with the server; a kept experiment result outlives the server, which the spec's "keep them" and "whether a result is kept" ask for, so it is written beside the recipe instead. A run writes into a hidden folder `.vz-experiment-*` beside the recipe, which becomes `<name>.vzexp` when the run finishes; a cancel or a failure removes it and leaves the last result as it was.
- **Rename and delete take the kept result with the recipe.** Delete removes the recipe file and its result folder, nothing else. Rename, delete, and save of the running experiment are refused (409).
- **A model run and an experiment run exclude each other both ways**: `/api/run` is refused while an experiment runs, as an experiment is while a model runs.
- **Listing**: an experiment is listed when its `model` is the open model's file name. A recipe file that does not read is listed too (it may be this model's), so the page can show its problem or delete it. A recipe whose `model` names another file is not this model's: opened by name it shows one problem at `model` and is not checked further (so no file outside the folder is read through it).
- **Problems**: `check_recipe` runs the checks `run_experiment` makes before its first case (moved into one function, `_prepare`, in the same order) and gives the first problem as `{"where", "message"}`, the words a run would stop with, plus the number of cases. One problem at a time, as the command line stops at one. What only a model's constructor refuses (0.5 servers) is still found at its case: the run fails with the case and its inputs named.
- **Save**: the body is `{"recipe", "create"}`; `recipe.model` must be the open model's file name. A recipe equal as JSON to the file (1 and 1.0 one number, true not 1, keys in the same order) writes nothing, so the page's `JSON.stringify` turning `1.0` into `1` does not rewrite a shipped file. A changed recipe is written in the shipped files' layout (`dumps_recipe`: a key per line, an input, a metric, or a baseline value per line; each shipped recipe dumped gives its own bytes). A recipe is saved with its problems, as a model is. No stale-file stamp, unlike the model: a recipe is small and edited only here.
- **Choices**: an input is offered for each Main param and each number or flag under a pool's, a block's, or the space's catalog fields that `_bind` accepts (so schedule times, failure numbers, and distribution parameters are offered; code is not), each with its value, its field kind, and a suggested name (`<id>_<path>`, made unique). Agent type params are not inputs, as in `_bind`. Metrics: system; per block those its type measures (`ONLY_AT`); per pool; per traced var of Main; per population, with `<chart>.<leaf>.mean` and `.final` for each statechart of its agent type.
- **Progress**: `run_experiment` gained `on_rep(case, rep)`, passed to `Model.run`'s `on_rep`; no number changes. The status while running is `{"state": "running", "name", "file", "cases", "reps", "done", "case", "rep", "elapsed"}`: `done` cases of `cases`, and replication `rep` of `reps` in case `case`. Ended states: `done`, `cancelled`, `failed` with `error`.
- **Result**: `GET /api/experiment/result` gives `settings`, `version`, `cases` (without their replication rows), `summary`, `distributions`, `swings`, `recipe_changed` (the recipe now differs from the one the result was made from), and `model_changed` (the model file's SHA-256 differs). `swings` (sensitivity only): per metric, the baseline mean and per axis the lowest and highest mean over its points and the baseline, widest first. `result.csv?table=` takes `replications` or `summary`; the bytes are the kept files'.
- **Run refused with a problem** answers 422 with the detail `"<where>: <message>"`.
- **`vz edit` stops a running experiment on exit**, as it stops a model run: `Experiments.close` kills the child, waits for it, and removes its hidden work folder, since the thread that follows the run is a daemon and may not get to it. Found by the review of PR #28.
- **An experiment child that cannot start** (out of processes or open files) leaves no work folder; the page gets a 400 naming the cause. **A kept result that does not read** (cut short, or not an experiment result) is a 422 saying so and to run the experiment again, not a 500. Both from the review notes on PR #28.

## Built: stage 2 (the editor)

Built on 2026-12-19 on branch `orchestrator/vz-15/editor-experiments-ui` from `03dc389`, plan `docs/superpowers/plans/2026-12-19-editor-experiments-stage2.md`. Code: `ui/src/edit/experiments.ts` (every recipe edit as a pure function, and the result views), `Experiment.tsx` (the page), `ExperimentResults.tsx` (charts, table, downloads), and the tree, tab, and dock in `Tree.tsx` and `Editor.tsx`. Tests: `experiments.test.ts`, `tree.test.ts`, `ui/e2e/experiments.spec.ts` (seven browser tests: the four acceptance items, the tree's four actions, and open with no write). Calls made beyond the text above:

- **Recipe edits save themselves** a moment (300 ms) after the last one, with no Save button and no undo: a recipe is small, and the server writes nothing when it is unchanged, so a recipe opened and not edited is never written. New, rename, duplicate, and delete act on disk at once. An edit and its undoing on a shipped hospital recipe gives the shipped bytes again. A recipe holding `1.0` (Kanjurmarg's grid) is written as `1` once edited on the page, since the page's numbers do not keep the difference; equal as JSON, the same numbers.
- **New** asks for the name (a file name: no slash, no leading dot), then writes the recipe with the model's own `run.until`, `run.replications`, and `seed` as its start (1000, 10, and 1 without them; Monte Carlo at least 2 replications). The keys are the shipped files' in their order; `warmup` appears only once set above 0.
- **Sensitivity values are a list, as Variation's**, with the same from, to, step helper, not only low and high: the shipped hospital recipe has five values on one axis, and a list holds low and high too.
- **Monte Carlo inputs** are fixed (the cases differ by seed) until given a sampler: uniform, triangular, or choices, with its numbers typed as a list. Draws show in General once an input is sampled; no sampled input leaves no `sampling` key.
- **A mode switch** keeps inputs, metrics, and run settings; a value list moves between Variation and Sensitivity; from Monte Carlo each input starts at the model's value.
- **Input names are editable** (an identifier), and the rename follows into the lists, the sampler, and the baseline. The suggested name is the choice's (`doctors_schedule_0_1`); a metric's is `<item>_<metric>`.
- **While an experiment tab shows**, the Properties panel is hidden to give the page room. Several experiment tabs may be open; each closes with its x.
- **The recipe's problems** are listed in the bottom dock under the model's, tagged with the experiment's name, counted in the Problems tab but not against the model's Run. Run experiment is not disabled by them: the server refuses with the problem's words, which the page shows.
- **Run experiment** saves first, asks the model's trust question when the model holds code (one answer per file, shared with Run), and asks the server how it goes four times a second while it runs, as Run does.
- **Charts** (uPlot, no new dependency): Variation draws a line when exactly one input varies and it is a number, else bars per case with the low and high of the interval as marks; Monte Carlo's mean is the mean of the replications (fixed) or of the case means (sampled), its 5 and 95 percent marks the server's; the tornado is drawn in uPlot's draw hook, each bar from the lowest to the highest mean an input gave (the baseline included), widest first.
- **The summary table** shows numbers to six significant digits; each cell holds the full number (its `data-value` and title), which the browser test compares with `vz experiment`'s `summary.csv` as numbers (Python writes `280.0`, the page `280`).
- **"Setup changed since this result"** also says when the model file changed since (stage 1's `model_changed`); it updates after each save.
- **Leaving the page does not lose an edit.** The page sends a pending edit when it closes (another tab, its x, a tree row), to the name it was made under; rename, duplicate, and delete from the tree send it first, so a rename carries it into the moved file and no late save brings the old name back. Found by the review of PR #29.
- **Saves live in `ui/src/edit/saver.ts`** (one at a time, a moment after the last edit, sent at once when the page closes), unit tested without a screen. **A failed save is sent again** by the next flush, and Run experiment goes only when the file holds the recipe on the screen; else it is refused with "not saved" and the reason. **A Variation line ticks at its tested values** when there are 12 or fewer. The page's boxes are text inputs, so they take the editor's field style. From the second review round of PR #29.
