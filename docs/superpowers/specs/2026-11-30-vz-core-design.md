# vz core: design spec (Phase 1)

Date: 2026-11-30
Status: Phase 1 implemented (Plans 1 to 4 merged into `main`, 2026-11-30)
Name: `vz` is a placeholder package name.

## Goal

An open simulation platform that competes with AnyLogic, built on SimPy. Phase 1 is the headless core: a domain-neutral block library, a trace that records everything, stats derived from that trace, a CLI to see the work, and a test suite that proves the numbers are correct.

## Guiding principle

**Freedom over polish.** Every behavior is a policy. Every policy accepts a built-in name or a Python callable. Every block can be subclassed. Nothing a user might want to change is hardcoded.

**One invariant:** all entity movement and resource state changes go through the port and trace layer. Users get full freedom inside blocks but cannot bypass observation. This is what makes validation, stats, replay, and every future UI work on user code too.

## Roadmap (each phase gets its own spec)

1. **Core + CLI** (this spec): headless library, trace, stats, CLI, static HTML report. Delivered in four plans: (1) kernel, (2) resources, (3) flow blocks and policies, (4) CLI tools, oracle, property tests.
2. **Replay UI**: local web app (FastAPI + React) that replays a trace file: play, pause, speed, scrub backward. Flowchart animation (entities as dots on edges) plus dashboards.
3. **Visual canvas**: drag and drop editor that reads and writes the same model the Python API builds.
4. **Live streaming**: engine steps in real time, parameters change mid-run.
5. **Spatial layer**: 2D then 3D physical views (paths, conveyors, movement). Another trace consumer.
6. **Desktop**: Tauri shell over the same web app, Python backend as a sidecar binary.
7. **Verticals**: deep domain libraries built on the core.

Desktop readiness rules, enforced from Phase 2: the frontend talks to the backend only over localhost HTTP/WebSocket; the backend is a standalone process (`vz serve --port X`); all file I/O goes through the backend.

## Decisions log

| Decision | Choice | Rejected |
|---|---|---|
| Engine | SimPy, core written from scratch | salabim (own engine, opinionated), forking FactorySimPy/ManPy (vertical) |
| Build order | Python library first, canvas later | canvas first; both at once |
| Platform | local web app, desktop-ready | desktop first; Jupyter-native |
| Run mode | run then replay; live later | live first |
| Verticals | none in core | choosing a vertical now |

## Model API

```python
from vz import Model, Entity, traced, dist
from vz.blocks import Source, Queue, Service, Sink
from vz.resources import ResourcePool

class Patient(Entity):
    acuity: int = traced(1)

m = Model(seed=1)
doctors = m.add(ResourcePool("doctors", capacity=3))
src  = m.add(Source("arrivals", interarrival=dist.expo(mean=2.0), entity=Patient))
q    = m.add(Queue("waiting", capacity=10, discipline="fifo", on_full="block"))
svc  = m.add(Service("treat", resources=[doctors], delay=dist.tri(1, 2, 4)))
sink = m.add(Sink("discharged"))
m.connect(src.out, q.inp); m.connect(q.out, svc.inp); m.connect(svc.out, sink.inp)

result = m.run(until=1000, replications=30)
result.trace          # pyarrow Table
result.stats          # derived from trace
```

Model lifecycle (borrowed from desmod): **build** (add blocks), **elaborate** (connect ports, validate graph: unconnected ports, type errors), **run**.

## Port protocol

- Blocks have named input and output ports. One output may connect to many inputs; routing picks the target.
- Movement is an offer and accept handshake. Upstream does `yield out.send(entity)`, a SimPy event that resolves when downstream accepts.
- Downstream decides with `can_accept(entity)` (default: capacity check; overridable).
- If it refuses, the `on_full` policy runs: `"block"` (offer waits), `"drop"` (entity destroyed, counted as lost), `"reroute"` (try another output), or `callable(entity, block)`.
- Waiting offers are held per input port. When space frees, the port chooses which offer to accept: FIFO across upstreams by default, or a callable.
- `block.remove(entity)` pulls an entity out of any block (reneging, cancellation, user logic).
- Every transition emits exactly one trace event, from this layer only.

## Block library (Phase 1)

| Block | Purpose |
|---|---|
| Source | creates entities (interarrival dist, schedule, callable, table/file, batch arrivals, max count) |
| Sink | destroys entities |
| Queue | holds entities; capacity, discipline, timeouts |
| Delay | holds for a duration; capacity optional |
| Seize / Release | acquire and free resource units |
| Service | Seize + Delay + Release in one block, with its own queue |
| SelectOutput | routes by probability, condition, round robin, shortest queue, callable |
| Batch / Unbatch | group into a batch entity and split back |
| Split / Combine | clone entities; join an original with its clones |
| Hold | gate that blocks flow until opened |
| Wait | holds entities until a condition or explicit free |
| Custom | wraps a raw SimPy generator with full `env` access; movement still goes through ports |

## Policies (every one accepts a callable)

- **on_full**: block, drop, reroute, callable.
- **Queue discipline**: fifo, lifo, priority, random, callable (sort key or full chooser). Timeouts, reneging, balking, jockeying via callbacks.
- **Durations and arrivals**: distribution, constant, schedule, `callable(entity, t) -> float`, table or trace file.
- **Routing**: probability, condition, round robin, shortest queue, callable returning a port.
- **Resources**: capacity schedules, priorities, preemption (resume, restart, drop), failures and repairs, multiple resource types per seize, alternative resource sets, resource units with attributes.
- **Hooks on every block**: `on_enter`, `on_exit`, `on_at_head`, `on_blocked`.

## Entities

Arbitrary Python objects subclassing `Entity`. Any fields. Fields declared `traced(...)` emit `attr` events on change, so state is replayable without logging everything. Every entity has a stable integer id.

## Trace

