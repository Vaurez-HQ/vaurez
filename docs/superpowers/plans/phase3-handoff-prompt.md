Implement Plan 3 (flow blocks and policies) of vz, a SimPy-based simulation platform meant to compete with AnyLogic. Work inline in this session: do not spawn subagents, workers, or review fanouts.

## Where things are
- Repo: `/Users/harshitsinghbhandari/Downloads/main-quests/vz`, private GitHub `harshitsinghbhandari/vaurez`. Plans 1 (kernel) and 2 (resources) are merged into `main`; 106 tests are green.
- Start from branch `phase3-spec` (local only, one docs commit on top of `main`). Branch `flow-blocks` off it and do all work there.
- Read first, fully:
  1. `docs/superpowers/plans/2026-11-30-vz-flow-blocks.md`: the plan, 9 tasks, executed in order.
  2. `docs/superpowers/specs/2026-11-30-vz-core-design.md`, section "Flow blocks and policies (Plan 3)". It is normative: the plan points to it instead of restating the semantics.
  3. The existing code before changing it: `src/vz/core/ports.py` (the only place entity movement is recorded), `src/vz/core/block.py`, `src/vz/blocks/queue.py` (the pump and withdraw logic is subtle), `src/vz/resources/dispatch.py` (the only place seize, release, and preempt are recorded), `src/vz/invariants.py`, `src/vz/stats.py`.
- `ref/` holds read-only shallow clones of reference projects (jaamsim, salabim, ciw, simpy, and others). Read them for semantics; never vendor them and never run code from them.

## How to work
- Use the superpowers:executing-plans skill. Do TDD per task: write the failing test, watch it fail, implement, pass, then commit one commit per task with the message the plan gives.
- Tooling: `uv run pytest`, Python pinned to 3.12 (`.python-version`). Do not add dependencies.
- `tests/conftest.py` automatically runs the trace invariants on every `Model.run` in every test, so a new block that breaks conservation or the exit/enter pairing fails existing tests. Fix the kernel, never the check, unless the spec changed the rule (it does for batch membership: update `invariants.py` per the spec).
- Helpers: `tests/helpers.py` (`events`, `kinds`, `golden_model`), `tests/analytical/formulas.py` (`mmc`, `mmck`, `md1`, `assert_covers` at the 99% CI).
- Golden traces are hand-computed from the spec. If one differs, fix the code, not the expected list, unless you can show the expectation contradicts the spec. In that case, stop and ask.
- Analytical tests: fixed seeds, never tune a seed to pass. If one fails, check three seeds. Consistent bias means a bug; a single miss means noise. Report which it was.
- Every policy accepts a built-in name or a callable. Freedom over polish. Intentional shortcuts get a `ponytail:` comment naming the ceiling and the upgrade path.

## Hard rules
- Never use em dashes or en dashes anywhere (code, comments, docs, commit messages, chat).
- Commit messages: no `Co-Authored-By` trailer, no AI attribution. The repo's git config already has the right author.
- Do not push, open PRs, or merge until I approve. When all 9 tasks are green, report and wait.
- Stop and ask on a real blocker or a spec ambiguity that changes behavior. Otherwise keep going.

## Known context
- Watch list from Plans 1 and 2, inside the CI but consistently slightly off: M/D/1 L (about 0.763 against 0.75) and preemptive-resume low-priority W (about 3.49 against 3.571). These are not your task; mention them if your work touches them.
- `send()` events may now succeed with `False` (dropped or removed); every sender must tolerate that.
- Queue's pump: after `remove()` or a timeout, the pump must not call `_pick()` on an empty queue. Use `withdraw(..., resolve=True)` for removals, so the pump's event fires with `False`.

## Report when done
Say what was built per task, the test count, every analytical result with its three-seed check, any spec deviation with the reason, and what's left for Plan 4. Keep it short.
