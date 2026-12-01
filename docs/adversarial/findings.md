# Adversarial findings (Part D)

Ledger for Part D of `docs/superpowers/plans/2026-11-30-testing-phase.md`. Same format as `docs/dogfood/findings.md`.

- Severity: `bug` (wrong result, silent corruption, crash, or hang), `missing` (no way to get it), `errors` (right refusal, bad message), `friction`, `tooling`, `docs`.
- Status: `open` | `fixed <sha>` | `wontfix <reason>`.
- Every attack is a test in `tests/adversarial/`. A defined behavior is a passing test. A finding is a `strict` xfail that asserts the behavior we want, so fixing it turns the test into an XPASS failure until the marker is removed.

Run: `uv run pytest tests/adversarial`. Before fix round D: 48 passed, 56 xfailed. After it (plan `docs/superpowers/plans/2026-12-01-fixes-d.md`): every test passes except the D20 wontfix xfail.

## Summary

The engine core held: preemption chains, schedules to zero, failures at release, shared-pool alternatives, a Custom process removing entities from every block, huge splits and batches, extreme horizons, and determinism across `PYTHONHASHSEED` all behave correctly and keep every invariant. What breaks is the boundary with user code. Bad values from user callables pass unchecked (NaN times corrupt the trace silently), hooks that act on the model from inside movement crash, two patterns stall or hang with no diagnostic, and the CLI shows tracebacks for bad input. The overnight hypothesis run found one more engine bug in a valid model: a Split on a clone's branch deadlocks its Combines (D21). 21 findings: 7 bug, 1 missing, 6 errors, 4 tooling, 2 friction, 1 docs.

## Ranked

Ranked by harm (silent wrong result > hang > crash > bad message) times how likely a real model hits it.

