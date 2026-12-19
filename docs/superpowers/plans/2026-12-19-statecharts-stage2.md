# Statecharts stage 2: replay and report

Spec: `docs/superpowers/specs/2026-12-19-statecharts-design.md` ("Design: replay", and the report under "Stats, report, experiments"). Base: `main` at `98fa68a` (stage 1 merged). One worker, inline, test first, one commit per task.

Baseline: the stage 1 digest set (every example and dogfood model in both forms, every validation case on seeds 11, 12, 13) plus Bass, taken on `98fa68a`, and the `vz validate` output. Compared again at the end.

## Tasks

1. **Plan and log.** This plan; the two Phase 7 build log stamps corrected (PR #22 merged 15:16, stage 2 built 15:30); the stage 1 merge logged.
2. **Fills in the header.** `state(..., fill=)` and `final(..., fill=)`; the file passes a state's `fill`. The header gains `graph.statechart_fills` (per agent type: its first chart with a fill, and each leaf's fill, a leaf without one taking its nearest ancestor's) only when some state has a fill. Rows do not change; only a model with fills (Bass's file) gains the header key.
3. **State mirrors.** `serve/state.py` and `ui/src/replay.ts` gain `charts` (per population and chart, the count in each leaf state) and `chart_of` (per agent, its leaf per chart), only when the header lists statecharts, so older traces replay as before. A new fixture pins Python and TypeScript to each other.
4. **Series and the stacked chart.** `/api/series` gains `states` (per population and chart, each leaf's count over time); the side column draws one stacked chart per population and chart, live from the mirror, in the states' fills where they have them.
5. **The drawer.** `/api/entity`'s agent gains `charts` (each chart's state at creation and every change); the drawer shows each chart's state at the playhead and its changes up to it, and keeps chart keys out of the values table.
6. **Figures.** On the floor, a figure takes its fill from its state's fill when its type has one (a look by type keeps its shape and takes the fill); the legend lists the states' fills. The canvas reports the count of figures per fill, for the browser test.
7. **Report.** The Populations section gains, per population and chart, a stacked chart of the counts by state in replication 0.
8. **Browser test and screenshots.** A copy of Bass on a floor (agents on a grid, the shipped file unchanged) replays: figures change fill as people adopt, the stacked chart shows, an agent's drawer shows its states. Two screenshots to the temp directory.
9. **Close.** Digests, full suite, `vz validate`, UI unit and browser tests, UI build; "Built: stage 2" in the spec; build log; one pull request, not merged.
