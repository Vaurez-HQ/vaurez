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

1. **Core + CLI** (this spec): headless library, trace, stats, CLI, static HTML report.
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
| kind | enum | create, enter, exit, block, unblock, seize, release, preempt, fail, repair, capacity, drop, destroy, attr, custom |
| entity | int, nullable | entity id |
| block | str | block id |
| port | str, nullable | port name |
| resource | str, nullable | pool id |
| unit | int, nullable | resource unit |
| data | json | attr deltas, user payloads |

File header (Parquet metadata): model graph (blocks, ports, connections, params), seed, replication index, library version, run config. A trace is self-describing: any UI can render it without the Python model.

Formats: Parquet via `pyarrow` (default), JSONL (debug).

User code can emit `custom` events via `model.emit(kind="custom", ...)`.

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

## Out of scope for Phase 1

Any web UI, canvas, live mode, spatial or 3D views, agent-based and system dynamics paradigms, optimization experiments, verticals, desktop packaging.