One row per event:

| col | type | meaning |
|---|---|---|
| rep | int | replication index |
| seq | int | order within a replication; breaks ties at equal `t` |
| t | float | sim time |
| kind | enum | create, enter, exit, block, unblock, seize, release, preempt, fail, repair, capacity, batch, unbatch, gate, drop, destroy, attr, custom, var, move |
| entity | int, nullable | entity id |
| block | str | block id |
| port | str, nullable | port name |
| resource | str, nullable | pool id |
| unit | int, nullable | resource unit |
| data | json | attr deltas, user payloads |

File header (Parquet metadata): model graph (blocks, ports, connections, params), seed, replication index, library version, run config. A trace is self-describing: any UI can render it without the Python model.

Formats: Parquet via `pyarrow` (default), JSONL (debug). `trace.write` and `trace.read` pick the format by suffix (`.parquet` or `.jsonl`); any other suffix is a `ValueError`.

User code can emit `custom` events via `model.emit(data, entity=None, block=None)`.

## Stats

Computed only from the trace, never tracked separately, so the UI and tests can never disagree. Per block: arrivals, exits, drops, time-weighted mean and max contents, time in block. Per resource: utilization, busy and idle intervals. Per entity: time in system. Across replications: mean and 95% CI (`Estimate.half`; `Estimate.half99` gives the 99% half-width, using `Estimate.df` when set, else n - 1). Warmup period is supported (discard events before `t_warmup`).

Helpers: `levels(table, block, rep)` (contents step series), `pool_levels(table, pool, rep)` (busy, capacity, and failed step series), `welch(a, b)` (difference of means with a Welch-Satterthwaite interval).

## CLI

- `vz run model.py [--seed N] [--reps R] [--until T] [--warmup T] [--out trace.parquet|trace.jsonl]`: runs and prints a `rich` summary (tables, CIs, sparklines).
- `vz validate`, `vz report`, `vz trace`: see "Tools and verification (Plan 4)".

## Correctness strategy

1. **Invariants, checked on every trace any test produces**: conservation (created = destroyed + dropped + in system), no negative contents, capacity never exceeded, time never goes backward, every `exit` matches a prior `enter`, every `release` matches a prior `seize`, Little's law within tolerance over long runs.
2. **Analytical**: M/M/1, M/M/c, M/M/c/K (drop), M/D/1 (Pollaczek-Khinchine), Jackson networks, priority queues, impatience, balking, failures. Closed form must lie inside the 99% CI across replications (see "Test acceptance level"); `vz validate` runs the same cases on several seeds.
3. **Oracle**: identical networks in Ciw; per-replication means must agree (Welch interval at 99% covers 0).
4. **Golden traces**: tiny deterministic models with hand-computed exact event sequences.
5. **Determinism**: same seed and model give a byte-identical trace.
6. **Property-based**: `hypothesis` generates random block graphs and policies; all invariants must hold.

## Layout

```
vz/
  src/vz/
    core/          model, entity, ports, block base, trace recorder and I/O
    blocks/        basic, queue, routing, resource_blocks, batching, gates, custom
    resources/     pools, schedules, failures, dispatcher (priorities, preemption)
    validation/    formulas, cases, verdict
    dist.py
    stats.py
    invariants.py
    cli.py
    report.py
  tests/
    unit/ invariants/ analytical/ oracle/ property/ golden/ determinism/
  examples/        mm1, clinic, assembly
  ref/             shallow clones of reference projects (gitignored, read-only)
```

Tooling: Python 3.12+, `uv`, `pytest`. Runtime dependencies: `simpy`, `pyarrow`, `rich`. Optional extra `report`: `plotly`. Dev group: `pytest`, `hypothesis`, `plotly`, `ciw`.

## References in `ref/`

Read for semantics, never vendored: simpy, ciw (oracle), salabim (feature checklist, animation ideas), desmod (lifecycle phases), jaamsim (block semantics checklist), factorysimpy, manpy, simprocesd (vertical references), simpylens (debug UI ideas), simulean (3D and agent-programmable competitor).

## Flow blocks and policies (Plan 3)

Decisions made for freedom first; each default can be overridden by a callable or a subclass.

### Port policy changes

- **`on_full`** becomes `"block" | "drop" | InPort | callable(entity, block) -> one of those`. Returning an `InPort` reroutes: the entity is offered to that port instead, which may itself accept, block, drop, or reroute. A reroute cycle (the same port twice in one offer) raises `SimError`. The `enter` event of a rerouted entity carries `data={"rerouted_from": block_id}`. No new trace kind.
- **`accept=callable(entity, block) -> bool`** on every block, checked together with capacity. A refused entity goes through `on_full`. This is how balking is modeled.
- **Send result:** the event returned by `send()` succeeds with `True` (accepted) or `False` (dropped, or removed while blocked). Senders must not assume `True`.

### `block.remove(entity, to=None)`

Pulls an entity out of any block at any time, including while it is blocked on an offer or inside a timer or a resource wait.
- The block's `_removing(entity)` hook cancels its internal work first: Delay and Custom interrupt the entity's process; Queue un-picks it; Seize and Service cancel a pending request; Service releases the units it holds for the entity. A pending blocked offer is withdrawn and its event succeeds with `False`.
- `to=None`: the entity is lost (`exit` then `drop`, `data={"reason": "removed"}`). It must not hold units (`SimError` otherwise; release first).
- `to=InPort`: the entity is moved there (`exit` then `enter`). If the target refuses it, its `on_full` applies, except that `"block"` raises `SimError`, since a removal has nothing to wait in.
- Jockeying is `remove(e, to=other_queue.inp)` from a hook or a Custom process.

### Hooks

On every block: `on_enter(entity, block)` and `on_exit(entity, block)` (Plan 1), plus `on_blocked(entity, block, target_block)`, called when an offer from this block blocks. On Queue: `on_at_head(entity, queue)`, called each time the entity picked to leave next changes.

