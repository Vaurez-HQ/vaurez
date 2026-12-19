# Charts and data elements, stage 2: replay Dashboard and report

Spec: `docs/superpowers/specs/2026-12-19-charts-data-design.md`. Stage 2 covers what stage 1 left (charts in the header and the Python API), the replay's Dashboard, and the report's Charts section and Data table. Test first, one commit per task.

Baseline, taken on `main` at `77c435b` before any change: 73 trace digests (as in stage 1), each also as a digest of the header without `graph.charts` and every row, and `vz validate` output. At the end every digest is identical but Kanjurmarg's and Bass's (both twins), whose header gains `graph.charts` and nothing else: their rows are byte-identical.

## Tasks

1. **Plan**: this file.
2. **Charts in the engine**: `model.chart(name, kind, series, **options)` (the file's keys), checked as `problems()` checks them; the header gains `graph.charts` only when the model has charts; the file's `build` passes them; Kanjurmarg's and Bass's Python twins declare the charts their files have, so both twins give the same header.
3. **State mirrors**: with `graph.data` in the header, the state gains `data`: per element its count, sum, and last value (x and y), pooled over owners, in `serve/state.py` and `ui/src/replay.ts`; the fixtures pin them to each other. Older traces replay to the same state.
4. **Series**: `serve/series.py` gains each data element's points (t, x, v); `chart_data(graph, sampled, at)` in Python and `ui/src/dashboard.ts` in TypeScript turns a chart's sources into what it draws at time `at`: time kinds a column per series on the grid up to `at` (a window keeps the latest stretch), `plot` the points, `histogram` shared bins of the values so far, `bar`, `stack`, `pie` one value per series. A new fixture (`dashboard.json`, every kind and every source kind) pins the two.
5. **Dashboard**: a third view beside Floor and Flow, shown when the header has charts, with each chart at its `x`, `y`, `w`, `h`, live at the playhead (the mirror gives the values at the playhead). uPlot draws the time kinds and `plot`; bar, stack, pie, and histogram are SVG.
6. **Report**: a Charts section (each chart drawn by Plotly from `chart_data` over the whole run) and a Data table (each data element's numbers, mean with a 95% interval over replications).
7. **Browser test and screenshots**: Kanjurmarg replays and its Dashboard draws both charts; screenshots of Kanjurmarg's and Bass's Dashboards mid run and the report, into the system temp directory.
8. **Close**: full suite, UI unit and browser tests, UI build, `vz validate`, digests; "Built: stage 2"; BUILD-LOG; one pull request, not merged.
