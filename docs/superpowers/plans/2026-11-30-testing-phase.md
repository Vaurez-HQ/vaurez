# vz Testing Phase Plan (A: dogfooding, B: performance, D: adversarial)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Work inline; no subagents, workers, or review fanouts. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Before any UI work, prove the Phase 1 core holds up for real modelers (A), at real scale (B), and under deliberate attack (D). The output is evidence plus ranked findings, not features.

**Order:** A, then a fix round for A's findings, then B, then D. A head-to-head with AnyLogic comes later and is out of scope.

## Context (read first; this plan must stand alone after a conversation compaction)

- Repo: `/Users/harshitsinghbhandari/Downloads/main-quests/vz`, private GitHub `harshitsinghbhandari/vaurez`. Phase 1 (Plans 1 to 4) is merged into `main`: 218 tests, `vz validate` gives 24 PASS, 2 NOISE, 0 FAIL, the Ciw oracle agrees, and hypothesis is clean.
- Read `README.md` and the spec `docs/superpowers/specs/2026-11-30-vz-core-design.md`, especially "Flow blocks and policies (Plan 3)", "Implementation decisions (Plan 3)", "Tools and verification (Plan 4)", and "Implementation decisions (Plan 4)".
- Existing examples: `examples/mm1.py`, `examples/clinic.py`, `examples/assembly.py`. CLI: `vz run | validate | trace | report`.
- Tooling: `uv run ...`, Python 3.12 pinned. Branch: `dogfood` (this plan's branch). Further branches per part: `fixes-a`, `perf`, `adversarial`.
- House rules:
  - No em or en dashes anywhere.
  - Commits: no `Co-Authored-By` or AI attribution.
  - Don't push, PR, or merge until Harshit approves.
  - Never tune a seed to pass.
  - `ponytail:` comments mark intentional shortcuts.
  - Notify Harshit via `osascript` on completion or a blocker.

---

## Part A: Dogfooding

**Question it answers:** can a modeler build realistic models with the public API, and do the results make sense?

### Rules
1. Write each model's **problem statement first**, in plain language with concrete numbers, before any code. Commit it at the top of the model file as the module docstring. The API is tested against the problem, never the other way round.
2. **Public API only:** `vz`, `vz.dist`, `vz.blocks`, `vz.resources`, the CLI. Reaching into `_private` names, `model._dispatch`, or block internals is itself a finding.
3. **Log, don't fix.** Every friction point goes into the ledger the moment it happens. Fix during A only if it blocks finishing a model, and log it as a finding marked `fixed-inline` with the commit.
4. **Sanity check every model** with a back-of-envelope expectation written before running: utilization ≈ offered load / capacity, throughput ≈ arrival rate minus losses, Little's law across the system. A mismatch is a finding (model bug or engine bug, investigate which).
5. **Run every model through every tool:**
   - `vz run --reps 10 --warmup ...`
   - `vz trace` (follow one entity end to end)
   - `vz report` (open it and judge it as a user would)
   Tool friction is a finding too.
6. Time-box: about half a day per model. If a model can't be expressed, stop, log the missing feature with the workaround you would need, and move on.

### Models (`examples/dogfood/`)

| # | File | Domain | Must exercise | Expected friction to watch for |
|---|---|---|---|---|
| 1 | `factory_line.py` | Manufacturing | 5 stations in series with finite buffers (blocking), per-machine breakdowns (pool failures), 2-shift schedule, rework loop (SelectOutput back upstream), Batch onto pallets of 12 with timeout | Machine as pool vs Delay; blocking after breakdown; OEE-style metrics not available |
| 2 | `hospital_ed.py` | Healthcare | Triage acuity 1 to 5 (priority), resuscitation preempts (Service preemption), doctor and nurse shifts, lab tests via Split/Combine running in parallel with waiting, left-without-being-seen via Queue timeout | Two resource types per step; per-class stats (only per block today) |
| 3 | `call_center.py` | Services | Time-varying arrival rate over a 24h day (piecewise), skill-based routing via unit attributes, abandonment, callback queue (Wait freed by signal), agent breaks via schedule | No built-in nonhomogeneous arrivals; choosing a unit by attribute (Plan 2 picks lowest index) |
| 4 | `warehouse.py` | Logistics | Orders split into 1 to 8 lines (Split with variable copies?), picker pool, consolidation (Combine), pack in batches, trucks leave on a schedule (Hold opened by a `start` process) | Variable clone count per entity; time-of-day gating |
| 5 | `inventory_sS.py` | Supply chain | (s, S) policy: demand arrivals, on-hand stock as model state, reorder via Custom block with lead time, backorders or lost sales, cost metrics via `model.emit` | Non-entity state (stock level) in the trace; custom KPIs in `vz run` and `vz report` |

Each model file ends with a module-level `model` so `vz run` works, and a short `EXPECTED` comment block with the back-of-envelope numbers.

### Findings ledger: `docs/dogfood/findings.md`

One row per finding, appended as you go:

| id | model | severity | area | what happened | snippet or command | suggested fix | status |
|---|---|---|---|---|---|---|---|

- **Severity:** `bug` (wrong result or crash), `missing` (can't express it), `friction` (possible but painful or surprising), `tooling` (CLI, report, trace), `docs`.
- **Area:** blocks, resources, dist, stats, trace, cli, report, errors, api.
- **Status:** `open` | `fixed-inline <sha>` | `wontfix <reason>`.

### Steps
- [ ] A0: Create `examples/dogfood/` and `docs/dogfood/findings.md` with the header. Commit `docs: dogfood ledger`.
- [ ] A1 to A5: per model, write the problem statement and EXPECTED, then the model, then run all tools and log findings. Commit per model: `dogfood: <model> model and findings`.
- [ ] A6: Write a synthesis at the top of the ledger: the top 10 findings ranked by (how many models hit it) x (severity). Group them into themes, such as "per-class stats" and "time-varying inputs". Commit `docs: dogfood synthesis`.
- [ ] A7: Stop. Report the synthesis to Harshit, notify, and wait. The fix plan (`fixes-a`) is written from the ranked list after approval.

### Exit criteria
- Five models run with `vz run`, `vz trace`, and `vz report` (or are logged as blocked with a reason).
- Every sanity expectation is met or explained.
- A ledger plus a ranked synthesis exists.

---

## Fix round for A (planned after A7)

A separate plan, written from the synthesis. Expected shape: one task per theme, test-first, with each dogfood model updated to use the fix (the models become regression examples). Not written now, on purpose: the findings decide it.

---

## Part B: Performance and scale

**Question it answers:** how fast is the engine, how big do traces get, and where does it break, before a replay UI loads them.

### Benchmarks (`bench/`, plain scripts, not pytest)
- `bench/throughput.py`: events per second for M/M/1, M/M/c with Service, and the dogfood factory line, over horizons 1e3 to 1e6 time units. Report events/s, wall time, peak RSS (`resource.getrusage`), trace rows, and Parquet size.
- `bench/scaling.py`: model size sweep: N parallel stations (10 to 1000), N pools, dispatcher pending queue size (many waiting requests: tests the ponytail full scan in `Dispatcher.run`).
- `bench/stats_cost.py`: `summarize`, `vz report`, and `vz trace` time on 1M and 10M row traces.
- Output: `docs/perf/baseline.md` with machine info, a table per benchmark, and the commit sha.

### Known suspects to measure, not fix blindly
- `Recorder.rows` as a Python list of tuples (memory per event).
- `Dispatcher.run` full sort and scan on every change (`ponytail` comment in `resources/dispatch.py`).
- `stats.levels` and `rows()` converting whole columns with `to_pylist`.
- `invariants.check` cost (test-only, but property tests depend on it).

### Steps
- [ ] B1: Benchmarks plus the baseline doc. Commit.
- [ ] B2: Profile the top two hot spots (`cProfile` plus `pstats`, saved under `docs/perf/`) and write the findings.
- [ ] B3: Stop and report: the numbers, the hot spots, and a recommendation (for example streaming trace writes in chunks, indexed dispatcher, vectorized stats). Optimization is its own plan after approval, with `bench/` as the before and after.

### Exit criteria
A reproducible baseline, a known breaking point (the largest model and horizon that fits in 8 GB in a reasonable time), and ranked hot spots.

---

## Part D: Adversarial

**Question it answers:** what breaks when someone tries to break it.

### Attack list (each becomes a test in `tests/adversarial/`; a crash or wrong result is a finding)
- **Pathological policies:**
  - a callable that raises
  - a callable that returns the wrong type
  - a callable that mutates the queue it is choosing from
  - `on_full` rerouting into a cycle of length 3
  - `accept` that flips per call
- **Zero and extreme values:**
  - zero delays everywhere (zero-time cycles: infinite loop at one t?)
  - capacity 1 everywhere
  - an interarrival of 0
  - huge batch sizes
  - `limit=0`
  - `until` tiny or huge
  - a warmup just below `until`
- **Reentrancy:**
  - hooks (`on_enter`, `on_exit`, `on_at_head`, `on_blocked`) that call `remove()`, `model.signal()`, `hold.open()`, or `send` from inside movement
  - a Custom process that removes entities in other blocks mid-transfer
- **Resources:**
  - preemption chains (A preempts B, which was preempting C)
  - a schedule to 0 while every unit is busy and requests are pending
  - a failure exactly at release time
  - alternatives where every option shares a pool
  - deadlock by hold-and-wait across two pools (should it be detected? decide and log)
- **Trace and tools:**
  - a corrupted or truncated Parquet file and a JSONL file with a bad meta line, for `vz trace` and `vz report`
  - a trace from an older version (version field)
  - unicode and odd block ids
- **Determinism attacks:**
  - set iteration in user callbacks
  - `hash` randomization (`PYTHONHASHSEED`) across two processes, which must give byte-identical traces
- **Hypothesis at scale:** rerun the property tests at 5000 examples with larger recipes overnight (`--hypothesis-seed` recorded).

### Steps
- [ ] D1: Write the attack tests and log the findings in `docs/adversarial/findings.md` (same ledger format as A).
- [ ] D2: The overnight hypothesis run; record the seed and the result.
- [ ] D3: Stop and report the ranked findings. Fixes are their own plan after approval.

### Exit criteria
Every attack has a test that documents the behavior: an error with a clear message, defined behavior, or a logged bug.

---

## Reporting at each stop (A7, B3, D3)

Keep it short and lead with the outcome:
- what was done
- the top findings
- the decisions needed from Harshit
- the next step

Send an `osascript` notification titled `Claude (vz)`.
