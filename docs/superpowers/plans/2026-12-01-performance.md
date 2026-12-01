# vz Performance Plan (stages 0 to 6: dispatcher, recording, parallel, stats, kernel, native)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Work inline; no subagents, workers, or review fanouts. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Make vz fast in stages, each one shipped, measured against `bench/`, and stopped for approval. The end state is a compiled kernel that produces the same trace as the Python one, row for row.

**Evidence:** `docs/perf/deep-dive.md` (commit e9466e9). Section numbers below ("DD 3.2") refer to it.

## Decisions (made by Harshit on 2026-12-01)

1. **Staged, compiled kernel last.** One plan, a stop gate after every stage.
2. **Bit-exact always.** A given seed gives the same trace rows forever, in every stage and on every engine. The compiled kernel reproduces Python's rng and vz's event order exactly.
3. **Storage only, same rows.** The logical trace rows do not change. How they are held in memory and on disk may change. Row compaction (one move row, no Queue head block rows) is deferred until the replay UI's needs are known.
4. **SimPy goes.** vz owns its kernel. Custom blocks stay generators and import from vz.

## What bit-exact costs (read this before stage 5)

The contract is the order in which callbacks run. Today that order is SimPy's: a heap keyed by (time, priority, event id), with the id given at scheduling time. Some of those events are SimPy artifacts (a process start event, a `succeed(True)` event for a transfer that already happened). Their position in the order still decides ties at equal time, so no kernel may drop or move them unless it can show the order of everything else is unchanged.

Consequences:
- The Python kernel rewrite (stage 5) is an order-compatible lean clone, not a free redesign. Expect about 1.4x, not the 5x to 10x of DD section 9.
- The native kernel (stage 6) carries the same event bookkeeping. A general engine with exact Mersenne Twister, exact event order, and 10 trace columns lands near 20 to 40 ns per row, not the 4 to 7 ns of the hand-written M/M/1 in C.

## The honest ladder (M/M/1, 10 replications, wall time of the experiment)

| after stage | ns per row (one core) | parallel | vs today |
|---|---|---|---|
| today | 2,200 | 1x | 1x |
| 2 recording | about 1,750 | 1x | 1.25x |
| 3 parallel | about 1,750 | about 5x | about 6x |
| 5 own kernel | about 1,300 | about 5x | about 8.5x |
| 6 native, target | 40 | about 5x | about 275x |
| 6 native, stretch | 20 | about 5x | about 550x |

**1000x on the common case needs one more factor of 2 to 4.** The candidates are row compaction (deferred by decision 3, worth 1.5x to 2x), more cores, or a no-trace statistics mode. This plan does not promise 1000x; it gets to 275x to 550x and names what closes the gap. The pathological models (DD 1.3) do get 100x to 1000x from stage 1 alone.

Parallel is 5x, not 8x: the M3 has 4 performance and 4 efficiency cores.

## Context (read first; this plan must stand alone)

- Repo: `/Users/harshitsinghbhandari/Downloads/main-quests/vz`, branch `perf`. All work stays on `perf`.
- Read first: `docs/perf/deep-dive.md`, then the spec section "Performance architecture" in `docs/superpowers/specs/2026-11-30-vz-core-design.md`.
- Code map (3,768 lines in `src/vz`):
  - `resources/dispatch.py` (183 lines): `Dispatcher.run`, `_find`, `_preempt`, `release`.
  - `resources/pool.py`: `Unit.available`, shifts, failures.
  - `core/trace.py`: `Recorder`, `dumps`, `SCHEMA`, `rows`.
  - `core/model.py`: `Model.run`, `Model.record`.
  - `core/ports.py`: `offer`, `transfer`, `drain`.
  - `stats.py` (531 lines), `report.py` (301 lines).
  - SimPy surface used by vz: `Environment`, `timeout`, `event`, `succeed`, `triggered`, `process`, `interrupt(cause)`, `Interrupt`, `active_process`, `is_alive`, `ev | ev`, `run(until=)`.
- Benches: `bench/throughput.py`, `scaling.py`, `stats_cost.py`, `micro.py`, `profile_models.py`, `layers.py`, `profile_tools.py`, `bench/floor/`.

### House rules
- No em or en dashes.
- No AI attribution in commits.
- Don't push, PR, or merge until Harshit approves.
- Never tune a seed.
- Use `ponytail:` comments for shortcuts, naming the ceiling and the upgrade path.
- Notify via `osascript` titled `Claude (vz perf)` at each stop.

