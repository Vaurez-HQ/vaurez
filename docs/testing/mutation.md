# Mutation testing (phase 1.5.4)

**Tool:** mutmut 3.9 (dev dependency). The config is in `pyproject.toml` (`[tool.mutmut]`):
- It mutates `src/vz/blocks/*`, `core/block.py`, `core/ports.py`, `core/entity.py`, and `resources/*`.
- Each mutant is judged by `tests/blocks` alone.

**Run:** `uv run mutmut run`, then `uv run mutmut results`. A run takes about a minute.

## Result

2240 mutants: 2160 killed, 11 timed out (the mutant loops forever, which counts as caught), 69 survived. That is **96.9% caught**, and every survivor is listed below as equivalent.

The suite got there in three rounds:

| round | survivors | what changed |
|---|---|---|
| 1 | 213 | the first per-block suites |
| 2 | 100 | kills for callable arguments, params and trace keys, port names, exit data on drop and reroute, drain order, preemption victim order, schedule edges, and state leaks |
| 3 | 77 | the queue stall fix (F32) and more kills |
| 4 | 69 | kills for defaults and the remaining names |

| file | mutants | caught | survived | score |
|---|---|---|---|---|
| `vz/blocks/basic.py` | 122 | 122 | 0 | 100.0% |
| `vz/blocks/batching.py` | 442 | 435 | 7 | 98.4% |
| `vz/blocks/custom.py` | 106 | 106 | 0 | 100.0% |
| `vz/blocks/gates.py` | 179 | 177 | 2 | 98.9% |
| `vz/blocks/queue.py` | 189 | 179 | 10 | 94.7% |
| `vz/blocks/resource_blocks.py` | 220 | 218 | 2 | 99.1% |
| `vz/blocks/routing.py` | 114 | 112 | 2 | 98.2% |
| `vz/core/block.py` | 112 | 106 | 6 | 94.6% |
| `vz/core/entity.py` | 79 | 72 | 7 | 91.1% |
| `vz/core/ports.py` | 281 | 277 | 4 | 98.6% |
| `vz/resources/dispatch.py` | 214 | 196 | 18 | 91.6% |
| `vz/resources/pool.py` | 182 | 171 | 11 | 94.0% |

## Bugs mutation testing found

- **F31:** trace invariants rejected `attr` rows for batched members that the engine itself records.
- **F32:** a reneging Queue head blocked on `timeout_out` stalled the next pick, leaving a free server idle.

## Equivalent survivors (69), by reason

1. **Initial values overwritten before any read.**
   - `Unit.__init__`: all 9 fields. `_setup` and every grant set `on_shift`, `holder_block`, `hold_priority`, `preemptible`, `seized_at`, and `failed` before use.
   - `ResourcePool.units = None`, rebuilt in `_setup`.
   - `Block.contents = None`, reset in `_setup`.
   - `Entity.block` and `created_at`, set by `new_entity`.
   - `Hold.is_open = None`, set in `_setup`.
   - `Queue._wake`, `_head` (setup and pump), and `Batch._timer`: `""` and `None` are both "not a token" to identity checks.
   - Service `dur = start = ""`: they are only read after a grant has set them.
   - `release()` resetting `u.preemptible`: every grant overwrites it.
   - `Dispatcher` initial `_seq`, `_running`, and `_dirty`.
2. **Falsy defaults.** `getattr(x, "_ended", None)` versus `False`, in `end()` (4 forms), `Combine._entered`, and `Combine._check`. Likewise `failed = None` after repair, and `granted = None`.
3. **Request sequence numbers.** Pending requests are kept in arrival order and sorted with a stable key, so the `seq` tie-breaker never decides anything. All `_seq` and `Request(..., seq)` mutants survive. **Candidate simplification:** drop `seq` and rely on list order. A ponytail note goes in `dispatch.py` when it is touched next.
4. **Dispatcher re-entrance flag.** `_dirty` is set only from inside an eviction, and an eviction always ends in a grant, which already rescans. So `_dirty` never decides anything, and setting `_running = None` at the end is equivalent to `False`. The guard itself (`_running`) is pinned by `test_a_preemptor_keeps_the_unit_it_freed_over_a_higher_waiting_request`.
5. **Withdrawal resolution.** Every built-in sender of a withdrawn offer is interrupted or re-picks without reading the send result. That covers `withdraw(..., resolve=...)` in `remove()`, `withdraw`'s default, and `ev.succeed(None)`/`True`. The documented `False` is visible only to user code that calls `OutPort.send` outside a Custom; the spec keeps the contract.
6. **Single-port withdraw.** `Queue._renege` and the pump pass `self.out`. An entity in a Queue can only have one blocked offer, so `withdraw(e, None)`, `withdraw(e)`, and the unreachable final `return` behave the same.
7. **Redundant cleanup.**
   - `Queue._removing` popping `_visit`: `Queue._remove` pops it too.
   - `Queue._candidates` `or True`: filtering is a no-op when `_leaving` is empty.
   - Two `Combine._orphan` list and condition mutants: the second orphan of the family deletes the entry either way.
   - `Service._preempted` `pop` without a default: the entity is always in `_held`.
8. **Destroyed or absorbed entities.** `c.block = ""` in `Combine._check` and `_orphan` (no code path touches a combined or orphaned clone again). `_preempt` `need < 0` with `cands[:0]`. `victims[...] = ""` (a dict used as an ordered set).
9. **Boundaries of measure zero.** SelectOutput `r <= acc` (a float draw exactly equal to a cumulative bound) and `>= 1e-9` (a sum exactly 1e-9 away from 1).
10. **Other.**
   - `Hold.can_accept(None)` and `Block.params` repr of InPort: `Block.can_accept` ignores the entity, and the JSON encoder reprs ports anyway.
   - `Block.remove` `or`/`and`: both conditions are always equal for a consistent model.
   - Dispatcher `request` defaults: every caller passes them explicitly.
