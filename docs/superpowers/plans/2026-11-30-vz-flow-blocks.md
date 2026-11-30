# vz Flow Blocks and Policies Implementation Plan (Plan 3 of 4)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every remaining modeling primitive from the spec: reroute, balking, `remove()`, reneging, hooks, named routing, Batch/Unbatch, Split/Combine, Hold/Wait with `model.signal()`, and a Custom block. Each is traced, invariant-checked, and covered by golden or analytical tests.

**Architecture:** Movement stays in `vz/core/ports.py` and resource state stays in `vz/resources/dispatch.py`. New blocks only call into those. `remove()` is implemented once in `Block` and delegates cleanup to a per-block `_removing(entity)` hook.

**Tech Stack:** as Plans 1 and 2.

**Spec:** `docs/superpowers/specs/2026-11-30-vz-core-design.md`, section "Flow blocks and policies (Plan 3)". The semantics there are normative; this plan does not restate them.

**Executor note:** executed inline by its author. Tasks pin files, interfaces, implementation notes, and test expectations; code is written in the TDD steps.

## Global Constraints

All Plan 1 and Plan 2 constraints, plus:
- New trace kinds `batch`, `unbatch`, `gate`; no others.
- `send()` events may succeed with `False`; every built-in sender must tolerate it (they already ignore the value; add a test).
- A block's `on_full` returning `"block"` from `remove(..., to=port)` is a `SimError`.
- The test acceptance level is the 99% CI via `formulas.assert_covers`; suspect results are checked on three seeds before anything is called a bug or noise.

## Task 1: Reroute, balking, `on_blocked`
**Files:** `core/ports.py` (`offer(entity, src, dst=None, _seen=None)`; `transfer(..., enter_data=None)`), `core/block.py` (`accept=`, `on_blocked=`, `full_policy` accepts an `InPort`).
**Notes:**
- Resolve the policy; if it is an `InPort`, check `_seen` for a cycle, then `offer` to it with `src` unchanged and `enter_data={"rerouted_from": dblock.id}`.
- A blocked offer calls `sblock.on_blocked(entity, sblock, dblock)` after recording `block`.
**Tests** (`tests/unit/test_policies.py`):
- A full Delay rerouting to an overflow Delay: entity 1 enters `overflow` at t=2 with `rerouted_from`.
- A two-block reroute cycle raises `SimError("reroute cycle")`.
- `accept=lambda e, b: e.id % 2 == 0` with `on_full="drop"` drops the odd ids.
- `on_blocked` fires once per blocked offer with the right target.
**Commit:** `feat: reroute via on_full port, accept predicate, on_blocked hook`

## Task 2: `remove()`
**Files:** `core/block.py` (`remove`, `_removing`), `core/ports.py` (`withdraw(..., resolve=False)` succeeds the event with `False` when `resolve`), `blocks/basic.py` (Delay: keep `self._procs`, interrupt), `blocks/queue.py` (`_removing` wakes the pump; the pump breaks out when its pick is gone), `resources/dispatch.py` (`cancel(entity)`), `blocks/resource_blocks.py` (Seize and Service `_removing`: cancel the request, Service releases its units and interrupts).
**Notes:**
- Order in `remove`: withdraw any blocked offer the entity has as a sender (search every downstream `InPort.waiting`) with `resolve=True`; call `_removing`; then lose it or transfer it.
- The Delay process catches `Interrupt` and returns.
**Tests** (`tests/unit/test_remove.py`):
- Remove from a Delay mid-timer: lost at that time, no later `exit`.
- Remove a blocked entity from the Source: the source resumes arrivals.
- Remove from a Queue while it is the picked head: the next entity is offered.
- Remove from a Service while in service: units are released and the next waiter is seized at the same t.
- Remove from a Seize while waiting: the request is cancelled.
- Move with `to=other.inp`: `exit` then `enter` (jockeying).
- `to=` a full target whose policy is `"block"`: `SimError`.
- Lost while holding Seize units: `SimError`.
**Commit:** `feat: remove() from any block, with cleanup of timers, offers, and resource requests`