### Rules for every task
- **Identity first.** After every task, `uv run pytest tests/identity` must pass. A task that changes a trace row is wrong, whatever it gains.
- **Full suite green** (`uv run pytest`) and `vz validate` unchanged (24 PASS, 2 NOISE, 0 FAIL) before each commit.
- **Measure, same session.** Timing noise is 15% to 20% between sessions (DD header). Run the before and the after back to back and report ratios.
- **A task that does not pay is reverted.** Each task names its expected gain. If the measured gain is under half of it, revert the task and say so in the gate report.
- One commit per task.

### Gate report (end of every stage)
Write `docs/perf/stage<N>.md`: the before and after table from the benches the stage names, what was reverted, and any behavior change. Notify, then stop and wait.

---

## Stage 0: the safety net

Nothing gets faster here. This stage makes every later stage checkable.

- [ ] **0.1 Identity corpus.** `tests/identity/corpus.py` returns named `(model factory, until, replications)` cases:
  - `examples/mm1.py`, `clinic.py`, `assembly.py`, and the 5 models in `examples/dogfood/`.
  - The bench models: mm1, mmc_service, factory, stations 10, pools 10, backlog 200.
  - Every case in `vz.validation.cases`, at a short horizon.
  - The 5 golden models and the determinism model.
  - 200 random models from `tests/property/recipes.py`, drawn with `derandomize=True` and no database, so the set is fixed while `uv.lock` pins hypothesis.
  - Keep the whole corpus under 60 s.
