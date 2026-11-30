# vz Resources Implementation Plan (Plan 2 of 4)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resource pools with seize/release semantics rich enough for real models: multi-type requests, alternatives, priorities, preemption (resume, restart, drop), capacity schedules, failures and repairs. Everything traced, invariant-checked, and validated against priority-queue theory.

**Architecture:** A `ResourcePool` owns `Unit` objects. A per-replication `Dispatcher` holds every pending request in the model and, on any change (request, release, shift change, repair), grants the highest-priority satisfiable request. All `seize`, `release`, `preempt`, `fail`, `repair`, `capacity` trace events come from `vz/resources/dispatch.py` and `vz/resources/pool.py` only. Blocks (`Seize`, `Release`, `Service`) only ask.

**Tech Stack:** as Plan 1.

**Spec:** `docs/superpowers/specs/2026-11-30-vz-core-design.md` (Resources section and Policies).

**Executor note:** this plan is executed inline by its author in the same session, so it pins semantics, interfaces, and test expectations precisely and leaves code to the TDD steps.

**Renumbered roadmap:** Plan 3: Batch/Unbatch, Split/Combine, Hold, Wait, Custom, reroute, `remove()`, `on_at_head`/`on_blocked`, named routing policies. Plan 4: `vz validate`, `vz report`, `vz trace`, JSONL, Ciw oracle, hypothesis property tests.

## Global Constraints

All Plan 1 constraints, plus:
- New trace kind `capacity` (resource = pool id, data `{"capacity": k}`); spec updated.
- Every pool records `capacity` at t=0, so traces are self-describing for resources too.
- An entity reaching a `Sink` while holding units is a `SimError` (resource leak).
- Units are chosen lowest index first (deterministic).

## Semantics

**Request spec** (used by `Seize` and `Service`): `resources=` a pool, a list of pools (each counts 1, repeats add up), or `{pool: qty}`; or `alternatives=[spec, spec, ...]` (first fully satisfiable set wins). Exactly one of the two. Normalized to `options: list[dict[pool, int]]`.

**Priority:** `priority=` number or `callable(entity) -> number`; higher first, FIFO (request sequence) on ties. Satisfiable lower-priority requests may bypass an unsatisfiable higher one (no head-of-line blocking).

**Grant:** atomic across all pools of one option; each unit gets `seize` (entity, requesting block, resource, unit). `entity.held` lists held units.

**Release:** `Release(id, resources=None)` releases all held units, or only units of the listed pools. Each unit gets `release`.

**Service:** `Service(id, resources|alternatives, delay, *, priority=0, preempt=False, on_preempted=None, **block_kw)` = request, seize, delay, release, send. Entity stays in the Service's contents while waiting.

**Preemption:** a request with `preempt=True` that cannot be satisfied may take units held by Service entities whose `on_preempted` is set and whose priority is strictly lower (lowest priority first, latest seize first). Victim: `preempt` event per unit (data `{"by": requester_id}`), then `release` of all its units, then by policy: `resume` (re-request with remaining time), `restart` (re-request, fresh sample), `drop` (exit then drop, data `{"reason": "preempted"}`). Units seized via `Seize` are never preemptible.

**Schedules:** `ResourcePool(id, capacity, schedule=[(t, k), ...], period=None)`, first `t` must be 0; pool size = max k. At each change, units `0..k-1` are on shift. Busy units going off shift finish their task first, then become unavailable. `capacity` event per change.

**Failures:** `failures=(time_to_failure, time_to_repair)` (number, Dist, or callable(unit, t)), one process per unit. A busy unit fails at its release. `fail` / `repair` events.

**Stats:** per pool `("pool", id, m)`: `mean_busy`, `mean_capacity`, `utilization` (= busy area / capacity area), `mean_failed`, `seizes`, `failures`.

**Invariants:** seize only a free, non-failed unit; release/preempt only by the holder; fail only an idle unit; repair only a failed one; unit index < pool size; an entity must not be destroyed or dropped while holding units.

## Tasks

### Task 1: Pools, dispatcher, Seize, Release
Files: `src/vz/resources/{__init__,pool,dispatch}.py`, `src/vz/blocks/resource_blocks.py`, modify `model.py` (pools, graph, elaborate, `entity.held`), `trace.py` (`capacity` kind), `blocks/basic.py` (Sink leak check), `blocks/__init__.py`.
Tests `tests/unit/test_resources.py`:
- golden: Source every 1 (3 entities), Seize(pool cap 1), Delay 2.5, Release, Sink: entity 1 waits in Seize until 3.5, seize/release events in the right order with unit 0.
- multi-type `{a: 1, b: 2}` waits until both available; alternatives pick the first satisfiable set.
- priority callable reorders waiting requests; bypass lets a small request pass a blocked big one.
- Release subset releases only the listed pool.
- leak: Sink with held units raises `SimError`; unadded pool raises `SimError` at run.
Commit: `feat: resource pools with Seize and Release`

### Task 2: Service and preemption
Files: `src/vz/blocks/resource_blocks.py` (Service), `dispatch.py` (preempt).
Tests:
- Service golden: same timings as Task 1 golden through one block.
- preempt resume: low entity starts 10-unit job at 0, high arrives at 2 with preempt, low resumes at 7 and finishes at 15.
- restart: low finishes at 17. drop: low exits+drops at 2.
- non-preemptible holders (Seize) are never preempted.
Commit: `feat: Service block with preemption (resume, restart, drop)`

### Task 3: Schedules and failures
Files: `pool.py`.
Tests:
- schedule `[(0, 1), (5, 2)]`: second entity waiting from 2 is granted at 5; capacity events at 0 and 5.
- schedule down while busy: unit finishes current task, then stays unavailable.
- period repeats the schedule.
- failure deterministic: ttf 3, ttr 1, idle unit: fail 3, repair 4, fail 7, ...; busy unit fails at release.
Commit: `feat: capacity schedules and unit failures`

### Task 4: Resource invariants and stats
Files: `invariants.py`, `stats.py`.
Tests: negative invariant cases (double seize, release by non-holder, fail while held, destroy while holding); golden pool stats (mean_busy, utilization, seizes) hand-computed.
Commit: `feat: resource invariants and pool stats`

### Task 5: Analytical validation and CLI
Files: `tests/analytical/test_resources_theory.py`, `cli.py` (pool table), `examples/clinic.py`.
Tests (95% CI, fixed seeds, same no-tuning rule as Plan 1):
- M/M/3 via Service: L and utilization 2/3 (Erlang C).
- M/M/2 via Seize, Delay, Release: L.
- Non-preemptive priority M/M/1, two classes λ=0.3 each, μ=1: W1 = 1.857, W2 = 3.143.
- Preemptive-resume priority M/M/1, same rates: W1 = 1.4286, W2 = 3.5714.
- Failure availability: idle pool, ttf expo(9), ttr expo(1): mean_failed ≈ 0.1.
Commit: `test: resource validation against Erlang C and priority queue theory`