## Task 3: Queue timeout (reneging) and `on_at_head`
**Files:** `blocks/queue.py`.
**Notes:**
- `timeout=` creates `timeout_out` (an output port, so `_elaborate` requires it to be connected).
- A per-entity timer process starts on enter. On expiry, if the entity is still present: withdraw its offer if it is the pick (no resolve; the pump re-picks), then `transfer(..., src=timeout_out)` with exit data `{"reason": "timeout"}`. This needs an `exit_data` parameter on `transfer`.
- If `timeout_out`'s target refuses, normal offer semantics apply: the entity is offered through `timeout_out.send` instead of being transferred directly.
- `on_at_head` fires whenever the pump's pick changes.
**Tests:**
- Golden: Delay 10 at capacity 1 behind a Queue with timeout 3. Entity 1 enters at 2 and reneges at 5 through `timeout_out`.
- `on_at_head` sequence for LIFO.
- Analytical (in Task 9): M/M/1+M.
**Commit:** `feat: queue timeouts (reneging) and on_at_head hook`

## Task 4: SelectOutput policies
**Files:** `blocks/routing.py`.
**Notes:** `policy=` is one of `round_robin`, `shortest_queue`, `first_free`; keep `self._rr` and reset it in `_setup`. `shortest_queue` measures `len(target.block.contents) + len(target.waiting)`.
**Tests:**
- Round robin over 3 sinks gives 0,1,2,0,1,2.
- `shortest_queue` into two single-server Delays balances them (entries differ by at most 1 with deterministic timing).
- `first_free` overflows to `out1` only while `out0` is full.
- Validation: exactly one of `probs`, `choose`, or `policy`.
**Commit:** `feat: SelectOutput round_robin, shortest_queue, first_free`

## Task 5: Batch / Unbatch
**Files:** `blocks/batching.py`, `core/trace.py` (kinds), `invariants.py` (state `("batch", id)` for members; conservation counts members inside batches), `stats.py` (`mean_in_batches`).
**Notes:**
- Batch keeps `self._timer` for the current batch's timeout, and closes when `size`, `close()`, or the timer fires.
- Create the batch entity with `model.new_entity(self.entity, self)` and append it to the contents.
- Members: record `batch`, remove them from the contents, and `member.block = None`; then send the batch entity out.
- `permanent=True` records `destroy` with `data={"into": id}` instead.
- Unbatch `_entered`: for each member, record `unbatch` (block=Unbatch), append it to the contents, set `member.block`, start a send process; then record `destroy` for the batch entity and remove it.
**Tests** (`tests/unit/test_batching.py`):
- Golden Batch(3), Delay 1, Unbatch, Sink: entities 0,1,2 arrive at t=1,2,3; batch entity 3 is created at t=3 with members [0,1,2]; unbatched at t=4 in order; destroyed at t=4.
- Timeout 1.5 with size 3: a partial batch of [0,1] at t=2.5.
- `permanent=True`: members are destroyed at batch time.
- `on_batch` sets `weight = sum`.
- Nested batches unbatch one level per Unbatch.
- Invariants: entering anything while inside a batch is caught; conservation is shown with members inside batches.
**Commit:** `feat: Batch and Unbatch with traced membership`

