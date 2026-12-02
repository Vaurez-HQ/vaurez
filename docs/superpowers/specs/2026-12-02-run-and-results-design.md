# vz run from the screen: design spec (Phase 3c)

Date: 2026-12-02
Status: built 2026-12-02 on branch `canvas-run`. Harshit asked for 3c to be designed, built, and merged without a stop ("get all done up to 3c"), so every choice below is my call; correct any.
Builds on: `docs/superpowers/specs/2026-12-02-editor-design.md` (3b), `docs/canvas/phase3-map.md` (parts E, F, G), `docs/replay/design-pass.md`

## Intent

Close the loop on one screen: build a model, press Run, watch it, read the numbers, change it, run again. Before this, the editor saved a file and the terminal did the rest.

## Goals

- A Run button in the editor. It runs the document on the screen, saved or not.
- The run is its own process: the screen stays alive, shows progress, and can cancel.
- A failed run says why and points at the block.
- When the run ends, the replay opens on it. Edit, Replay, and Results are tabs of one app.
- Results shows what `vz report` writes: the summary numbers and the charts.
- The replay fixes from the design pass: faster speeds, "Run 1 of 2", a fetch size that follows the speed, bigger dots, a chart per block, failed units shown.

## Non-goals (later)

- Keeping more than the last run, comparing runs, experiments (map, unknown 9).
- Progress inside one replication (a share of sim time done).
- A project browser or several models (map, unknown 6). `vz edit FILE` is still how the app starts.
- A restyle. The look was approved as it is.

## Anti-goals

- A run that can freeze or kill the editor (a loop in the model's code, a crash).
- Code from a file running without the user having asked for it.
- A second summary beside `vz report`'s that could disagree with it.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Run inside the server process, in a thread | no process to manage; a loop in the model's code cannot be stopped, and a crash takes the editor with it |
| **B (picked)** | A child process per run, talking in JSON lines | cancel is a kill; the model's code never runs in the server; costs a process start (well under a second) |
| C | Shell out to `vz run --out` | no new code; no progress, and errors come back as terminal text |

For results: the existing HTML report in a frame, not new tables and charts in React. It is the same report `vz report` writes, so the numbers cannot differ, and it costs almost nothing. Cost: it does not look like the rest of the app, and it needs the `report` extra (plotly).

## Design

### The app

`vz edit FILE` now has three tabs in the top bar.

- **Edit:** the editor, as before, plus **Run**.
- **Replay:** the replay UI on the last run. Off until a run has finished.
- **Results:** the report for the last run, and a link to download its trace. Off until a run has finished.

A note shows on Replay and Results when the model has changed since that run.

### Run

- Run sends the document on the screen. Run length, warmup, and replications come from the model's run settings (the model panel), with the same defaults as `vz run`: 1000, 0, 1.
- Run is off while the check shows problems.
- **Trust.** The first Run of a model that holds Python asks once: running it runs that code on this computer. The answer is kept for the tab and the file.
- While running, the bar shows the replication it is on and the seconds so far, and a Cancel button.
- When it ends well, the Replay tab opens.
- When it fails, a bar says why. Problems found while building (a constructor's refusal) are listed as in the problems list. An error raised during the run names its block, and a button selects it.

### The run process

`python -m vz.serve.runner DOC OUT`: builds the document, runs it, writes the trace, and prints one JSON object per line: `{"rep", "reps"}` as each replication starts, then `{"done", "rows"}`, `{"problems"}`, or `{"error", "node"}`. What the model's own code prints goes to stderr, so it cannot break the lines.

`Model.run` gains an optional `on_rep` callback, called with the replication number as each one starts. It is the only engine touch; without it nothing changes.

### Server

- `POST /api/run` `{doc}`: starts a run; 409 if one is running.
- `GET /api/run`: `{state, id, elapsed, rep, reps, rows, problems, error, node}`; state is `idle`, `running`, `done`, `failed`, or `cancelled`. The page asks a few times a second while a run is on.
- `DELETE /api/run`: kills the run.
- `GET /api/run/report`: the HTML report of the last run, built once per run.
- `GET /api/run/trace`: the trace file.
- The replay routes (`/api/meta`, `/api/state`, `/api/series`, `/api/entity`, `/ws/rows`) answer for the last run, and 404 before there is one. They are the same code `vz serve` uses.
- Traces live in a temporary folder for the life of the server. Only the last is kept.

### Replay fixes

- Speeds up to 1024x, and "whole run in 60 s", which sets the speed from the run length.
- "Run 1 of 2" in place of "rep 0", with a tooltip: same model, different random draws.
- The fetch size follows the speed: rows per sim unit (measured from the last fetch) x speed x 5 seconds, between 2,000 and 100,000. The refill mark is a fifth of it. The server's cap per pull rises to 100,000.
- Dots are larger (radius 5, was 3).
- One small chart per pool (busy against capacity), per block that ever holds anything (contents), per exit (cumulative out), and per variable, in place of three shared charts.
- Failed units: a block shows "n failed" beside its busy count, and a pool's chart title shows them.

### Tests

- Python: the runner's four endings; `on_rep`; the run endpoints (a run to done, then replay, report, and trace; a build failure; a runtime error naming its block; cancel; a second run refused while one is on; replay 404 before a run); `vz serve` unchanged.
- TypeScript: the fetch size rule; the chart list built from a series; the speed that plays a run in 60 s.
- By hand, in a browser: build, run, watch, read results, change, run again; a failing run; a cancel.

## Left open

- The trust answer is per tab. A stricter rule (ask per change to the code) is possible.
- A run orphaned by a server crash keeps running until it ends.