### Queue additions

- `timeout=` (number, Dist, or callable(entity, t)) per entity. A timed-out entity leaves through a second output port `timeout_out`, which must then be connected. This models reneging. Its `exit` carries `data={"reason": "timeout"}`.

### SelectOutput additions

`policy=` as an alternative to `probs` or `choose`:
- `"round_robin"`: outputs in turn.
- `"shortest_queue"`: the target block with the fewest `contents` plus waiting offers; lowest index on ties.
- `"first_free"`: the first output whose target can accept now; `out0` if none can.

Exactly one of `probs`, `choose`, or `policy`.

### Batch / Unbatch

- `Batch(id, size=None, *, close=None, timeout=None, permanent=False, entity=Entity, on_batch=None)`. The batch closes when `size` members are present, or when `close(members, block) -> bool` (checked on each arrival) returns true, or when `timeout` has elapsed since its first member (a partial batch is released). At least one of `size`, `close`, or `timeout` is required.
- On close, a new batch entity is created at the Batch block (`create`, `data={"type", "attrs", "members": [ids]}`). Each member is absorbed: `batch` event (`entity`=member, `block`=Batch, `data={"into": batch_id}`); it leaves the block's contents and lives in `batch_entity.members`. `on_batch(batch_entity, members)` may set attributes (sum of weights, max priority, ...). The batch entity then flows on like any entity.
- `permanent=True`: members are destroyed instead (`destroy`, `data={"into": batch_id}`), and the batch entity has no members.
- `Unbatch(id)`: each member reappears in the Unbatch block (`unbatch` event, `data={"from": batch_id}`, contents +1) in original order, and is sent out. The batch entity is destroyed at Unbatch. Nested batches unbatch one level.
- An entity inside a batch is "in system, not in a block". Conservation: created = destroyed + dropped + in blocks + inside batches.

### Split / Combine

- `Split(id, copies=1, *, clone=None)`: for each entering entity (the original) creates `copies` clones (`create` at Split, `data={"type", "attrs", "clone_of": original_id}`). Clones copy the original's traced attributes unless `clone(original, i) -> Entity` is given. The original leaves through `out`, clones through `clones_out`. The original records its clones in `.clones`, and each clone records `.clone_of`.
- `Combine(id, *, need=None)`: holds the original and its clones as they arrive. By default it releases the original once every clone still alive has arrived (a clone that was destroyed or dropped elsewhere no longer counts). `need(original, arrived_clones) -> bool` overrides this. On release, the arrived clones are destroyed (`destroy`, `data={"combined_into": original_id}`) and the original leaves. An entity that is neither an original with clones nor a clone passes straight through.

### Hold / Wait

- `Hold(id, open=True)`: a gate that entities pass in zero time. While it is closed, `can_accept` is false, so upstream blocks (its `on_full` is fixed to `"block"`). `hold.open()`, `hold.close()`, and `hold.toggle()` record a `gate` event (`data={"open": bool}`). `Hold(..., condition=callable(block) -> bool)` sets the gate state from the condition at every `model.signal()`.
- `Wait(id, *, condition=None, timeout=None)`: entities enter and stay. They leave when `wait.free(entity)` or `wait.free_all()` is called; when `condition(entity, block)` is true on arrival or at any `model.signal()`; or when their timeout expires (through `timeout_out`, which must then be connected).
- `model.signal()` re-evaluates every Hold and Wait condition. Conditions are never polled, so the user controls when state is re-checked.

### Custom

`Custom(id, process, *, inputs=1, outputs=1, start=None, **block_kw)`. Ports are `inp`, or `in0..`, and `out`, or `out0..`. For each entering entity, `process(block, entity, port)` runs as a SimPy generator with full freedom: `yield block.env.timeout(...)`, `yield block.send(entity, i)`, `yield block.request(entity, resources, priority=...)`, `block.release(entity, units)`, `block.model.emit(...)`, `block.remove(...)`. `start(block)` is an optional generator started once per replication for background behavior. Everything still moves through ports and the resource dispatcher, so it is traced and invariant-checked.

### Invariants added

- `batch` only for an entity in the Batch block; `unbatch` only for a member of the batch entity that is in the Unbatch block; nothing else may happen to an entity while it is inside a batch.
- A clone's `create` names an original that exists.
- A `gate` event only for a Hold block.

### Stats added

- System: `mean_in_batches` (time-average number of members inside batches).
- Hold: `fraction_open`.
- Time in system for members runs from their own `create` to their own `destroy` or `drop`, through any batching.

### Correctness for Plan 3

- Golden traces: Batch(3) with Unbatch; batch timeout with a partial batch; Split(2) with Combine as a deterministic fork and join (release at the max of the branch times); Hold closed then opened; Wait freed by a signal.
- Analytical:
  - M/M/1 with exponential patience (Queue timeout): abandonment probability and L against the birth and death chain, solved numerically and truncated.
  - M/M/1/K via `accept` balking: against `mmck`.
  - Batch arrivals: Source to Batch(b) to a single deterministic server; check throughput and conservation.
- Property: random fork, join, and batch graphs keep all invariants (hypothesis, Plan 4).

### Test acceptance level

Analytical assertions use the 99% CI. There are about 30 checks, so 95% per check would miss by chance on most seed sets. Reports show 95%. A real bug shows up as a consistent bias across seeds: check suspect results on at least three seeds.

### Implementation decisions (Plan 3)

Choices made where this section was silent or would not hold as written. Each is normative from here on.