## Task 6: Split / Combine
**Files:** `blocks/batching.py` (Split, Combine), `core/entity.py` (`clones`, `clone_of` defaults), `invariants.py` (`clone_of` exists).
**Notes:**
- Split creates clones via `model.new_entity` with a factory that copies the traced attrs, or via `clone(original, i)`; record `create` with `clone_of`, then send the original to `out` and the clones to `clones_out` as separate processes.
- Combine keeps `self._waiting = {original_id: (original or None, [clones])}`. A clone's liveness is "not ended", tracked by an `alive` flag that Sink, drop, and permanent batch set on the entity (`entity._ended = True`).
- Check the release on every arrival, and also when a clone ends elsewhere: Combine registers a listener on the original (`original._combine = self`) that the end-of-life path calls.
**Tests:**
- Fork and join: Split(2), with the original going to Delay 5 and the clones to Delay 3 and 7 (through SelectOutput on a clone index); the original leaves Combine at t=1+7=8; both clones are destroyed with `combined_into`.
- A clone dropped on its branch: the original is released when the remaining clone arrives.
- `need` releases on the first clone.
- A plain entity passes straight through.
**Commit:** `feat: Split and Combine with clone lineage`

## Task 7: Hold / Wait and `model.signal()`
**Files:** `blocks/gates.py`, `core/model.py` (`signal()`, registry of signal listeners reset per replication), `core/trace.py` (`gate` kind), `stats.py` (`fraction_open`).
**Notes:**
- Hold is a pass-through: `can_accept` is `self.is_open and super()`. `_entered` sends immediately. `open()` records `gate` and calls `drain(self)`. Record the initial state at t=0.
- Wait: `free(entity)` starts a send process. `free_all` frees everyone in insertion order. `condition` is checked on enter and at `signal()`. `timeout` works as in Queue.
**Tests:**
- Hold closed from t=0 and opened at t=5 by a Custom-free helper process (`model.env.process` inside a subclass `_start`): blocked entities pass at 5 in order.
- `Hold(condition=...)` follows `signal()`.
- Wait freed by `free_all` at t=4.
- Wait `condition` with `signal()`.
- Wait timeout through `timeout_out`.
- `fraction_open` is 0.5 for closed [0,5) and open [5,10).
**Commit:** `feat: Hold and Wait gates with model.signal()`

## Task 8: Custom block
**Files:** `blocks/custom.py`.
**Notes:**
- Ports are named per the spec. `send(entity, i=0)` returns `outputs[i].send(entity)`. `request(entity, resources=None, alternatives=None, priority=0, preempt=False)` is `model._dispatch.request(...)` with normalized options. `release(entity, units=None)` releases all units if `units` is None.
- `_removing` interrupts the entity's process.
- `start(block)` is started in `_start`.
**Tests:**
- A custom process that waits 2, emits a custom event, and sends to `out1` when `e.id` is odd.
- A custom process that seizes a pool, holds 3, releases, and sends (trace shows seize and release with block=custom).
- `start` runs a background generator that calls `model.signal()` every 5.
- `remove` from inside a process body works.
**Commit:** `feat: Custom block with full process freedom through ports and dispatcher`

## Task 9: Validation, example, CLI
**Files:** `tests/analytical/test_flow_theory.py`, `tests/analytical/formulas.py` (`mm1_impatience(lam, mu, theta, nmax=200)` by birth and death, returning `L` and `P_abandon`), `examples/assembly.py`, `cli.py` (`mean_in_batches` appears automatically; add a Hold `fraction_open` column only if present).
**Tests:**
- M/M/1+M (λ=0.8, μ=1, θ=0.5): reneged entities go through `timeout_out` to a Sink named `reneged`, so abandonment = entries of `reneged` / system `created` (per replication, then estimate). Check it, and L, against `mm1_impatience`.
- M/M/1/K via `accept` balking (accept while the queue holds fewer than K-1): matches `mmck(λ, μ, 1, K)` `P_block` and L.
- Batch arrivals: Source expo(1) into Batch(4), a Delay of 3.5 at capacity 1, Unbatch, Sink. Throughput is 1 (stable, ρ=0.875), `mean_in_batches` is positive, conservation holds.
- Check every new analytical result on three seeds.
**Example:** `examples/assembly.py`: parts are split into two subassembly branches and joined, packed into batches of 6 with a timeout, a QA Hold is closed during a shift break by a `start` process, and impatient orders renege.
**Commit:** `test: flow block validation (impatience, balking, batch arrivals); assembly example`