- [ ] **0.2 Row hash.** `tests/identity/hashing.py`: sha256 over `repr` of each row tuple from `vz.core.trace.rows`, in order, plus the meta JSON without `version`. It hashes logical rows, so storage changes (stage 2) do not move it.
- [ ] **0.3 Baseline.** `tests/identity/baseline.json` maps case name to `{rows, sha}`, generated at commit e9466e9 by `uv run python tests/identity/make_baseline.py`. `tests/identity/test_identity.py` recomputes and compares. The baseline file is never regenerated after this task; a hypothesis upgrade that changes the random set needs Harshit's approval.
- [ ] **0.4 Fix three lines in the deep dive.**
  - DD 2.5: 280 ms over 90,372 calls is 3.1 microseconds per create row, not 5.5. Check `profile_mm1.txt` for which number is own time and which is cumulative, and state both.
  - DD 4.2: the gap between 210 and 160 B/row is not the small-int cache. Check whether the `t` float and the `entity` int are shared across rows (`id()` of consecutive rows' fields) and write what is found.
  - DD 9: parallel replications give about 5x on this machine, and the arithmetic section becomes the ladder above.
- [ ] **0.5 Stop.** Report the corpus size and run time.

---

## Stage 1: the dispatcher (DD section 3)

**Target:** backlog 30,000 from 283 s to under 1 s. Stations 1000 finishes in under 60 s. mmc_service gains 15% to 25%. No trace row moves.

**Benches:** `bench/scaling.py` (all three sweeps), `bench/throughput.py` (mmc_service, factory).

### Design

Today `run()` sorts every pending request and tests each one, on every change anywhere. The fast version tests only requests that could have become satisfiable, and it is exact because it skips only tests that are pure and known to fail.

- **Fast requests:** no `where`, `preempt=False`. Testing one has no side effect, and its answer depends only on how many units are available in its pools.
- **Slow requests:** any `where`, or `preempt=True`. A `where` may draw from the rng or read state the dispatcher cannot see, and `_preempt` evicts. These are tested on every pass, in order, exactly as today. Their call counts and call order do not change.
- **Groups:** fast requests with the same key `(priority, tuple(tuple(opt.items()) for opt in options))` sit in one FIFO deque. If a group's head cannot be satisfied, nothing behind it can (same need, same pools, later seq). If it can, the head wins over the rest of its group. So only heads are tested.
- **Hot groups:** after `run()` returns, no pending request is satisfiable. A fast head can become satisfiable only if one of its pools gained an available unit, or it is new. `pool -> groups` is an index; every gain marks that pool's groups hot, and a new request marks its own group hot.
- **One pass:** candidates are the heads of hot groups plus all slow requests, sorted by `(-priority, seq)`. Test in order; grant the first that succeeds; start a new pass. A pass that grants nothing clears the hot set and ends the loop (unless `_dirty`). This is today's loop with the known-false tests removed.
- **Counters:** each pool keeps `_idle`, the count of units with `available` true, updated wherever `holder`, `on_shift`, or `failed` change: `_grant`, `release`, `_set_capacity`, `_fail`, the repair in `_breakdowns`, and `_setup`. A fast test is `any(all(pool._idle >= q for pool, q in opt.items()) for opt in options)`. The units themselves are picked by today's scan, only on a grant.
- **Cancel:** `cancel(entity)` marks the entity's requests cancelled; cancelled heads are popped when met. `pending` becomes a property that returns the live requests in arrival order (`tests/unit/test_remove.py` reads it).

### Tasks

- [ ] **1.1 Oracle.** Copy today's `Dispatcher` to `tests/oracle/legacy_dispatch.py`, unchanged. Add `tests/oracle/test_dispatch_equivalence.py`: a hypothesis test that builds resource-heavy random models (several pools, alternatives, quantities above 1, priorities, preemption, `where` with and without rng, shifts, failures, patience, `remove`), runs each with both dispatchers, and asserts equal traces. It passes trivially now. Extend `recipes.py` only if it lacks one of those features.
- [ ] **1.2 Pool counters.** Add `_idle` and keep it current at the six sites. In the equivalence test, assert `pool._idle == sum(u.available for u in pool.units)` after every `run()`. Expected gain: none yet.
- [ ] **1.3 Groups and hot set.** Implement the design. Slow requests keep today's code path (`_find`, `_preempt`) untouched. Expected: backlog and stations targets met.
- [ ] **1.4 `pending.remove` and `cancel`.** Remove the O(P) list operations as designed. Expected: backlog no longer quadratic in any term; confirm with backlog at 10,000 and 100,000 (time ratio near 10).
- [ ] **1.5 Mutation check.** Rerun mutmut on `resources/dispatch.py` (`docs/testing/mutation.md` has the command). The kill rate must not drop; add tests for survivors in the new code.
- [ ] **1.6 `Block.contents` (DD 2.5, last paragraph).** `_remove` is `list.remove`, O(contents). Measure a Queue holding 50,000 entities. If it is quadratic in practice, switch `contents` to an insertion-ordered dict keyed by entity (`dict.fromkeys` order, O(1) delete) behind the same iteration order, and check every `contents[0]`, `contents[-1]`, and index use. If the measurement shows no problem at 50,000, skip and note it.
- [ ] **1.7 Gate.** Rerun `bench/scaling.py` including stations 1000 and backlog 100,000. Write `docs/perf/stage1.md`. Stop.

---

## Stage 2: recording and memory (DD sections 2.4 and 4)

**Target:** M/M/1 from about 2,200 to about 1,750 ns per row. Peak memory from 378 to under 90 B/row, and under 45 with dictionary columns. No trace row moves.

**Benches:** `bench/throughput.py`, `bench/micro.py`, the memory breakdown script behind `docs/perf/memory_breakdown.txt`.

- [ ] **2.1 Cache traced field names.** `Entity.traced_values` walks the MRO on every call (1,488 ns). Cache the sorted names per class in a module dict keyed by `type(self)`. `# ponytail: a traced field added to a class after its first entity is missed; clear the cache in __set_name__ if that ever matters`. Actually do clear it in `traced.__set_name__`; it is one line. Expected: under 250 ns per call.
- [ ] **2.2 One encoder.** `json.dumps(sort_keys=True, default=...)` builds a `JSONEncoder` per call. Build one at import and use its `encode`. Output is byte-identical by construction; the identity test confirms. Expected: `dumps` from 1,050 to about 700 ns.
- [ ] **2.3 Pre-encoded constants.** Add `trace.Raw(str)`: a string that `Recorder.add` stores as is. Use it for payloads that never change: `{"to": id}` per InPort (block and unblock rows), `{"lost": true}`, `{"reason": "timeout"}`, `{"reason": "removed"}`, and the create payload of a class with no traced fields (`{"attrs": {}, "type": name}`, cached per class). Build each with `dumps` once, so the bytes match. Expected: JSON share of M/M/1 from 12% to under 3%.
- [ ] **2.4 Chunked recorder.** Keep the row tuple append (it is the cheapest per-row operation Python has, 86 ns). Every 65,536 rows, turn the chunk into an Arrow `RecordBatch` and clear the list. `table()` becomes `pa.Table.from_batches`. Check `kind in KINDS` once per chunk on the set of kinds, not per row. `Model.record` appends straight to the recorder's list (one call per row instead of two); `Recorder.add` stays for the tests that call it. Expected: peak from 378 to about 80 B/row; 5% to 8% less time.
  - `# ponytail: chunks live in memory; stream them to a ParquetWriter when a run must exceed RAM`.
- [ ] **2.5 Dictionary columns.** `kind`, `block`, `port`, and `resource` become `dictionary(int32, string)` in `SCHEMA`, in memory and in Parquet. Call `unify_dictionaries()` on the final table. Readers must accept both old string files and new ones: check `rows`, `filter_trace` in `cli.py` (`pc.equal` and `pc.is_in` against a dictionary column), `helpers.events`, `stats`, `report`, `invariants`, and the jsonl path. If a `pyarrow.compute` call does not take dictionary input, cast that one column at that call site. Expected: final table from 71 to about 33 B/row. If it breaks more than three call sites, revert and report.
- [ ] **2.6 Gate.** Rerun the benches. Update `bench/micro.py` and `bench/layers.py` for renamed functions. Write `docs/perf/stage2.md`, with the new rows-per-8-GB figure. Stop.

**Not in this stage:** typed data columns in place of JSON, and row compaction. Both change the rows.

---

## Stage 3: parallel replications (DD section 9)

**Target:** 10 replications of M/M/1 at until 1e5 run at least 4.5x faster on 8 cores. The merged trace equals the serial one.

- [ ] **3.1 Split `Model.run`.** Extract `_run_rep(rep, until) -> list[RecordBatch]` (own env, rng, dispatcher, recorder, as today). `run` concatenates in replication order. No behavior change.
- [ ] **3.2 `workers`.** `Model.run(..., workers=1)` and `vz run -j N`. With `workers > 1`, replications run in a `multiprocessing` pool with the `fork` context, so lambdas and closures in the model need no pickling. Each child returns its batches; the parent concatenates in replication order. Default stays 1.
  - `# ponytail: fork only; on Windows workers > 1 raises. For spawn, start workers from the model file path (vz run already loads one).`
  - The parent model does not run, so `model.env` and `model.rng` stay unset after a parallel run. Document it, and document that replications must not share state through globals.
- [ ] **3.3 Tests.** `run(workers=4).trace.equals(run(workers=1).trace, check_metadata=True)` on the determinism model and two dogfood models. A stress test forks 200 small runs to catch a pyarrow and fork deadlock; if one appears, children return plain Python lists and the parent builds Arrow.
- [ ] **3.4 Gate.** Add a replications case to `bench/throughput.py` (serial and `-j 8`, wall and peak RSS summed over children). Write `docs/perf/stage3.md`. Stop.

---

## Stage 4: stats and report (DD section 7)

**Target:** `summarize` from 1,175 to under 200 ns per row. `vz report` from 5,050 to under 500 ns per row, with HTML under 6 MB at any trace length.

**A correction to DD section 7:** the 50x to 200x estimate holds for counts and step integrals. The station states, the by-attribute groups, and the bins are state machines over rows, and they stay in Python in this stage, on fewer rows. 100x for those needs the native kernel's language (stage 6, optional milestone).

**Numbers may move in the last bits** (numpy sums are not `math.fsum`). Stats are not the trace; the rule here is agreement with the old code to 1e-9 relative, and unchanged `vz validate` verdicts.

- [ ] **4.1 Oracle.** Copy today's `stats.py` to `tests/oracle/stats_ref.py`. `tests/oracle/test_stats_equivalence.py` runs `summarize` (plain, `by`, and `period` with `bin` and `sl`) on every identity-corpus trace with both and compares key sets exactly and values to 1e-9.
- [ ] **4.2 Add numpy** to `dependencies` (already in `uv.lock` through pyarrow and ciw).
- [ ] **4.3 Slice, don't group.** Replication rows are contiguous. Replace the `by_rep` dict of tuples with zero-copy table slices from the `rep` column's run boundaries.
- [ ] **4.4 Filter by kind before looping.** Each family reads only the kinds it uses, selected in Arrow before any Python row exists: `_pools_rep` (seize, release, capacity, fail, repair), `_vars_rep` (var), `_custom_rep` (custom), `_waits_rep` (enter and seize at Service and Seize blocks), `_bins_rep`, `_by_rep`, `_stations_rep` (its kinds, at Service blocks, plus fail and repair). The loop bodies do not change. Expected: these six passes together drop by 3x or more on M/M/1.
- [ ] **4.5 `_one_rep` in numpy.** It is 700 ns per row and touches every row. Vectorize per replication:
  - Levels, areas, peaks: stable sort by block code, `cumsum` of DELTA, clip times at warmup, `add.reduceat` per block.
  - Entries, exits, drops: masked counts per block.
  - Visit times: stable sort by (entity, block); each entry row is followed by its exit row; subtract.
  - Blocked, gate, batched, alive: the same step integral on their own rows.
  - Create rows: parse `data` only for rows whose string is not the cached root payload from task 2.3.
  - Expected: `_one_rep` under 60 ns per row.
- [ ] **4.6 Report.** `build_report` computes `per_rep` once and passes it down. `contents` and `output_rate` use the level arrays from 4.5. Every series is cut to at most 2,000 points (min and max per bucket, so peaks survive) before it reaches plotly.
- [ ] **4.7 Gate.** Rerun `bench/stats_cost.py` and `bench/profile_tools.py`. Write `docs/perf/stage4.md`. Stop.

---

## Stage 5: vz's own kernel (DD section 5)

**Target:** SimPy removed from `dependencies`. M/M/1 from about 1,750 to about 1,300 ns per row. No trace row moves. The event-order contract is written down, because stage 6 implements it a second time.

- [ ] **5.1 Write the contract.** A spec section "Kernel contract" that states, from SimPy 4.1's source (`simpy/core.py`, `events.py`) and vz's use of it:
  - The heap key `(t, priority, eid)`; when an eid is taken (at scheduling); URGENT for process start and interrupts, NORMAL for the rest.
  - `timeout` schedules at creation; `succeed` schedules at now.
  - Callbacks run in registration order. A process that yields an already-processed event continues in the same step.
  - `a | b`: what it checks at creation, the callback it adds to each operand, and the extra event it schedules when it fires.
  - `interrupt(cause)`: the urgent event, the removal of the resume callback from the awaited event, the throw into the generator.
  - A finished process schedules its own event.
  - `run(until)`: events at exactly `until` do not run.
  - **The rule for any shortcut:** an event with no callbacks when it is processed may be skipped, if its eid is still taken. Nothing else may be dropped or moved.
- [ ] **5.2 Kernel oracle.** `tests/oracle/test_kernel_equivalence.py`: hypothesis generates small process scripts (timeouts with many ties at equal t, zero delays, events succeeded by other processes, `|` conditions, interrupts with causes, yields of already-triggered events, nested process starts). Each script runs on `simpy.Environment` and on the vz kernel and logs `(now, label)` at every step. The logs must be equal. SimPy moves to the dev group and stays there as this oracle.
- [ ] **5.3 `vz/core/kernel.py`.** About 200 lines: `Environment` (`now`, `timeout`, `event`, `process`, `any_of`, `all_of`, `active_process`, `run(until)`), `Event` with `__slots__` (`succeed`, `triggered`, `value`, `__or__`), `Process` (`interrupt`, `is_alive`), `Interrupt` (`cause`). The step loop is inlined in `run`. Export `Interrupt` from `vz`.
- [ ] **5.4 Switch.** `Model.run` builds the vz environment. Blocks import `Interrupt` from `vz.core.kernel`. Update the Custom docstring, `tests/blocks/test_blk_custom.py` (`simpy.Interrupt`), `bench/micro.py`, and the README. Identity and the full suite must pass with no other change. Expected: kernel share of M/M/1 from 33% to about 20%.
- [ ] **5.5 Hot path trims.** One commit each, identity after each, revert below half the expected gain:
  - Resolve `takes_rng` once per callable at block construction into a bound caller, not per call (`core/callables.py`). Expected 2% to 4%.
  - Skip finished-process events that have no waiter (the rule in 5.1). Expected 3% to 5%.
  - In `transfer` and `offer`, read `model`, `env`, and hook attributes once; drop the `kw` dict on the unblocked path. Expected 2% to 3%.
  - `__slots__` on `Unit`, `Request`, `InPort`, `OutPort`. Expected 1% to 2% and less memory per live object.
- [ ] **5.6 Gate.** Rerun `bench/throughput.py`, `profile_models.py`, `layers.py`. Write `docs/perf/stage5.md`. Stop. **This gate also decides stage 6's open questions** (below).

---

## Stage 6: the native kernel

This stage gets its own detailed plan, written at the stage 5 gate, because its tasks depend on the contract from 5.1 and on the measurements up to then. What is fixed now is the architecture, the milestones, and the acceptance.

**Target:** an all-data M/M/1 at 40 ns per row or less (55x over today on one core), stretch 20. Every model the native engine accepts gives the same trace as the Python kernel.

### Architecture

- **Two engines, one contract.** `Model.run(engine="auto" | "python" | "native")`. The Python kernel stays forever as the reference and as the fallback.
- **Lowering.** At `run`, the model graph is lowered into the native engine's tables. Numbers and `dist.*` objects become native samplers. Python callables are kept as callbacks.
- **Three tiers:**
  1. All data (stock blocks, default `Entity`, no callables): fully native.
  2. Stock blocks with Python callables (samplers, `accept`, `on_full`, hooks, `where`, `priority`, factories, traced attributes): native loop, a call into Python per use. Entities get a Python object only when a callable needs one.
  3. A `Block` subclass that is not a stock type (the tests' `_At`, user blocks): `auto` falls back to the Python kernel for the whole model. Custom blocks start in tier 3 and move to tier 2 in milestone 6 if it pays.
- **Rng.** A native MT19937 with Python's string seeding (`random.Random(str)`, version 2: the string's bytes plus their SHA-512) and Python's exact algorithms for `random`, `getrandbits`, `expovariate`, `uniform`, `triangular`, `gauss` (with its cached second value), `lognormvariate`, `gammavariate`, `weibullvariate`, `choice`, and `randint`. `log`, `exp`, `sqrt`, `cos`, and `sin` call the platform libm directly, as CPython does. Python callables that take the rng get an object backed by the same native state, so there is one stream.
- **Trace.** Native columnar builders, handed to pyarrow through the Arrow C Data Interface with no copy. Fixed payloads are written natively; a payload holding a float or a user value is encoded by Python's `dumps` so the bytes match.
- **Dispatcher.** The stage 1 algorithm, ported.

### Open questions for the stage 5 gate
- **Language.** Recommendation: Rust with PyO3 and maturin (abi3 wheels, `arrow-rs` for the C Data Interface). Alternatives: C++ with pybind11, or Cython.
- **Custom blocks:** tier 2 or tier 3.
- **Native stats passes** (the state machines of stage 4): in or out.

### Milestones
- **M0 Toolchain.** `native/` crate, `uv run maturin develop`, one smoke test, wheel build for macOS arm64.
- **M1 Rng parity.** 1e6 draws of every variate, bit for bit against CPython, across 20 string seeds.
- **M2 Core loop.** Events per the contract, ports (offer, transfer, drain, blocking), Source, Queue (fifo), Delay, Sink, native trace. M/M/1 and the blocking golden are identical. First ns-per-row number.
- **M3 Resources.** Pools, shifts, failures, both clocks, dispatcher, preemption, Seize, Release, Service. mmc_service and the factory are identical.
- **M4 The rest of the block library.** SelectOutput, Hold, Wait, Batch, Unbatch, Split, Combine, Queue disciplines and patience, Var, `remove`.
- **M5 Callbacks.** Tier 2.
- **M6 Custom.** Per the gate decision.
- **M7 Selection and proof.** `engine="auto"`, the fallback rule, and the differential suite: the identity corpus and the hypothesis models run on both engines and must match. Benches for all three tiers.

### Acceptance
- The differential suite passes with zero differing rows.
- Tier 1 M/M/1 at 40 ns per row or less; tier 2 reported per callable kind.
- With `-j 8`, the 10-replication M/M/1 experiment is at least 250x faster than today.
- `vz validate` unchanged on both engines.

---

## Deferred, with the trigger for each

| lever | worth | trigger |
|---|---|---|
| Row compaction: one move row, no Queue head block rows (DD 6) | 1.5x to 2x downstream | the replay UI's trace needs are known |
| Typed data columns in place of JSON | less memory, faster stats | same |
| Streaming chunks to Parquet during the run | runs larger than RAM | a real model exceeds memory after stage 2 |
| Spawn-based workers | Windows | desktop packaging |
| Statistics without a trace | the last 2x to 4x toward 1000x | stage 6 is done and 1000x is still the goal |