- **System departures.** `throughput`, `destroyed`, and `mean_time_in_system` count only `destroy` events without data (Sink destroys). Destroys with data are internal: absorbed into a permanent batch (`into`), combined (`combined_into`), or a batch entity destroyed at Unbatch (`unbatched`). As a result, members of a permanent batch do not contribute to time in system. `created` still counts every create (clones and batch entities included), so conservation holds.
- **Batch event order.** On close, each member's `batch` event is recorded before the batch entity's `create`, so the Batch block never exceeds its capacity for one event.
- **Unbatch destroy data.** The batch entity's `destroy` at Unbatch carries `data={"unbatched": n}`.
- **Batches with members cannot end whole.** Dropping a batch entity that still has members, or sending it into a Sink, raises `SimError` ("unbatch first"). Upgrade path: drop or destroy the members with it.
- **Unbatch pass-through.** An entity without members passes straight through Unbatch.
- **Late clones.** Once Combine releases an original (for example early, via `need`), its remaining clones no longer count as its clones and pass straight through any Combine.
- **`model.signal()`** calls `_signal()` on every block; there is no listener registry.
- **Hold gate events.** Hold records `gate` at t=0 and afterwards only when its state changes.
- **Custom requests** are checked against the model's pools at request time (`SimError` if the pool was not added).

## Tools and verification (Plan 4)

Plan 4 finishes Phase 1. Its job is to make "is the engine correct" answerable by anyone with one command, and to make traces inspectable without writing code.

### Validation cases ship in the package

- Analytical cases move from `tests/analytical/` to `src/vz/validation/`:
  - `formulas.py`: `mmc`, `mmck`, `md1`, `mm1_impatience`, plus priority-queue helpers.
  - `cases.py`: a list of `Case` objects (`CASES`, `find(name)`, `run_case(case, seed, scale=1)`). A `Case` has `name`, `description`, `build(seed) -> Model`, a `run` config (until, warmup, replications), `checks: list[Check]`, and the `seed` the test suite uses. A `Check` has `name`, `metric(result) -> Estimate`, `theory: float`, and an optional relative tolerance `tol` that replaces the CI.
  - `verdict.py`: `verdict(estimates, theory, tol=None) -> (label, bias)`.
- Every analytical check that exists in tests today becomes a case check. The count must not drop. The tests become a thin parametrization over `CASES` at one seed, so the CLI and the tests cannot disagree.
- `vz validate [--case NAME ...] [--seeds N] [--deep] [--list]`:
  - Runs each case on N seeds (default 3: 11, 13, 17; `--seeds N` takes the first N of the fixed primes 11 to 43, listed in the output).
  - Prints one row per check: theory, the simulated mean and 99% CI per seed, a bias score (mean over seeds of (sim - theory) / CI half-width), and a verdict:
    - `PASS`: theory inside the CI on every seed.
    - `NOISE`: a minority of seeds miss and the bias is under 1.
    - `FAIL`: a majority of seeds miss, or the absolute bias is 1 or more.
  - Exit code is 1 if any check is `FAIL`.
  - `--deep` runs 4x replications and 2x horizon and warmup, for chasing small biases.

### `vz report`

- `vz report TRACE [-o FILE] [--no-open]` writes one self-contained offline HTML file (Plotly JS inlined) from the trace alone. The Python model is not needed. The default output is `TRACE` with an `.html` suffix.
- Contents:
  - Header with run config and seed.
  - Model graph as a table of blocks, pools, and connections.
  - The same summary tables as `vz run`.
  - Contents of each block over time (replication 0, step lines).
  - Busy vs capacity of each pool over time, with failed units shaded.
  - Histogram of time in system.
  - Per-replication values of the system metrics, so the spread behind each CI is visible.
- Plotly is an optional extra, `pip install vz[report]`. Without it, `vz report` exits with an install hint. It is in the dev group so tests always run it.

### `vz trace`

- `vz trace TRACE [--rep R] [--entity ID] [--block ID] [--kind K ...] [--from T] [--to T] [--limit N] [--format table|jsonl] [--summary]`.
- Filters compose with AND. `--kind` repeats.
- `--summary` prints counts per kind and per block instead of rows.
- `--entity` follows one entity across blocks, batches, and clones: it also shows `batch`/`unbatch` rows whose data names it, and the `create` of its clones.

### JSONL traces

- `trace.write` and `trace.read` pick the format by suffix: `.parquet` (default) or `.jsonl`.
- In JSONL, the first line is `{"vz_meta": {...}}` and each further line is one event object with the schema's column names.
- A Parquet trace converted to JSONL and back must be equal, schema metadata included. `vz run --out x.jsonl` works.

### Ciw oracle

- `tests/oracle/` builds the same network in vz and in Ciw 3.x (`ciw` is a dev dependency) and compares per-replication means with a Welch interval at 99% (`stats.welch(a, b) -> Estimate` of the difference). The interval must cover 0.
- Networks, chosen for what closed forms cannot check:
  - Tandem with finite buffers and Type I blocking. Our blocked entity stays in its Delay holding capacity, which is Ciw's Type I. External arrivals that find the first buffer full are lost in Ciw, so the vz model uses `on_full="drop"` there.
  - Three-node network with probabilistic routing and feedback.
  - Two priority classes, preemptive resume.
  - Reneging with deterministic patience.
  - Baulking by queue length.
- Mapping notes live in the test module docstring. A mismatch is investigated as a bug in either tool before anything is changed.

### Property-based tests

- `tests/property/` uses hypothesis to generate model recipes. A recipe is a list of stage specs, each one of:
  - `Queue` (capacity, discipline, `on_full`)
  - `Delay` (capacity, dist)
  - `Service` (pool size, preemption policy)
  - `SelectOutput` (policy) with branches that merge again
  - `Batch` and `Unbatch` pair
  - `Split` and `Combine` pair
  - `Hold` toggled by a `start` process
  - `Seize` and `Release` pair
  - an optional feedback edge
  - an optional `Custom` start process that calls `remove()` on random entities
