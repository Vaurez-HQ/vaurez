# Charts and data elements, stage 1: engine, model file, stats, experiments

Spec: `docs/superpowers/specs/2026-12-19-charts-data-design.md`. Stage 1 covers the engine, the model file, the stats, the experiments, and acceptance items 1, 2 (numbers), 3 (numbers), and 5. Test first, one commit per task.

Baseline, taken on `72b21aa` before any change: 73 trace digests (every example and dogfood model in both forms, 2 replications; every validation case on seeds 11, 12, 13, 2 replications), each also as a "stripped" digest (header without `graph.data`, rows without data element `custom` rows, seq renumbered), which on `main` equals the plain one; `vz validate` output; the five shipped recipes' result files. Script: `/tmp/vz16/digest.py` (kept out of the repo, as before).

## Tasks

1. **Spec**: the orchestrator's spec copied unchanged. Done in the first commit.
2. **Plan and Bass EXPECTED**: this file; the half adoption time's expected numbers in `docs/dogfood/bass.md` before any run of it.
3. **Engine** (`src/vz/core/data.py`, hooks in `agent.py` and `model.py`, exports in `vz`): `dataset`, `statistics`, `histogram_data`, `output` as class attributes of an agent type and as `model.dataset(name, ...)` and so on for Main. Rows: `custom`, block null, `{"data", "v"}` (`"x"` for a Data Set, `"owner"` on an agent). Header `graph.data` only when the model has data elements. Data Set sampling: one timeout with a callback, stopped on removal. Output at the run's end. Tests: acceptance item 1 exactly (hand data against `statistics`, a hand level history, bins with a fixed range and from the data, an Output, a Data Set every 1 over 10), reset per replication, agent owned elements, name clashes, bad values.
4. **Stats**: `per_rep` gains `("data", name, m)` by kind; warmup rows left out; an agent type's element pooled; data rows left out of the generic `custom` metrics.
5. **Experiments**: metric scope `data`, checked against the element's kind; `choices` offers them; the editor's Metrics list gains the scope.
6. **Model file**: `data` on the top level and on an agent type; `charts` on the top level; `problems()` (unknown source, a source the kind cannot draw, no series, a name clash; never raises); `build`; `describe()`. Round trip and the Python twin give the same rows.
7. **Property and golden**: random models with data elements pass the invariants and give the same rows on the same seed; a golden trace of each element.
8. **Kanjurmarg** (acceptance 2, numbers): two Histogram Data fed by the minute tick, a Time Plot and a Histogram in the file. 59 values each per replication, mean equal to the recorded var values' mean; other rows unchanged (stripped digest); 15 of 15 at 99%. The editor's browser test that builds Kanjurmarg from nothing leaves out the data parts (the editor gains them in stage 3) and compares with the shipped rows without the data rows.
9. **Bass** (acceptance 3, numbers): an Output `half_adoption` (the time the N/2th person adopted, from an untraced var set in `count_adopter`) and a Time Stack Chart in the file. Run after EXPECTED is committed. Other rows unchanged; `bench/bass.py` tables identical to `bass.md`.
10. **Acceptance 5**: a recipe reading a `data` metric gives the number `summarize` gives (the report's Data table comes in stage 2 and prints that estimate).
11. **Close**: full suite, UI unit and browser tests, UI build, `vz validate` and digests against the baseline, recipes against the baseline; "Built: stage 1" in the spec; two BUILD-LOG entries; one pull request, not merged.
