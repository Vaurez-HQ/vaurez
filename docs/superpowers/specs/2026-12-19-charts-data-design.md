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

## Built: stage 1 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-charts-data-stage1.md`. Engine in `src/vz/core/data.py` (hooks in `agent.py` and `model.py`); stats in `stats.py` (`_data_rep`, `DATA_METRICS`); experiments in `experiments.py`; file in `modelfile.py`; acceptance in `tests/unit/test_data_elements.py`, `tests/modelfile/test_kanjurmarg_data.py`, `tests/modelfile/test_bass_data.py`, `tests/experiments/test_exp_data.py`, `docs/dogfood/kanjurmarg.md`, `docs/dogfood/bass.md`, and `bench/bass.py`. Of the 73 trace digests taken on `main` at `72b21aa` (every example and dogfood model in both forms, every validation case on seeds 11, 12, 13), 69 are byte-identical; Kanjurmarg's and Bass's four gain data rows and `graph.data`, and with those removed (seq renumbered) hash as on `main`. `vz validate` output is unchanged.

Calls beyond the spec, or where the build differs:

- **Rows.** A data row's entity column is null; an agent's element writes its owner's id in the data (`"owner"`), as the spec says. Data rows are left out of the generic `custom` metrics (`model v` and so on), which they would otherwise flood; a user's own `emit` rows stay in.
- **The header** `graph.data` lists Main's elements, then those of each agent type a population holds (each type once): `name`, `kind`, `agent` (agent types only), and the declared numbers: `continuous`; `bins`, `low`, `high`; for a sampling Data Set `every`, `first`, `keep`, and for one filled by hand `keep`; nothing for an Output.
- **One name, one owner.** Stats and metrics go by the element's name, so a data name is unique across the model (Main and every agent type a population holds): the engine refuses it when the run starts, and `problems()` reports it. Within an owner, data shares the owner's names as the spec says.
- **Statistics**: `std` is the sample standard deviation (`statistics.stdev`), NaN below 2 values. `continuous=True` weights the mean and std by time from the first add up to now; its `ci` is NaN (its values are not a sample). Kept with Welford's sums, so exact to the last few bits rather than to the bit.
- **Histogram Data**: a value outside a given range is counted and in the mean, but in no bin; the last bin holds its high end. With no range the bins span the values so far. ponytail: every value is kept in memory, which bins from the data need.
- **Data Set**: `value` and `every` go together (sampling) or neither (by hand). Sampling starts after its owner's events, at `first` after the owner starts, and stops when its agent is removed. `keep` limits only `points` in memory; `count`, `mean` (of y), and `last` cover every add, as the trace does.
- **Output**: worked out after the run reaches `until`, at that time: Main's first, then each population's agents in order of creation. On an agent type only agents there at the end have one. The value is a finite number or None (null in the row, missing in the stats); anything else is an error naming the owner and element.
- **Stats.** A continuous Statistics is weighted over [warmup, until], each owner from its first add (or the warmup) to the end or its removal; the pooled mean is the total area over the total time; `min` and `max` are of the levels held in that window; `count` is the adds after the warmup. An agent type's Output is the mean over its agents. A count is 0 and the rest missing when an element had no values.
- **Experiments.** The scope is checked against the element's kind (`stats.DATA_METRICS`); `choices` offers the elements of Main and of each agent type a population holds, and the editor's Metrics list gains the `data` scope (the one UI change in this stage).
- **Model file.** A data `value` is a number (a constant) or code of `self`. Data elements are not in `ELEMENTS`, so the editor's panels are unchanged until stage 3; `describe()` gains `data` and `charts`. Charts are checked, not built: `build` ignores them, and the Python API has no chart, since nothing draws them before stage 2, which also puts them in the header. `legend` is true or false; `window` belongs to the two time kinds; chart names are unique among charts and are not Main's names (charts are presentation). Sources by kind: the time kinds take a var, a population, a pool, a block, or a Data Set; `plot` takes Data Sets; `histogram` Histogram Data and Statistics; `bar`, `stack`, and `pie` any source. A population's state source names a leaf state (not a branch) of its agent type's chart.
- **Names in the code.** `vz` now exports `dataset`, `statistics`, `histogram_data`, and `output`, so a model file's code sees them and an entity or agent type may not take those names. No shipped model does.
- **Kanjurmarg** (item 2): `fob2_util_hist` and `fob3_util_hist`, 10 bins, range from the data, fed by `minute` after it sets the vars. The file has a Time Plot (`utilization`) of `fob2_util` and `fob3_util` and a Histogram (`utilization_histogram`) of the two. 59 values a replication, equal to the var values one for one; the reference table from `bench/kanjurmarg.py` (seed 1001) is identical to `kanjurmarg.md`'s, 15 of 15 at 99%.
- **Bass** (item 3): `count_adopter` notes the day the N/2th person adopted in an untraced Main var (no rows), which the Output `half_adoption` reads. The finite N gap of 2% of N in adopters is turned into days at the curve's slope there: 0.267 days (case A) and 0.190 (case B), stated in `bass.md` before the run. Both 99% intervals contain the closed form ln(2 + q/p) / (p + q) without the gap (5.497 against 5.493; 9.092 against 9.116). The file has a Time Stack Chart (`adoption`) of Potential and Adopter.
- **Item 5**: the report's Data table comes with stage 2, so the recipe (Kanjurmarg's Histogram Data mean, its interval, and its count) is checked against `summarize`, the estimate that table will print.
- **The editor's build-from-nothing tests** (Kanjurmarg and Bass) type the shipped file without its data parts (`ui/e2e/nodata.ts`) and compare rows with the data rows left out, seq renumbered, until stage 3 gives the editor data elements. **The state mirror fixtures** of Kanjurmarg and Bass are regenerated: data rows shift their row windows but change no mirrored state (only its clock).