- The recipe is the hypothesis value, so a failing example shrinks to a readable model and is printed.
- Properties:
  - Every invariant holds (via the conftest hook).
  - The same recipe and seed give an identical trace.
  - Stats are consistent with the trace (entries minus exits equals final contents per block).
  - No `SimError` from a valid recipe.
- 200 examples, no deadline.

### Watch list

- Two results sat consistently but slightly off theory, though inside the CI: M/D/1 L (about 0.763 against 0.75) and preemptive-resume low-priority W (about 3.49 against 3.571).
- Plan 4 runs both under `--deep`. If the bias persists, it is debugged to a root cause (warmup transient, statistic definition, or a kernel bug) and the finding is recorded here.
- **Outcome (Plan 4): resolved as noise.** `vz validate --case md1 --case priority_preemptive --deep` (seeds 11, 13, 17; 80 replications, until 8000, warmup 800; mean ± 99% CI):
  - M/D/1 L, theory 0.75: 0.7562 ± 0.0068, 0.7470 ± 0.0065, 0.7523 ± 0.0074. Bias +0.25, PASS. Lq, theory 0.25: 0.2557 ± 0.0051, 0.2473 ± 0.0050, 0.2517 ± 0.0055. Bias +0.30, NOISE (seed 11 misses by 0.0006). The mean offset over seeds fell from about 0.006 at the default horizon to 0.0018 deep, about the 2.8x shrink of the CI; a real bias would keep its absolute size and its score would grow.
  - Preemptive resume W low, theory 3.571: 3.606 ± 0.078, 3.629 ± 0.085, 3.577 ± 0.081. Bias +0.40, PASS. The default-horizon runs sat below theory (about 3.49); deep runs sit above it. The sign flip rules out a systematic bias. W high: bias -0.02, PASS.
  - No kernel change.

### Implementation decisions (Plan 4)

