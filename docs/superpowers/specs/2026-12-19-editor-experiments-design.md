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
