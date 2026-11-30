# vz core: design spec (Phase 1)

Date: 2026-11-30
Status: draft, awaiting review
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
| kind | enum | create, enter, exit, block, unblock, seize, release, preempt, fail, repair, capacity, batch, unbatch, gate, drop, destroy, attr, custom |
| entity | int, nullable | entity id |
| block | str | block id |
| port | str, nullable | port name |
| resource | str, nullable | pool id |
| unit | int, nullable | resource unit |
| data | json | attr deltas, user payloads |

File header (Parquet metadata): model graph (blocks, ports, connections, params), seed, replication index, library version, run config. A trace is self-describing: any UI can render it without the Python model.

Formats: Parquet via `pyarrow` (default), JSONL (debug).

User code can emit `custom` events via `model.emit(data, entity=None, block=None)`.

## Stats

Computed only from the trace, never tracked separately, so the UI and tests can never disagree. Per block: arrivals, exits, drops, time-weighted mean and max contents, time in block. Per resource: utilization, busy and idle intervals. Per entity: time in system. Across replications: mean and 95% CI. Warmup period is supported (discard events before `t_warmup`).

## CLI

- `vz run model.py [--seed N] [--reps R] [--until T] [--out trace.parquet]`: runs and prints a `rich` summary (tables, CIs, sparklines).
- `vz validate`: runs the analytical suite, prints theory vs simulation with pass or fail.
- `vz report trace.parquet`: writes one static HTML file with Plotly charts, opens it.
- `vz trace trace.parquet [--entity ID] [--block ID] [--kind K]`: filtered event history.

## Correctness strategy

1. **Invariants, checked on every trace any test produces**: conservation (created = destroyed + dropped + in system), no negative contents, capacity never exceeded, time never goes backward, every `exit` matches a prior `enter`, every `release` matches a prior `seize`, Little's law within tolerance over long runs.
2. **Analytical**: M/M/1, M/M/c, M/M/c/K (drop), M/G/1 (Pollaczek-Khinchine), Jackson networks. Closed form must lie inside the 95% CI across replications.
3. **Oracle**: identical networks in Ciw; results must agree statistically.
4. **Golden traces**: tiny deterministic models with hand-computed exact event sequences.
5. **Determinism**: same seed and model give a byte-identical trace.
6. **Property-based**: `hypothesis` generates random block graphs and policies; all invariants must hold.

## Layout

```
vz/
  src/vz/
    core/        model, entity, ports, trace recorder
    blocks/
    resources/   pools, schedules, failures, preemption
    dist.py
    stats/
    cli/
    report/
  tests/
    unit/ invariants/ analytical/ oracle/ golden/ determinism/
  ref/           shallow clones of reference projects (gitignored, read-only)
```

Tooling: Python 3.12+, `uv`, `pytest`, `hypothesis`, `pyarrow`, `rich`, `plotly`, `ciw` (test dependency only).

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

## Out of scope for Phase 1

Any web UI, canvas, live mode, spatial or 3D views, agent-based and system dynamics paradigms, optimization experiments, verticals, desktop packaging.
