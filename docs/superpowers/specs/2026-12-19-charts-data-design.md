# Charts and data elements (Phase 10): design

Date: 2026-12-19. Author: the orchestrator, under Harshit's standing grant for Phases 7 to 10. Builds on Phases 7 to 9. Reference: AnyLogic's Analysis palette (recon section 2.12: Data Set, Statistics, Histogram Data, Histogram2D Data, Output; Bar Chart, Stack Chart, Pie Chart, Plot, Time Plot, Time Stack Chart, Time Color Chart, Histogram, Histogram2D).

## Intent

Vaurez draws charts, but the modeller does not choose them: the replay has a fixed side column, the report has fixed sections, and the floor has one Chart tool bound to one series. In AnyLogic the modeller drops a Time Plot or a Histogram on the model, binds it to values, and collects their own statistics with data elements. Kanjurmarg's AnyLogic model has a Time Plot and a Histogram fed by two Histogram Data elements; Vaurez's rebuild has neither. This phase adds the data elements to the engine and the chart elements to the model, the replay, the report, and the editor.

## Goals

1. Data elements on Main and on agent types: Data Set, Statistics, Histogram Data, Output.
2. Chart elements placed by the modeller: Time Plot, Time Stack Chart, Plot, Bar Chart, Stack Chart, Pie Chart, Histogram.
3. A chart series binds to anything the trace already gives (a var, a population's size, a state count, a pool's use, a block's contents) or to a data element.
4. Charts show live in the replay, in the report, and in the editor's Results; data elements are experiment metrics.
5. An Analysis palette section in the editor, with properties in AnyLogic's manner.

## Non-goals (later)

- Histogram2D Data, Histogram2D, and Time Color Chart. No model on disk uses them.
- Controls (sliders, buttons) and live mode: Phase 11.
- Export of chart data to Excel or a database: Phase 13.

## Anti-goals

- A new trace kind or a schema change; existing traces stay byte-identical.
- Charts that compute in the engine. A chart is presentation: it reads the trace. Only data elements run in the model.
- A new chart library. The replay uses `uplot` and the report uses Plotly; both stay.

## Constraints

- Every existing example, dogfood model, recipe, and validation case gives what it gives on `main` before this phase.
- The same seed gives the same rows.
- House rules in `AGENTS.md`.

## Approaches considered

1. **Data elements in the engine that record `custom` rows; charts as pure presentation over the trace** (chosen). One source of truth, and every chart works on a saved trace with no rerun.
2. **Charts computed live from model objects, as AnyLogic does.** Cannot replay, cannot report from a trace, and breaks the rule that the trace is the truth.
3. **Charts only, bound to existing trace series, no data elements.** Smaller, but the modeller cannot collect their own numbers (a wait they define, a per minute utilization), which is what Histogram Data and Statistics are for.

## Design: engine

New module `src/vz/core/data.py`, exported from `vz` as `dataset`, `statistics`, `histogram_data`, `output`. Declared on an agent type as class attributes, and on Main with `model.dataset(name, ...)` and so on, as Phase 7's elements are.

| Element | Declared | Used |
|---|---|---|
| Data Set | `dataset(value=None, every=None, first=0, keep=None)` | with `value` and `every`, samples (now, value(self)) on that cycle; always `self.<name>.add(x, y)` by hand. `keep` holds only the latest N in memory. |
| Statistics | `statistics(continuous=False)` | `add(v)`; then `count`, `mean`, `min`, `max`, `std`, `sum`, and `ci(0.95)`. With `continuous=True`, `add(v)` sets a level and the mean is weighted by time up to now. |
| Histogram Data | `histogram_data(bins=10, low=None, high=None)` | `add(v)`; `count`, `mean`, and `bins()` as (low, high, count). With no range, bins are fixed from the data at the end of the run (the trace holds the values, so nothing is lost). |
| Output | `output(value)` | a callable of the owner worked out once when the run ends; one number per replication. |

- Sampling a Data Set on a cycle is one timeout with a callback, as an event is; no process.
- Each `add` records a `custom` row with block null: `{"data": name, "v": v}` (and `"x"` for a Data Set; `"owner"` the agent id when on an agent). An Output records one such row at the end. The header gains `graph.data` (name, kind, owner type, and the declared numbers) only when the model has data elements.
- Reset per replication. Warmup: rows before the warmup are recorded but left out of the stats, as everywhere else.
- A data element may not share a name with another element of its owner.

### Stats, experiments

- `per_rep` gains `("data", name, m)`: for Statistics and Histogram Data `count`, `mean`, `min`, `max`, `std`; for a Data Set `count`, `mean`, `last`; for an Output `value`. An element on an agent type pools every agent's values under the type's element name.
- Experiments: metric scope `data` with those names. Phase 9's `choices` offers them.

## Design: model file

Additive, still `vz_model: 1`.

- `data` on the top level (Main) and on an agent type: `[{"name", "kind": "dataset" | "statistics" | "histogram" | "output", ...the declared values, "x", "y"}]`. Code values follow the existing rule (JSON, or the code form the file already uses).
- `charts` on the top level: `[{"name", "kind": "time_plot" | "time_stack" | "plot" | "bar" | "stack" | "pie" | "histogram", "title", "x", "y", "w", "h", "series": [{"title", "source": [scope, id, metric], "color"}], "window", "y_min", "y_max", "legend"}]`.
- A source is `["var", name]`, `["population", name, "size"]`, `["population", name, "<chart>.<state>"]`, `["pool", id, "in_use" | "utilization"]`, `["block", id, "contents"]`, or `["data", name]`. Which sources a kind takes: time kinds take any series over time; `plot` takes Data Sets; `histogram` takes Histogram Data and Statistics; `bar`, `stack`, and `pie` take the current value of any source.
- `problems()` reports, without raising: an unknown source, a source the kind cannot draw, no series, a name clash.

## Design: replay and report

- **Replay** gains a **Dashboard** view beside Flow and Floor, shown when the model has charts: the charts in the arrangement the modeller gave them, live at the playhead. Time kinds draw up to the playhead (a `window` shows only the latest stretch); bar, stack, and pie show the values at the playhead; a histogram shows the values added so far. The fixed side column stays as it is.
- The series come from the state mirrors and `serve/series.py` (Python and TypeScript, with a parity fixture). Older traces replay as before.
- **Report** gains a **Charts** section: each chart of the model, over the whole run, per replication where that applies, and a **Data** table (each data element's numbers with a confidence interval over replications).
- The floor's existing Chart tool keeps working and may bind to the same sources.

## Design: editor

- Palette gains an **Analysis** section: Data (Data Set, Statistics, Histogram Data, Output) and Charts (the seven kinds).
- Data elements are small nodes on the owner's canvas, as params and vars are. Charts are resizable nodes on Main's canvas showing a preview from the last run when there is one, and a placeholder of the kind otherwise.
- Properties, in folding sections with the `name - Kind` header. A chart: General (name, title), Data (one block per series: source picked from a list of what the model has, title, color; add, remove, move up, move down, as AnyLogic lays it out), Scale (window, y range), Legend. A data element: its declared values.
- The Model tree lists data elements under their owner and charts under Main.
- Results tab: the Dashboard of the last run.

## Acceptance

1. **Exact**: Statistics against Python's `statistics` module on hand data (count, mean, min, max, std); the time weighted mean against a hand computed level history; Histogram Data bin counts against hand data with a fixed range and with a range from the data; an Output's value; a Data Set sampled every 1 over 10 gives 10 points at the right times.
2. **Kanjurmarg** gains what its AnyLogic model has: two Histogram Data elements fed by the minute tick with each bridge's utilization, a Time Plot of both utilizations, and a Histogram of both. Per replication each Histogram Data holds 59 values (minutes 1 to 59, as the Phase 7 spec's Built section explains); its mean equals the mean of the recorded `fob2_util` and `fob3_util` var values. Kanjurmarg's existing rows are unchanged apart from the added `custom` rows, and its reference comparison (15 of 15 at 99 percent) still holds.
3. **Bass** gains a Time Stack Chart of Potential and Adopter and an Output for the time half the population had adopted; the output over 30 replications has a confidence interval that contains the Bass closed form's half adoption time within the finite N gap stated in `docs/dogfood/bass.md` (state the expected number before the first run).
4. **Editor**: a browser test adds Kanjurmarg's data elements and both charts in the editor alone, saves, runs, and sees both charts drawn in the Dashboard with the same series as the shipped file.
5. **Experiment**: a recipe reads a `data` metric and gives the same number as the report's Data table.
6. Screenshots for Harshit: Kanjurmarg's Dashboard mid run, a chart's properties in the editor, the report's Charts section.

## Tests

Unit (each element, reset per replication, warmup, agent owned elements pooled), property (random models with data elements pass the invariants; same seed same rows), golden, model file (round trip; `problems()` never raises), mirror parity fixture, browser tests, and the existing suites.

## Stages (one pull request each, in order)

1. Engine, model file, stats, experiments, acceptance items 1, 2 (numbers), 3 (numbers), and 5.
2. Replay Dashboard and report.
3. Editor, and acceptance items 4 and 6.

## Calls (made by the orchestrator on 2026-12-19; Harshit may overturn any)

- Data elements record `custom` rows; no new trace kind.
- Charts are presentation over the trace and never run in the engine.
- Seven chart kinds and four data kinds; the two 2D kinds and Time Color Chart are left out.
- The replay gets a Dashboard view; the fixed side column stays.
- Charts live on Main only in this phase, not on an agent type's canvas.
- Three staged pull requests by one worker.

## Left open

- Histogram2D, Time Color Chart; charts on an agent type; chart data export.
- What the builder decides beyond this goes in a "Built" section per stage.
