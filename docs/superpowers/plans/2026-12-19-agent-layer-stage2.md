# Agent layer, stage 2: replay

Spec: `docs/superpowers/specs/2026-12-19-agent-layer-design.md`, "Design: replay" and stats and report. Also what stage 1 left: the populations table in `vz run` and the report's Populations section.

## Shape

- Both state mirrors (`src/vz/serve/state.py`, `ui/src/replay.ts`, line for line) learn agents: a `create` row with no block names a population. The state gains `agents` (agent to population) only when the header lists populations, so existing traces replay as before. On the floor, an agent stands at a place (slots as today) or at a point (`pos`, a location as in move rows); its `move` rows (block null) are walks with no block; `destroy` drops it. A new fixture from an agent model pins the TypeScript port to Python.
- `scene.ts` draws agents: walking (to a place or a point), standing at a place's slot, or standing at a point. Looks by type already work, since a figure carries its type.
- `/api/series` gains `populations` (size over time); the side charts add one chart per population.
- `/api/entity` gains `agent` for an agent: type, population, created and removed times, its params, and each traced var's changes over time. The drawer shows them.
- A model with populations and no blocks opens on the Floor view and hides the Flow switch.
- `vz run` prints a populations table; the report gains a Populations section (a table and a size chart per population). The report's Walking section counts only Move blocks' walks (an agent's `to` may be a point, which broke the route table).

## Tasks (test first, one commit each)

1. This plan; `BUILD-LOG.md` entry for the stage 1 merge.
2. `vz run` populations table, report Populations section, Walking section limited to Move blocks.
3. Python state mirror for agents; `/api/series` populations; `/api/entity` agent history.
4. TypeScript mirror port and the agent fixture; scene draws agents.
5. UI: population charts, the agent drawer, Floor only for an agent model; Playwright: Kanjurmarg replay opens on the floor and passengers move.
6. Identity (35 digests against `main`), full suite, `vz validate`, UI unit and e2e tests, UI build; "Built: stage 2" in the spec; `BUILD-LOG.md`.

## As built

Tasks committed in order, one each. The decisions are in the spec's "Built: stage 2".