| rank | id | severity | finding |
|---|---|---|---|
| 1 | D21 | bug | A Split on a clone's branch (nested Split/Combine) makes the inner Combine treat the clone as the outer original's clone: both Combines wait forever, silently; with removals it crashes ("orphan destroyed while holding"). |
| 2 | D01 | bug | A NaN delay puts NaN timestamps into the trace, and the invariants pass it; a NaN interarrival silently stops all arrivals. |
| 3 | D05 | bug | `remove()` from inside a movement hook (`on_enter`, upstream `on_exit`, `on_at_head`, `on_blocked`) crashes with KeyError, `list.remove`, or a self-interrupt. |
| 4 | D04 | bug | An `accept` refusal is re-checked only when the block frees space, so an empty block that refuses stalls its whole upstream forever; `model.signal()` does not help. |
| 5 | D03 | bug | A zero-time cycle, or an unlimited zero interarrival, loops forever at one t: the run hangs with no output. |
| 6 | D11 | bug | An entity factory that returns an already live entity corrupts the trace; only the test-only invariant check notices. |
| 7 | D12 | bug | Non-JSON values in traced attrs, `emit`, and unit attrs are stored by `repr`: memory addresses make two runs differ, breaking bit-exact traces. |
| 8 | D14 | tooling | Block ids are read as rich markup: `[/]` crashes `vz run` and `vz trace`, `[red]k` restyles the output. |
| 9 | D08 | errors | A request for more units than the pool ever has (`{p: 3}` on 2 units) waits forever, silently. |
| 10 | D10 | errors | A Custom process that sends an entity it does not hold (twice, or another block's) fails with a raw `list.remove` ValueError. |
| 11 | D06 | errors | Exceptions raised by user callables carry no block id and no sim time. |
| 12 | D02 | errors | A negative, None, or str sampled time fails inside SimPy ("Negative delay -1", "'<' not supported") with no block id. `dist.normal` for a time hits this. |
| 13 | D15 | tooling | Bad trace files (truncated, garbage, empty, bad or missing JSONL meta, bad row, plain Parquet, missing file, wrong suffix) give Python tracebacks. |
| 14 | D16 | tooling | No version or schema check: a trace from another vz version reads silently; one missing a column fails deep in the report (`KeyError: 'unit'`). |
| 15 | D13 | tooling | NaN and Infinity are written into the `data` JSON as bare tokens (not JSON; a JS replay UI's `JSON.parse` rejects them). A var accepts NaN. |
| 16 | D09 | missing | A hold-and-wait deadlock across two pools ends the run silently with the entities stuck. |
| 17 | D07 | errors | A non-number priority fails in the dispatcher sort ("bad operand type for unary -: 'str'"). |
| 18 | D19 | errors | A Custom process that is not a generator, or yields a number, fails with a cryptic TypeError or SimPy message. |
| 19 | D17 | friction | Small validation gaps: `limit=-3` accepted, `capacity=True` taken as 1, `replications=2.5` raw TypeError, `choose` returning `True` taken as output 1. |
| 20 | D20 | friction | `block.contents` is a public mutable list; mutating it (from a discipline, say) desyncs live state from the trace silently. |
| 21 | D18 | docs | A callback that iterates a set of strings makes the trace depend on `PYTHONHASHSEED`. The engine itself is verified hash-seed independent. |

## Decisions needed

1. **D03, zero-time loops:** raise a SimError after N events at one t (default about 1M, naming the blocks involved), or leave it to the user? Cost is one compare per event. Recommended: raise. **Decided 2026-12-01: yes.**
2. **D09, deadlock:** detect at the end of a run (pending requests whose units are held by entities that are themselves waiting) and report it as a warning in `vz run`, raise, or do nothing? Recommended: an end-of-run diagnostic, not an error, since a stuck entity at `until` can be legitimate. **Decided 2026-12-01: yes.**
3. **D12, non-JSON values:** refuse them with a SimError (traces stay strict JSON and bit-exact), or store a deterministic form such as the type name? Recommended: refuse. **Decided 2026-12-01: refuse.**
4. **D16, trace versions:** refuse a schema mismatch and warn on a version mismatch? Recommended: yes, both. **Decided 2026-12-01: yes.**

## Defined behaviors (passing tests)

- Discipline returning a stranger, `choose` returning a float, `on_full` returning garbage, a reroute cycle of three, releasing a unit twice, requesting a pool of another model, adding a pool to two models: each is a SimError or ValueError naming the block.
- A discipline that mutates its argument list is harmless (it gets a copy). `where` returning None means "no unit fits". A Hold condition that raises surfaces at setup.
- `accept` that flips on every call, capacity 1 everywhere, 50k clones from one Split, a 50k batch, a batch that never fills, `limit=0`, `until` of 1e-300, 1e308, and inf, a warmup one ulp below `until`, infinite delays: all run and keep every invariant.
- `on_blocked` opening the gate, `model.signal()` from `on_enter`, `close()` then `open()` from `on_exit`, a Queue `on_enter` that sends the entity on, a Custom process removing entities from every kind of block, removing an unbatched member while it is blocked: all correct.
- Preemption chain (C, then B preempts C, then A preempts B) resumes A, B, C in that order; Seize holders are never preempted; a schedule to 0 lets busy units finish and serves nobody until capacity returns; a failure due exactly at release fails the unit before anyone can grab it; alternatives that all share one pool; a quantity reachable only on a later shift.
- Report HTML escapes `<script>` in block ids; odd ids (unicode, newline, quotes, brackets) round-trip through Parquet and JSONL.
- The five dogfood models give byte-identical JSONL traces under `PYTHONHASHSEED=0` and `4242`.

## D2: hypothesis at scale

Command: `VZ_HYP_EXAMPLES=5000 VZ_HYP_UNTIL=200 VZ_HYP_DEPTH=3 VZ_HYP_WIDTH=4 uv run pytest tests/property --hypothesis-seed=20261201` (until 200, nesting 3, up to 4 stages per chain, every invariant checked on every run).

Result: **1 distinct failure (D21)** after 2341 passing examples, 4 failing, and 625 invalid in 20 minutes of generation; shrinking stopped after 5 minutes as too slow. Hypothesis stops at the first distinct error, so the run did not reach 5000; rerun after D21 is fixed to cover the rest. Shrunk example (seed 1, with the random remover):

```
Recipe(0.3, (SplitS(copies=1, inner=(), clone_inner=(QueueS(1, 'fifo', 'block'),
        SeizeS(size=1, inner=(SplitS(copies=1, inner=(), clone_inner=()),)))),), 0.0, True)
SimError: combine7: orphan Job#1 destroyed while holding [pool3[0]]
```

Without the remover and without resources, the minimal model in `test_adv_hypothesis.py` delivers 0 of 2 entities.

**Rerun after fix round D (2026-12-01):** the second run found a related case (a clone split again whose inner clones were removed), fixed by structural pairing in 1af0844 (output: `hypothesis-run.txt` is run 1). The third run, same command and seed, completed **5000 passing, 0 failing** (1269 invalid) in 60 minutes (`hypothesis-run-3.txt`). Part D is closed.

## Ledger

| id | attack | severity | area | what happened | test | suggested fix | status |
|---|---|---|---|---|---|---|---|
| D01 | zero and extreme values | bug | dist | `Delay("d", lambda e, t: math.nan)` records exits at `t = nan`; `check()` passes because every comparison with NaN is false. `Source` with a NaN interarrival schedules at NaN and creates nothing, silently. | `test_adv_policies.py::test_bad_sampled_delay_is_a_clear_error`, `test_nan_interarrival_is_a_clear_error` | `as_sampler` checks every sample: a real number, not NaN, >= 0 (inf allowed), else SimError naming the block and the value. The invariants also reject a non-finite or NaN `t`. | fixed c9e4830 |
| D02 | pathological policies | errors | dist | Negative, None, or str samples fail inside SimPy with no block id. | same parametrized test | Same check as D01. | fixed c9e4830 |
| D03 | zero and extreme values | bug | kernel | `Delay(0)` looping through a SelectOutput back to itself, or `Source("s", 0)` without a limit, never advances time; the run hangs with no output. | `test_adv_extremes.py::test_zero_time_cycle_is_detected`, `test_zero_interarrival_without_limit_is_detected` | A per-t event counter in the run loop: after N events at one t, SimError with the blocks most active at that t. Decision 1. | fixed 4320446 |
| D04 | pathological policies | bug | blocks | An offer refused by `accept` waits in `inp.waiting`, and `drain` runs only when the receiving block frees space. An empty block never does, so the entity and everything behind it wait forever. `model.signal()` calls `_signal`, which is a no-op on the base Block. | `test_adv_policies.py::test_refused_offer_is_rechecked_at_signal` | Base `Block._signal` calls `drain(self)`, so `model.signal()` re-checks refused offers; document that `accept` is re-checked on space freed and at `signal()`. | fixed 87212d1 |
| D05 | reentrancy | bug | blocks | `remove()` inside `on_enter` runs before `_entered`, so Delay pops a missing proc (KeyError), SelectOutput, Hold, and Service later send or remove an entity that is gone (`list.remove`). `on_at_head` removal breaks the Queue pump. `on_blocked` removal interrupts the active process (RuntimeError). Queue `on_enter` removal works. | `test_adv_reentrancy.py::test_remove_from_on_enter[*]`, `test_remove_downstream_from_on_exit`, `test_remove_from_on_at_head`, `test_remove_from_on_blocked` | Either make movement reentrant (run `_entered` only if the entity is still there; skip the pump's send if the head left; defer removal of the active process) or refuse `remove()` during movement with a SimError that says to use a zero-delay process. Reentrant is the friendlier fix; the dogfood LWBS pattern used exactly this hook. | fixed c479f3b |
| D06 | pathological policies | errors | api | A discipline, priority, condition, or Custom process that raises gives the raw exception with no block id or t. | `test_adv_policies.py::test_raising_callable_names_block_and_time` | Wrap the run loop: on an exception from a step, `add_note(f"in block {id} at t={now}")` from the active block. One try/except around `env.run`. | fixed 0808e4b |
| D07 | pathological policies | errors | resources | `priority=lambda e: "high"` fails in `sorted(..., key=-r.priority)`. | `test_adv_policies.py::test_non_number_priority_is_a_clear_error` | Check the priority is a real number when the request is made. | fixed 0808e4b |
| D08 | resources | errors | resources | `Service("sv", {p: 3})` on a pool of size 2 waits forever, no error. | `test_adv_resources.py::test_quantity_above_pool_size_is_refused` | At elaborate, refuse an option whose quantity exceeds the pool's size (max of the schedule). | fixed 0808e4b |
| D09 | resources | missing | resources | Two entities each hold one pool and wait for the other's: the run ends at `until` with both stuck, no message. | `test_adv_resources.py::test_hold_and_wait_deadlock_is_reported` | End-of-run wait-for graph over pending requests and unit holders; report cycles. Decision 2. | fixed 9830886 |
| D10 | reentrancy | errors | api | `block.send(e)` twice, or `send` of another block's entity, fails in `contents.remove` with a raw ValueError after recording an exit. | `test_adv_reentrancy.py::test_custom_sending_twice_is_a_clear_error`, `test_custom_sending_a_foreign_entity_is_a_clear_error` | `offer` checks `entity.block is sblock and entity not already offered` before recording anything; SimError naming the block. | fixed b565c55 |
| D11 | reentrancy | bug | api | `Source(entity=lambda: shared)` reuses one object: it gets a new id while still in the Delay, and the trace says it exits a block it is not in. Outside tests nothing notices. | `test_adv_reentrancy.py::test_factory_returning_a_live_entity_is_refused` | `new_entity` refuses an entity whose `id` is already set. | fixed b565c55 |
| D12 | determinism | bug | trace | `dumps(default=_jsonable)` stores `repr(o)` for non-JSON values: `"<object object at 0x10555bb10>"` differs run to run, and a set of strings is ordered by hash. | `test_adv_trace_tools.py::test_non_json_attr_value_is_refused` | Refuse non-JSON values in traced attrs, `emit`, vars, and unit attrs with a SimError naming the field. Decision 3. | fixed 4142485 |
| D13 | trace and tools | tooling | trace | `json.dumps` writes `NaN` and `Infinity` (Python accepts them, JSON does not). `Var` accepts NaN, and its mean then reads NaN with n = 0. | `test_adv_trace_tools.py::test_trace_data_is_strict_json`, `test_var_refuses_nan` | `dumps(..., allow_nan=False)` after mapping inf to a string or refusing it; `Var` refuses NaN. | fixed 4142485 |
| D14 | trace and tools | tooling | cli | Rich parses block ids as markup in every table. | `test_adv_trace_tools.py::test_cli_prints_markup_like_ids_verbatim` | `rich.markup.escape` on every id and value put in a table (or `Table(..., markup=False)` per cell via `Text`). | fixed 0bc53fa |
| D15 | trace and tools | tooling | cli | Every bad input file gives a traceback (ArrowInvalid, JSONDecodeError, KeyError, FileNotFoundError, ValueError). | `test_adv_trace_tools.py::test_bad_trace_file_is_a_one_line_error` | `trace.read` raises one `TraceError(path, reason)`; `main` turns it into `SystemExit(f"{path}: {reason}")`. | fixed 0bc53fa |
| D16 | trace and tools | tooling | trace | `version: 0.0.1` reads silently; a dropped `unit` column fails in the report with `KeyError`. | `test_adv_trace_tools.py::test_trace_from_another_version_is_flagged` | `trace.read` checks the schema exactly and compares the version; refuse a schema mismatch, warn on a version mismatch. Decision 4. | fixed 0bc53fa |
| D17 | zero and extreme values | friction | api | `limit=-3` accepted; `capacity=True` accepted; `replications=2.5` raw TypeError; `choose` returning `True` routes to output 1. | `test_adv_extremes.py::test_negative_limit_is_refused`, `test_bool_capacity_is_refused`, `test_float_replications_is_a_clear_error`, `test_adv_policies.py::test_choose_returning_a_bool_is_refused` | Validate ints as `int and not bool` in these four places. | fixed 3b2f082 |
| D18 | determinism | docs | api | Iterating a set of strings in a callback changes the trace with `PYTHONHASHSEED`. vz cannot see it. | `test_adv_hashseed.py::test_user_set_iteration_depends_on_hash_seed` | One line in the README's determinism notes: use lists, dicts, or `sorted(set)` in callbacks. | fixed 3b2f082 |
| D19 | reentrancy | errors | blocks | `Custom("c", lambda b, e, p: None)` fails with "'NoneType' object is not iterable"; yielding 5 gives SimPy's "Invalid yield value". | `test_adv_reentrancy.py::test_bad_custom_process_is_a_clear_error` | Check the process returns a generator; catch SimPy's invalid-yield error and re-raise naming the block. | fixed 0808e4b |
| D20 | pathological policies | friction | api | A discipline that does `q.contents.pop()` desyncs the queue from the trace silently. | `test_adv_policies.py::test_discipline_mutating_queue_contents_is_refused` | Expose `contents` read-only (a tuple view) and keep the list private. | wontfix: documented read-only in the README (`Rules for user code`); a private list in every block is not worth it |
| D21 | hypothesis at scale | bug | blocks | `Combine` decides by lineage (`entity.clone_of` and `orig.clones`), not by which Split made the pair. When a clone enters a second Split, the inner Combine sees it as a clone of the outer original and holds it waiting for that original, which waits at the outer Combine for it. Both stay forever. If the original ends meanwhile, the clone is orphaned while still holding units: SimError. | `test_adv_hypothesis.py::test_nested_split_on_a_clone_branch_combines` | Tag each Split pair with the Split (or a pair token) and have Combine match only pairs it belongs to: an entity that is an original here, by its own `clones`, wins over being someone's clone. Or pair a Combine with its Split explicitly (`Combine(split=a)`). | fixed 71d453c, 1af0844 |
