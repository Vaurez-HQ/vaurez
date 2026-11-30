Implement Plan 4 (tools and verification) of vz, a SimPy-based simulation platform meant to compete with AnyLogic. This plan finishes Phase 1, the headless core. Work inline in this session: do not spawn subagents, workers, or review fanouts.

## Where things are
- Repo: `/Users/harshitsinghbhandari/Downloads/main-quests/vz`, private GitHub `harshitsinghbhandari/vaurez`. Plans 1 to 3 are merged into `main` (171 tests green).
- Start from branch `phase4-spec` (local only, docs commits on top of `main`). Branch `tools-verification` off it and do all work there.
- Read first, fully:
  1. `docs/superpowers/plans/2026-11-30-vz-tools-verification.md`: the plan, 9 tasks, executed in order.
  2. `docs/superpowers/specs/2026-11-30-vz-core-design.md`, section "Tools and verification (Plan 4)". It is normative. Also read "Implementation decisions (Plan 3)", since it changed what system throughput and time in system count.
  3. The existing code before changing it: `src/vz/core/trace.py`, `src/vz/stats.py`, `src/vz/cli.py`, `src/vz/invariants.py`, `tests/conftest.py`, `tests/helpers.py`, `tests/analytical/`.
- `ref/ciw` is a shallow clone of Ciw 3.2.7. Use it to confirm Ciw semantics (blocking type, `queue_capacities`, records) before writing the oracle mappings. Never vendor or run code from `ref/`.

## How to work
- Use the superpowers:executing-plans skill. Do TDD per task, one commit per task with the plan's message.
- Tooling: `uv run pytest`, Python pinned to 3.12. Dependencies: add only `plotly` (optional extra `report`, plus dev) and `ciw` (dev), then `uv sync`.
- `tests/conftest.py` runs the trace invariants on every `Model.run`, so property tests get the invariant checks for free.
- Before Task 2, count the analytical checks in `tests/analytical/` and put that number in the Task 2 commit message. The count must not drop after the migration.
- Task 4 is an investigation. If deep validation shows a real bias, use superpowers:systematic-debugging and fix it with a failing test first. Record the outcome either way in the spec's Watch list.
- If hypothesis or Ciw exposes a bug, fix the kernel with a regression test. Do not weaken a property or an oracle tolerance to make it pass. If it is a genuine semantic difference that needs a spec decision, stop and ask.
- Freedom over polish. Intentional shortcuts get a `ponytail:` comment naming the ceiling and the upgrade path.

## Hard rules
- Never use em dashes or en dashes anywhere (code, comments, docs, commit messages, chat).
- Commit messages: no `Co-Authored-By` trailer, no AI attribution. The repo's git config already has the right author.
- Do not push, open PRs, or merge until I approve. When all 9 tasks are green, report and wait.
- Never tune a seed to pass a statistical check.

## Report when done
Say what was built per task, the test count, the `vz validate` table summary (verdict per check), the watch-list outcome with numbers, any bug that Ciw or hypothesis found and how it was fixed, and any spec deviation with the reason. Keep it short.
