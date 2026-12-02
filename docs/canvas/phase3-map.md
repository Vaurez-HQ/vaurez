# Phase 3 (visual canvas): map of the work

Status: all three parts built and merged on 2026-12-02 (3a model file, 3b editor, 3c run and results). The unknowns below that were settled: 1 (Python text in fields), 2 (Custom blocks in the code block), 4 (ask before the first Run), 6 (`vz edit FILE`, with Edit, Replay, and Results tabs), 7 (a child process, progress per replication, Cancel). Still open: 3, 5, 8 to 12.

Decided: a canvas model lives in its own JSON file (Harshit, 2026-12-02).

## What the engine has today (what the editor must cover)

**15 blocks.** Every block shares `capacity`, `on_full`, `accept`.

| Block | Its own settings |
|---|---|
| Source | interarrival, entity (factory), limit |
| Sink | lost |
| Delay | delay |
| Queue | discipline (fifo, lifo, priority, random, or code), priority, timeout, on_at_head |
| SelectOutput | one of: probs, choose (code), policy (round_robin, shortest_queue, first_free); n outputs |
| Seize | resources or alternatives (pool and quantity lists), priority, preempt, timeout, where (code) |
| Release | resources (all or some pools) |
| Service | all of Seize, plus delay, on_preempted (resume, restart, drop), release |
| Batch | size, close (code), timeout, permanent, entity, on_batch (code) |
| Unbatch | none |
| Split | copies (number or code), clone (code) |
| Combine | need (code) |
| Hold | open, condition (code) |
| Wait | condition (code), timeout, signal_on (pools), on_free (code) |
| Custom | process (a whole Python generator), inputs, outputs, start |

**Resource pools:** capacity, or a schedule (steps repeating every period), failures (time to failure, time to repair), clock (calendar or busy), unit_attrs (code).

**Model level:** seed, vars (name, initial value), entity types and their attributes.

**Distributions (10):** const, expo, uniform, tri, normal, lognormal, erlang, gamma, weibull, empirical. Plus rate_schedule for arrivals that change over the day.

**Run:** until, warmup, replications, seed.

**Field kinds the panels need:** number, distribution, choice from a list, on or off, pool picker with quantities, list of probabilities, schedule table, and code.

## The parts

### A. The model file and its loader (no UI)
- The JSON schema: blocks, links, pools, vars, parameters, positions, run settings, a format version.
- `Model` loads it; `vz run model.vz.json` works; saving writes it back.
- How code fields are stored and evaluated.
- Errors name the block and the field.
- Proof: the five dogfood models rewritten as JSON give byte-identical traces to their `.py` versions.

### B. The editor
- Palette of blocks, drag onto the canvas, connect ports, move, delete, rename.
- Ports that depend on settings (SelectOutput's n outputs, a timeout output that appears when a timeout is set, Split's clones output).
- Undo and redo, copy and paste, multi-select.
- Open, save, save as, new. Files go through the backend.
- Problems shown on the canvas before a run (an unconnected port, a missing pool).

### C. Block settings panels
- One panel per block type, built from the field kinds above.
- A distribution picker (type, parameters, a small preview of its shape).
- Pool and quantity editor, with alternatives.
- Code fields with errors shown in place.

### D. Model settings
- Resource pools: a list beside the canvas, each with its panel (capacity, schedule table, failures).
- Vars.
- Entity types and attributes.

### E. Run from the UI
- Run settings (length, warmup, runs, seed) and a Run button.
- The backend runs the model in its own process: progress, cancel, and errors that point at the block.
- When it finishes, the replay opens on the new trace. One switch between Edit and Replay.
- Where run results are kept and how many.

### F. Results
- The summary numbers and charts after a run (what `vz run` and `vz report` print today), inside the app.

### G. Replay fixes carried over
- `docs/replay/design-pass.md`: faster speeds, "Run 1 of 2", fetch size that follows the speed.
- Bigger dots, one chart per block, failed units shown.

## Things we do not know yet

1. **Code fields.** Real models need logic (the hospital ED routes with a lambda). Who writes it and how: a Python expression in the field, a no-code rule builder, or both. This is the biggest one.
2. **Custom blocks.** A whole Python generator. In the file as text, in a side `.py` file, or not in the canvas at first.
3. **Entity attributes.** How a user says "patients have a severity from 1 to 5" without writing a factory function.
4. **Trust.** A model file with code in it runs code when opened and run. A file from someone else needs a warning.
5. **Existing `.py` models.** View-only, or an importer. Code inside them cannot be converted safely.
6. **The app's shape.** `vz serve` takes a trace today. The editor needs an app that owns a model, its runs, and its files. Command name, project folder, recent files.
7. **Long runs.** Progress, cancel, and what the UI shows meanwhile.
8. **Time units.** The engine has no units. AnyLogic has a model time unit (minutes, hours). Whether the file carries one for labels.
9. **Experiments.** Parameter sweeps and comparing scenarios. AnyLogic has them. Likely a later phase.
10. **Grouping.** Sub-flows or collapsible groups for big models. Likely later.
11. **Custom dashboards.** Letting the user pick which charts show. Likely later.
12. **Python export.** Writing a `.py` from the canvas model, for people who outgrow the canvas.

## Proposed split (each gets its own spec, plan, and PR)

1. **3a: model file.** Part A. Forces every code-field decision before any UI exists, and the byte-identical proof keeps the engine honest.
2. **3b: editor.** Parts B, C, D.
3. **3c: run and results.** Parts E, F, G.
