# Agent layer, stage 1: engine, model file, Kanjurmarg

Spec: `docs/superpowers/specs/2026-12-19-agent-layer-design.md`, sections "Design: engine", "Design: model file", "Acceptance: Kanjurmarg", "Tests". No UI change in this stage.

Baseline: before any change, a digest (header without the version, and every row) of every example and dogfood model in both forms and of every validation case was taken on `origin/main` at `9f53779` (34 digests), and `vz validate` output was saved. Both are compared again at the end.

## Shape of the build

- `src/vz/core/agent.py`: `param`, `var`, `event` (class declarations), `Agent(Entity)`, `Population`, `Main`, event handles, scheduled calls. No SimPy process per agent: an event, an arrival, and an `after` call are each one `env.timeout` with a callback, cancelled by a flag. Actions run in zero time.
- `Model` gains `param`, `var(..., traced=False)`, `function`, `population`, `event`, and `main` (one object per replication). The run loop starts populations and events after blocks and pools; a model with none of them takes no new step, draws nothing, and records nothing new, so its trace is unchanged.
- The trace header's `graph` gains `params`, `populations`, and `agents` only when the model has them.
- Invariants: an entity created with no block is an agent; it is in one declared population until its `destroy` row (block null); its `move` rows have block null; a walk that had finished starts the next walk where it ended.
- `stats`: `populations` metrics per population (created, removed, mean, max, final size, mean time alive), as `("population", name, metric)` keys of `per_rep`, so `summarize` and experiments see them.
- Model file: top-level `params`, `vars` (with `traced`), `functions`, `events`, `populations`, `agents`; the catalog `ELEMENTS` in `modelfile.py` describes them; `problems` checks them without running code; `build` makes Python functions from the bodies and the same `Model` the Python API builds.
- Experiments: an input `{"kind": "param", "id": name}` binds a Main parameter's default; metric scopes `var` and `population`.

## Tasks (test first, one commit each)

1. Spec copied unchanged; this plan.
2. Agent types: `param` (read-only, unknown name refused), `var` traced and not, lifecycle (`on_startup`, `on_destroy`), populations (`add`, `remove`, order, `random`, `size`, `init`), the `create` and `destroy` rows, Main (`param`, `var`, `function`, `population`), unique names.
3. Events and scheduled calls: once, cyclic, rate, manual; `restart`, `reset`, `active`; agent events started at creation and reset at removal; `after` and `cancel`; an action that raises names the agent type, the element, and the time.
4. Movement: `move_to` (place or point, straight or paths), time as the Move block's, `on_arrival`, a walk replaced mid-way, `jump_to`, `stop`, removal mid-walk, no space names the type.
5. Trace header and invariants for agents; golden test of an agent trace.
6. Stats: populations; a population fed at rate a with life L has mean size aL.
7. Model file: catalog, problems, build; a small agent model as Python and file gives equal rows.
8. Experiments: param inputs, var and population metrics.
9. Validation and property: a rate event's count is Poisson (mean and variance); random agent models pass the invariants.
10. Kanjurmarg: `docs/dogfood/kanjurmarg.md` with EXPECTED numbers first; `examples/dogfood/kanjurmarg.py` and `.vz.json` (equal rows); `kanjurmarg_scenarios.vzexp.json` (three scenarios, 30 replications, 60 minutes); Welch two-sample comparison at 99% per number; wall time.
11. Identity against the baseline digests, full suite, `vz validate` unchanged, UI tests untouched, "Built: stage 1" in the spec, `BUILD-LOG.md`.

## As built

The tasks were committed in this order: 1 (spec and plan); 2 and 3 together (the unit tests use one-time events as their harness, so agents and events came in one commit); 4 and 5 together (agent `move` rows need the agent invariants to pass the suite's check on every run); 6; 7; 8; 9; the EXPECTED numbers; 10; 11. Decisions and deviations are in the spec's "Built: stage 1".