- **Check count.** Before the move there were 26 analytical checks (25 closed-form CI checks plus Little's law). All 26 are `Check`s now; the `mean_in_batches > 0` smoke assert stays a plain test.
- **Tolerance checks.** `Check` has an optional `tol` (relative tolerance). A check with `tol` uses theory ± tol × |theory| instead of the CI in both the tests and `verdict`. Only Little's law uses it (`L / (lambda W)` per replication, theory 1, tol 0.03), since it holds up to edge effects and its CI is too narrow to cover them.
- **Case seed.** `Case` has a `seed` field, the seed the test suite uses (11, or 21 for the resource cases, as before the move).
- **Estimates.** `Estimate` gains `df` (None means n - 1) and `half99`, so a Welch estimate converts its half-width with its own degrees of freedom. `verdict` treats a seed as covering when |z| <= 1 + 1e-9, so the 95% to 99% rescale cannot flip an edge case.
- **Per-class sojourn** counts only Sink destroys (no data), matching `mean_time_in_system`.
- **`vz trace --entity`** links rows through the data keys `into`, `from`, `clone_of`, `combined_into`, `by` (preemption), and `members` (a batch's `create`).
- **Ciw time in system** is per individual: first `arrival_date` to last `exit_date` over the records of individuals in the exit node, excluding baulks and rejections. Ciw records are per node visit, so the per-record difference would be per node, not per system.
- **Property tests** compare entries minus exits with the live contents of the last replication (live block state belongs to the last replication), not replication 0. Drop-capable stages (Queue `on_full="drop"`, Service `on_preempted="drop"`) are not generated inside Batch or Seize pairs, since dropping a batch with members or an entity holding units is a `SimError` by design.
- **Results.** `vz validate` (seeds 11, 13, 17): 24 PASS, 2 NOISE (mm1_impatience L, mm1k_balking L; one seed each just outside, bias -0.06 and +0.38), 0 FAIL. The Ciw oracle agrees on all five networks; the tandem difference (z about 0.8) was rechecked on three other seed sets at 60 replications (+0.012, +0.008, -0.010). Hypothesis found no bug in 200 examples.

## Fix round A (from dogfooding)

Plan: `docs/superpowers/plans/2026-11-30-fixes-a.md`. Finding ids refer to `docs/dogfood/findings.md`.

- **Orphan clones (F12).** When an original ends (destroyed or dropped) while clones are still attached to it, those clones can never be combined. A clone waiting in a Combine is destroyed at once, and an attached clone that reaches a Combine later is destroyed on arrival: `destroy`, `data={"reason": "orphan", "clone_of": original_id}`. Attached clones elsewhere keep flowing (their work may be real, like a running lab test). Clones detached by an earlier `need` release still pass straight through.
- **Lost sinks (F18).** `Sink(id, *, lost=False)`. A lost Sink's destroy row carries `data={"lost": true}`, and stats count it as a drop (system `dropped`, `loss_fraction`, and the Sink's `drops`), not as a departure. Use it for reneging, balking, and LWBS exits.
- **Blocked time (F01).** New per-block metric `mean_blocked`: the time average of this block's entities with a blocked offer, from `block` and `unblock` rows. For a Source it is the share of time its arrival clock is paused, which is the demand a blocked Source silently loses. `vz run` shows the column when any block has blocking.
- **System metrics count root entities (F15).** A root is an entity whose `create` row has neither `clone_of` nor a non-empty `members` list: Source arrivals and permanent-batch products. `created`, `destroyed` (left through a non-lost Sink), `dropped` (drops and lost Sinks), `loss_fraction`, `mean_time_in_system`, and `throughput` count roots only. `mean_in_system` is the time average of live roots, batched members included (it used to sum block contents, which counted a batch as one and missed its members). New lines `clones_created` and `batches_created`. Per-block metrics are unchanged. Behavior change: models with Split or non-permanent Batch report different system numbers; the warehouse dogfood model's `mean_time_in_system` went from 67 (lines and waves mixed in) to 301, matching its order lead time.
- **Callables may take the rng (F05).** Every user callable may declare one extra trailing positional parameter and then receives the replication's rng: samplers `(entity, t[, rng])`, SelectOutput `choose`, Queue `discipline`, Batch `close`, Split `clone`, Combine `need`, Hold and Wait `condition`, `accept`, `on_full`, entity factories `([rng])`, and pool `unit_attrs` `(index[, rng])`. Only required positional parameters count, so a parameter with a default (the loop-capture idiom `lambda k=k: ...`) never receives it; `*args` callables and classes never do. Arity is read once per callable with `inspect.signature` and cached (`vz.core.callables`). Old two-argument callables are unchanged, and a model moved from a `model.rng` closure to the argument gives a byte-identical trace.
- **Queue priority (F17).** `Queue(discipline="priority", priority=None)`: `priority` is an attribute name (default `"priority"`) or `callable(entity[, rng]) -> number`. Higher first, FIFO on ties, the same convention as Service and Seize priority. Giving `priority` with another discipline is a `ValueError`.
- **Attribute changes on batched members (F31).** `attr` rows (and `custom` rows) for an entity inside a batch are valid, with no block. They are not movement, so the trace invariants accept them.
- **Reneging head (F32).** When a Queue entity starts reneging, the pump is woken at once, so the next pick is offered even if the renege offer itself blocks on `timeout_out`.
- **Per-block test suites (phase 1.5).** `tests/blocks/test_blk_*.py` hold one suite per block, plus inherited behavior. They give 100% line and branch coverage of blocks, ports, entity, and resources on their own, and catch 96.9% of mutants (`docs/testing/mutation.md`).
- **Patience for resources (F13).** `Service(..., timeout=None)` and `Seize(..., timeout=None)` take a number, Dist, or `callable(entity, t[, rng])` (`math.inf` means never). It covers only the wait for the first grant. On expiry the request is cancelled and the entity leaves through `timeout_out` with exit `data={"reason": "timeout"}`; the port exists only when `timeout` is set. A grant at the same t wins: the timer yields one zero delay before it checks, so every grant due at that instant happens first. After a preemption the patience does not restart. Validation case `mm1_impatience_service` checks it against the M/M/1+M formula.
- **Time-varying arrivals (F06).** `dist.rate_schedule([(t, rate), ...], period=None)` is a Source interarrival for a Poisson process with a step rate, repeating every `period` (or holding the last rate). It inverts the integrated rate from the current time instead of thinning, so it is exact, wastes no draws, and gives rate-0 segments no arrivals. Without a period, a last rate of 0 stops arrivals (the sampler returns infinity). It needs at least one positive rate.
- **Failure clock (F04).** `ResourcePool(..., clock="calendar" | "busy")`, default `"calendar"`. With `"busy"`, time to failure advances only while the unit is held: grants and releases wake the unit's clock process. A failure that falls due while the unit is held happens at its release, as on the calendar clock. After a repair a fresh time to failure is sampled. `clock="busy"` without `failures` is a `ValueError`. Validation case `failures_busy_clock` checks one failure per (mean TTF + mean residual job) busy minutes.
- **Held while blocked (F02).** `Service(..., release="before_send")` (default) frees units when the delay ends. `"after_send"` keeps them until downstream accepts, and a list of pools keeps only those (a machine waits with its blocked part while the operator moves on). Kept units stop being preemptible once the delay ends. The release happens in a new `Block._handover(entity)` hook that `transfer` and `lose` call before the `exit` row, so the rows read `unblock, release, exit, enter` (or `release, exit, drop`), and a unit freed that way can be granted before the `exit` row. Pool busy time then includes blocked time.
- **Units by attribute (F19).** Seize, Service, and `Custom.request` take `where`: a `callable(unit, entity[, rng]) -> bool` applied to every pool of the request, or a list with one callable (or None) per alternative. Only matching units are granted, still lowest index first, and only matching holders are preempted. The list form expresses preference inside one pool: `alternatives=[agents, agents], where=[dedicated, backup]`. A `pick` policy (least busy, longest idle) is not built; no model needs it yet.
- **Waits that react to resources (F22, F29).** `Wait(..., signal_on=[pools])` re-checks its condition after every release (outside a preemption, whose units go straight to the preemptor), capacity change, and repair in those pools, after the dispatcher has granted what it can. Pools find their listening Waits at setup. `Wait(on_free=callable(entity, block))` runs at once when an entity is freed by `free`, `free_all`, or its condition (not on timeout), so conditions can stay pure. Evaluation order is documented: contents order, one pass, and each check sees the effects of earlier frees (and their `on_free`).
- **Clone counts per entity (F23).** `Split(copies=int | callable(entity[, rng]) -> int)`, with 0 allowed: only the original leaves. A callable returning anything but an int >= 0 is a `SimError`.
- **Creating entities in a Custom (F30).** `Custom.create(factory, i=0)` makes a root entity from `factory([rng])` inside the block, records `create` like a Source arrival, and sends it through output `i`, returning the send event. It works from the per-entity process and from `start`.
- **Model variables (F28).** `model.var(name, initial=0)` returns a `Var` with `.value` (settable) and `.add(dx)`, numbers only. A new trace kind `var` (no entity, no block, `data={"name", "value"}`) records the initial value at the start of every replication and every change; changing a var outside a run is a `SimError`. The graph header lists vars (`{"name", "initial"}`), the invariants require var rows to name a declared var, and stats give `("var", name, "mean" | "min" | "max" | "final")`, with mean, min, and max over [warmup, until].
- **Group by attribute (F14).** `summarize(table, by=[attr, ...])`, `vz run --by ATTR`, and `vz report --by ATTR` (repeatable). Entity groups use the attribute's value in each create row (clones carry their own): per value, `created` (roots), `loss_fraction`, `mean_time_in_system` (roots leaving through a non-lost Sink), and `mean_wait <block>` per Service and Seize (enter to first grant, granted visits only), keyed `("by ATTR", value, metric)`. Unit groups need the unit attributes in the trace, so a pool with `unit_attrs` adds `"units": [attrs, ...]` to its first `capacity` row; per pool and value: `mean_busy`, `mean_capacity` (units of that value among the first k on shift), and `utilization`, keyed `("pool by ATTR", "pool value", metric)`. A grouped mean averages over the replications that have it; `created` counts 0 where missing.
- **Waiting time and time-of-day bins (F21).** New per-block metric `mean_wait` for Service and Seize: enter to first grant, per granted visit after warmup. `summarize(..., period=P, bin=B, sl=None)` and `vz run --period P --bin B [--sl S]` add, per bin of creation time of day (`t % P`) for roots created after warmup: `arrivals` (over the whole run), `mean_wait` (creation to the entity's first grant anywhere, granted ones only), `service_level` (granted within S, as a share of all arrivals, so lost ones count against it), and `loss_fraction`, keyed `("bin", start, metric)`. `bin` must divide `period`.
- **Custom values and vars in output (F27, F28).** Numeric (non-bool) fields of `custom` rows after warmup give, per block (or `model` without one) and field, `count`, `sum`, and `mean`, keyed `("custom", "block field", metric)`. `vz run` prints the var and custom tables, and the report adds them to the summary plus a step chart per var (replication 0). `summarize` now takes the union of keys over replications: a count or sum missing from a replication is 0 there, other metrics average over the replications that have them.
- **Preemptions and station states (F16, F03).** Per Service: `preemptions` (events after warmup: one per victim and instant, however many unit rows) and the time shares `share_busy`, `share_blocked`, `share_down`, `share_waiting`, `share_starved`, which sum to 1. The first state that holds wins: busy (an entity holds units from this Service and is not blocked), blocked (an entity is blocked on its exit), down (for every option, some pool has fewer unfailed units than the quantity needed), waiting (entities wait for units, for example an off-shift crew), starved (empty). The plan named four states; waiting was added so the shares add up. `vz run` prints a stations table with these and `mean_wait`.
- **CLI polish (F08, F11, F20, F09).** `Estimate` prints numbers of 10^sig or more as whole numbers with separators instead of `e+NN`. `vz run` prints counts as integers with separators. `vz trace` prints floats with 4 decimals. `vz report` takes `-o`, `--out`, or `--output`, and `vz trace --kind` takes several kinds per flag and is repeatable. A per-replication NaN (no data, like the mean time of a block nobody visited) is skipped when averaging, `Estimate.n` counts the replications with data, and `vz run` adds `(n/N)` when n < N. Blocks with no ports are left out of the block table. `vz trace --entity N --journey` prints one row per block visit: rep, block, in, out, duration, waited (enter to first grant there), and outcome (exit port, destroyed, dropped, or batched, with the row data).
- **A readable report (F10).** Contents over time is one small chart per block on a shared x range (replication 0). A new output-rate chart per Sink shows departures per time unit, mean over replications. `vz report --period P --bin B` folds the contents and output-rate charts onto one period: the time-weighted mean per bin over every period after warmup and every replication. A layered SVG diagram of the graph comes first: layers are BFS distance from blocks nothing feeds (so loops do not stretch it), with no layout dependency.

## Fix round D (from adversarial testing)

Plan: `docs/superpowers/plans/2026-12-01-fixes-d.md`. Finding ids refer to `docs/adversarial/findings.md`; decisions of 2026-12-01.

- **Nested Split/Combine (D21).** A Split's pair belongs to the Combines reachable (by static wiring) from both of its outputs; at any other Combine its original and clones pass straight through, so a clone split again for a fire-and-forget job still joins its own original. Nested pairs combine innermost first: an entity with live clones of a pair that belongs here is an original before it is anyone's clone. A Combine removes only its own pair's clones from `original.clones`. When an original ends, only clones waiting in a Combine as clones are orphaned at once; others are orphaned when they reach a Combine of their pair. Behavior change: a Combine that the original's wiring can never reach no longer holds or orphans that Split's clones.
- **Sampled times (D01, D02).** Every sampled time (delays, interarrivals, timeouts, failures) must be a real number >= 0, `math.inf` allowed; otherwise a SimError names the block or pool, the spec, the value, and t. A bad constant is a ValueError at construction. The invariants reject a NaN t.
- **Reentrant movement (D05).** `remove()` is allowed from any hook. `transfer` runs `on_enter` and `_entered` only while the entity is still in the block; a Queue re-picks if `on_at_head` removed its head; a Delay never interrupts the process that runs the hook.
- **accept re-check (D04).** `model.signal()` drains every block after re-checking conditions, so offers refused by `accept` are re-checked then, besides when the block frees space.
- **Zero-time loops (D03).** 1,000,000 trace rows at one t is a SimError naming the busiest blocks of the last 10,000 rows. The counter lives in `Model.record` (about 3 to 5% of run time; an own kernel can count events for free).
- **Movement integrity (D10, D11).** `send` refuses an entity that is not in the sending block or already has a blocked offer. An entity factory must return a new entity (one whose `id` is None).
- **Strict JSON rows (D12, D13).** Row `data` is written with `allow_nan=False` and no fallback: a non-JSON value, NaN, or infinity in traced attributes, `emit` data, vars, or unit attributes is a SimError naming the block and the row. Vars refuse NaN. The trace header keeps its lenient encoding (callables by name).
- **Messages (D06, D07, D08, D19).** An exception escaping a run gets a note naming the block (or pool) and t, found by walking the traceback after the fact. A priority must be a real number. A request for more units of a pool than its size (largest schedule step) is refused at elaborate and in `Custom.request`. A Custom process must return an iterator, and every yielded value must be a SimPy event.
- **Deadlock (D09).** After each replication, a cycle of waiting requests whose entities hold units the next one needs is reported with a `RuntimeWarning`; the run still returns its trace.
- **Trace files (D14, D15, D16).** The CLI prints without rich markup. `trace.read` raises `TraceError("path: reason")` for a missing, damaged, or header-less file or a schema that differs from this vz's, and warns when the header's version differs; the CLI turns a TraceError into a one-line exit.
- **Validation (D17).** `limit`, `capacity`, `replications`, and a `choose` result reject bools and non-ints. Rules for user code (sets in callbacks, read-only `contents`) are in the README (D18, D20).

## Performance architecture

Decided on 2026-12-01 from `docs/perf/deep-dive.md`. The plan is `docs/superpowers/plans/2026-12-01-performance.md`.

- **Bit-exact always.** A seed gives the same trace rows in every version and on every engine. The check is `tests/identity`: a fixed corpus of models with a stored hash of their logical rows. Stats may differ from older versions in the last bits; the trace may not.
- **The order of callbacks is the contract.** Events run by (time, priority, event id), ids given at scheduling, as SimPy 4.1 does it. A kernel may skip an event that has no callbacks when it is processed, if the id is still taken. Nothing else may be dropped or moved. The full contract is written in stage 5 of the plan and becomes a section here.
- **Rows are fixed; storage is not.** The trace keeps its row kinds and columns. `kind`, `block`, `port`, and `resource` may be dictionary-encoded, and the recorder builds Arrow in chunks. Row compaction waits for the replay UI.
- **The dispatcher skips only pure tests.** Requests with no `where` and no `preempt` are grouped by (priority, options) and tested only when one of their pools gained a unit or they are new. Requests with a `where` or with `preempt` are tested on every pass, in order, so the count and order of `where` calls stay as they were.
- **vz owns the kernel.** SimPy leaves the dependencies and stays in the dev group as a test oracle. Custom blocks are generators over `vz` events and catch `vz.Interrupt`.
- **Two engines.** The Python kernel is the reference. A native kernel runs the models it supports (stock blocks; Python callables through callbacks) and must match the reference row for row, including the rng: MT19937 with Python's string seeding and Python's variate algorithms. A model with a non-stock `Block` subclass runs on the Python kernel.
- **Replications may run in parallel** (`workers`, fork), merged in replication order, equal to the serial trace. Replications must not share state.

## Space and movement (Phase 5a, stage 1)

Decided and specified in `docs/superpowers/specs/2026-12-06-2d-animation-design.md`; built 2026-12-06 (plan `docs/superpowers/plans/2026-12-06-2d-stage1-engine.md`). What it adds to this spec:

- **A model may have a space** (`model.space`, a `vz.space.Space`): places (point, area, line), paths between places, walls. Blocks and pools take `place=`. An entity's location is `entity.at`: None, a place id, `(path id, distance from its from end)`, or `("xy", x, y)`.
- **Locations are stamped, never moved by the port layer.** An entity is where the block that created it is, then wherever a placed block it enters is (a jump in zero time if it was elsewhere), then where a walk ends. A clone starts where its original is; a batch where its Batch block is, or its first member; unbatched members where the batch is.
- **`Move(id, to=None, *, speed=None, via="paths")`** holds an entity for route length over speed. Entities still move between blocks only through ports, in zero time; the walk is time spent inside a block.
- **One new trace kind, `move`**, at the start of each walk: `data = {"from", "to", "paths", "length", "time"}`, where `from` is a place id, `{"path", "at"}`, or `{"x", "y"}`. Arrival is at `t + time` unless that entity's `exit` from the block comes first (a walk cut short; it is then at the point reached). The header's `graph.space` and a block's or pool's `place` exist only when set, so a model with no space has the trace file it had before.
- **Invariants added:** a `move` row only at a Move block, for an entity in it, once per visit, with `length` and `time` numbers >= 0, a `to` and paths that exist in the header's space, and consecutive paths that share a place.
- **Stats added:** per Move block `mean_distance` and `mean_speed` (walks of no time have no speed); system `mean_distance` per root that left through a Sink. Present only when a model has `move` rows.
- **Validation cases added:** `mm1_walk` (a walk before and after M/M/1 adds exactly the walk times) and `corridor_erlang_b` (a Move of capacity 3 that drops is an M/G/3/3 loss system).

## Experiments (Phase 6)

Decided and specified in `docs/superpowers/specs/2026-12-11-experiments-design.md`; built 2026-12-11 (plan `docs/superpowers/plans/2026-12-11-experiments.md`). What it adds to this spec:

- **An experiment is a list of cases, and a case is an ordinary run.** `vz.experiments.run_experiment` builds a fresh `Model` per case, sets its seed, and calls `Model.run`; every number is read from that run's trace with `stats.per_rep`. Nothing in the engine, the trace schema, the stats, or `vz run` changed.
- **Three modes differ only in their cases:** Parameter Variation (the product of explicit lists), Monte Carlo (one case, or one per sampled draw), Sensitivity Analysis (the baseline, then one input at a time). The Python API and `vz experiment` return the same records.
- **Seeds.** Variation and sensitivity cases all carry the experiment seed. A sampled draw's inputs come from `random.Random(f"vz-experiment-v1:inputs:{seed}")` and its model seed is the first 16 bytes of SHA-256 of `vz-experiment-v1:case:{seed}:{draw}`; both are saved, and they rebuild the case.
- **An input of a model file** is a name bound to one number or flag the file already holds; code, names, and structure cannot be bound. The document read from the file is never changed.
- **A metric that has no data is missing, not zero:** `null` in JSON, blank in CSV, and left out of means and distributions. A count that is absent is 0, as in `stats.summarize`.

## Out of scope for Phase 1

Any web UI, canvas, live mode, spatial or 3D views, agent-based and system dynamics paradigms, optimization experiments, verticals, desktop packaging.
