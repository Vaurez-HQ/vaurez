# Charts and data elements, stage 3: the editor, and acceptance items 4 and 6

Spec: `docs/superpowers/specs/2026-12-19-charts-data-design.md`. The last stage of Phase 10. Test first, one commit per task. No engine or file format change: every trace digest stays byte-identical to `main` at `a2b2b23`, and `vz validate` output with it.

## Tasks

1. **Plan**: this file.
2. **Data elements in the editor**: `data` joins the element lists of Main and of an agent type (`ui/src/edit/elements.ts`), so they are small nodes on their owner's canvas, rows in the Model tree under their owner, renamed, duplicated, deleted, and moved as other elements are; the palette gains an **Analysis** section with Data (Data Set, Statistics, Histogram Data, Output) and Charts (the seven kinds); the panel shows a data element's declared values by its kind, in folding sections with the `name - Kind` header; a problem's click selects it.
3. **Charts in the editor**: `ui/src/edit/charts.ts`, every edit a pure function (add, set, rename, remove, move, resize; a series added, removed, moved up or down, set); charts are resizable nodes on Main's canvas, drawing the last run's chart when there is one and a placeholder of the kind otherwise; the tree lists them under Main; the panel has General (name, title), Data (a block per series: source picked from a list of what the model has that the kind can draw, title, color; add, remove, move up, move down), Scale (window, y range), Legend.
4. **Results tab**: the Dashboard of the last run (at its end, any replication), with the report one click away.
5. **The floor's Chart tool**: it may also show a population's size or a Data Set.
6. **Browser tests**: the two build-from-nothing tests (Kanjurmarg, Bass) build the data elements and charts too and still give the shipped files' rows; acceptance item 4 (Kanjurmarg's data elements and both charts added in the editor alone, saved, run, both charts drawn in the Dashboard with the shipped file's series); every example and recipe opens and saves byte for byte.
7. **Screenshots** (acceptance 6), into the system temp directory: Kanjurmarg's Main canvas with its charts, a chart's properties with its series blocks, the Analysis palette section, the Results tab Dashboard, the report's Charts section.
8. **Close**: full suite, UI unit and browser tests, UI build, `vz validate`, digests; "Built: stage 3"; BUILD-LOG; one pull request, not merged.