## Built: stage 2 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-charts-data-stage2.md`. Engine: `model.chart` in `src/vz/core/model.py` and `vz.core.data.chart` and `source_problem`; replay: `serve/state.py`, `serve/series.py` (`data_points`, `chart_data`), `ui/src/replay.ts`, `ui/src/dashboard.ts`, `ui/src/Dashboard.tsx`, `ui/src/App.tsx`; report: `charts` and `data_table` in `report.py`. Tests: `tests/unit/test_chart_api.py`, `tests/serve/test_state_data.py`, `tests/serve/test_dashboard.py`, `tests/unit/test_report_charts.py`, `ui/src/dashboard.test.ts`, `ui/e2e/dashboard.spec.ts`. Of the 73 trace digests taken on `main` at `77c435b`, 69 are byte-identical; Kanjurmarg's and Bass's four differ only in the header, which gains `graph.charts`: with that key removed the header and every row hash as on `main`. `vz validate` output is unchanged.

Calls beyond the spec, or where the build differs:

- **Charts in the header and the Python API** (left by stage 1): `model.chart(name, kind, series, **options)` takes the file's chart keys and checks their form; each source is checked against the model when the run starts, by `vz.core.data.source_problem`, the one function `problems()` also uses, so the words are the same. The header holds each chart as given (`name`, `kind`, `series`, then the options present). Kanjurmarg's and Bass's Python twins declare their files' charts, so both twins give the same header.
- **The state mirrors** gain `data` only when the header lists data elements: per element, pooled over owners, the count of values so far, their sum, and the last x and v; an Output of null adds no value. A new fixture (every kind, on Main and on agents that come and go, Outputs included) pins Python and TypeScript.
- **What a chart draws** is one function, `chart_data` in Python and `chartData` in TypeScript, pinned by a fixture with every chart kind and every source kind at four times. Time kinds: a column per series on the sampled grid (400 points in the replay) up to the playhead; a `window` keeps the grid points within it of the playhead. A Data Set in a time chart is held on the grid by its x. `plot`: each Data Set's points so far. `histogram`: bins shared by the chart's series, their count the largest of its Histogram Data's (10 when it has only Statistics), their range the union of each series' declared range or its values so far; a value outside is in no bin. `bar`, `stack`, `pie`: one value per series: a var, population, pool, or block its level; a Data Set, an Output, or a continuous Statistics its last value; Statistics and Histogram Data their mean so far. Means add in order: CPython's `sum` of floats is compensated and JavaScript's is not, so `sum()` would differ in the last bits.
- **Live at the playhead**: the Dashboard draws from `chartData` at the playhead and takes the state mirror's values where the grid falls between points: a time chart reaches the playhead with the state's values (a Data Set keeps its grid value), and bar, stack, and pie show the state's values. `pool ... utilization` is busy over capacity, 0 while capacity is 0.
- **The Dashboard** is a third view in the replay's switch (Floor, Flow, Dashboard), listed only when the header has charts; a model opens on the view it opened on before. Each chart is a card at its `x`, `y`, `w`, `h` in pixels (defaults 480 by 260); a chart with no place goes below the placed ones, two to a row. uPlot draws the two time kinds (a stack as running sums filled to zero, as the side column's statechart chart is); `plot`, `bar`, `stack`, `pie`, and `histogram` are SVG, which needs no library. `title` (else the name) heads the card; a legend shows unless `legend` is false, with bar, stack, and pie values in it; `y_min` and `y_max` fix the y range. The side column stays as it is.
- **The report** draws each chart with Plotly from `chart_data` at the end of the run: the time kinds and `plot` for replication 0 (as its population and statechart charts are), a histogram of every replication's values, bar and stack one group per replication, pie the mean over replications of each value at the end. The Data table lists each data element (kind, owner, and its metrics' mean with a 95% interval). The report of Kanjurmarg's 30 replications takes about 30 s on a loaded machine; ponytail: each replication's series is rebuilt from the whole trace, a single pass would be faster.
- **The floor's Chart tool** is unchanged; binding it to the same sources (the spec's "may") is left for the editor stage.
- **Browser test**: Kanjurmarg is run on the screen, replayed, and its Dashboard shows the Time Plot and the Histogram where the file puts them, both gaining marks as it plays; mid run the Histogram holds exactly two values a minute so far. Bass's Time Stack Chart draws too.
- **After review** (PR #31): the Dashboard folds a series' least and greatest value (spreading 100k values into `Math.min` overflows the stack); `model.chart` checks option values with the model file's own helper (`option_problems`, `series_problems`). `/api/series` sends at most 2,000 points per data element and replication (`serve.series.CAP`; the report reads all): over that, a Histogram Data with a declared low and high is sent as cumulative bin counts, count, and sum at each grid point, exact at grid points and stepping between them (400 over the run); anything else keeps every k-th point, k = ceil((n - 1) / 1999), the last kept, each standing for k in a histogram, so a bin is off by under k per kept point, a plot shows 2,000 points, and a Data Set on a time chart holds between kept points. Bar, stack, and pie read the state mirror, so they stay exact. The SVG charts have y gridlines at round steps, and a histogram's x axis marks every bin edge when it has 12 bins or fewer.

## Built: stage 3 (2026-12-20)

Plan: `docs/superpowers/plans/2026-12-19-charts-data-stage3.md`. Editor in `ui/src/edit/analysis.ts` (every chart edit as a pure function, and the sources a kind can draw), `elements.ts` (data as an element list), `Panel.tsx` (`DataPanel`, `PlotPanel`), `Nodes.tsx` (`PlotNode`), `Canvas.tsx`, `Tree.tsx`, `Palette.tsx`, `Results.tsx`, `Editor.tsx`; the floor's Chart tool in `space.py`, `floor/Floor.tsx`, `ShapeFields.tsx`. Tests: `analysis.test.ts`, `elements.test.ts`, `tree.test.ts`, `tests/unit/test_floor_chart_of.py`, and the two build-from-nothing browser tests with `ui/e2e/analysis.ts`. No engine or file format change: all 73 trace digests are byte-identical to `main` at `a2b2b23`, and `vz validate` output is unchanged.

Calls beyond the spec, or where the build differs:

- **Data elements are an element list** (`data`) of Main and of each agent type, so they are nodes, tree rows, and panel entries as params and vars are, renamed, duplicated, deleted, and moved the same way. A new one is named by its kind (`dataset`, `statistics`, `histogram_data`, `output`) and starts with what its kind needs (Histogram Data 10 bins; an Output the value `0` as code). Its kind is fixed once made, as an AnyLogic element's is. The panel: General (name; continuous; an Output's value), Sampling (a Data Set's value, every, first, keep), Bins (bins, low, high).
- **On Main's canvas the charts keep their Dashboard arrangement below everything else**: a chart's `x`, `y`, `w`, `h` are its place and size on the Dashboard, so the canvas shows them from an origin under the lowest block, pool, or element, worked out on the screen only, as the floor's is when the space has none. Moving or resizing a chart on the canvas writes its Dashboard place. ponytail: the origin follows the lowest node, so moving that node moves the charts too. A chart clicked in from the palette takes the next free Dashboard spot (two to a row, 480 by 260, 20 apart, as the replay places one with no place); a drop keeps the drop's place.
- **A new chart** is named by its kind and starts with the first source the model has that its kind can draw (none if there is none yet; a problem then says it needs a series). The source list follows the model file's rules (`source_problem`): an agent type's data elements count only when a population holds the type. A source the model no longer has stays shown in its list, marked "not in the model", with its problem.
- **A chart's node** draws the last run's chart at its end (the Dashboard's own drawing, first replication) when its kind and series count still match the run's, and a placeholder of its kind otherwise.
- **The Results tab** opens on the Dashboard at the run's end when the run has charts (any replication), with the report one click away; a model with no charts opens on the report, as before.
- **The floor's Chart tool** may also show a population's size (`{"population": name}`) or a data element (`{"data": name}`, its values held over time, a Data Set by its x).
- **Acceptance 4**: the Kanjurmarg build-from-nothing test now adds both Histogram Data from the Analysis palette and both charts with their series in the panel; the built file's data and charts equal the shipped file's (but for `legend: true`, the default, which the editor leaves out), every trace row equals the shipped file's over 3 replications, data rows included, and after the run on the screen both charts are drawn on the Results Dashboard (the histogram holding 118 values, 59 minutes of each FOB) and on Main's canvas. Bass is built the same way with its untraced `half_at`, its Output, and its Time Stack Chart: 29,990 rows equal to the shipped file's. Nothing in the data elements or charts needs hand-edited JSON. What still does, as before this stage: Bass's population start values, typed as JSON in the population's start values box.
- **Round trip**: the browser tests that open every example and the five shipped recipes and save them still find each byte for byte as it was.
- **After review** (PR #32): a rename follows into every chart series' source and the floor's Chart shapes that name the renamed thing (`ui/src/edit/follow.ts`, called by the rename of a block or pool, of Main's var or population, of any data element, and of an agent type's statechart or state), as a block rename follows into connections; code is still not changed. A removal leaves the series, and its problem shows: the editor does not delete the user's chart.
