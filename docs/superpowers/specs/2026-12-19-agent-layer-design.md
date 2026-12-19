# vz agent layer: design spec (Phase 7)

Date: 2026-12-19
Status: approved for build. Harshit granted standing approval on 2026-12-19 for Phases 7 to 10: one canvas per agent type, design calls made by the orchestrator and listed under Calls, merge after green tests and one review.
Builds on: `2026-12-02-model-file-design.md`, `2026-12-02-editor-design.md`, `2026-12-06-2d-animation-design.md`, `2026-12-11-experiments-design.md`.
Evidence: the AnyLogic recon of 2026-12-19 (`/Users/harshitsinghbhandari/.ao/data/artifacts/vz-12/anylogic-ui-recon.md`).

## Intent

A team that knows AnyLogic will use Vaurez. Their kind of model is not a flowchart. Of Harshit's 18 AnyLogic models, the two serious ones (BuggySim, Kanjurmarg) use zero library blocks: the logic is agent types, populations, parameters, variables, functions, and events, on one canvas, with agents moving in space. Vaurez can say none of that today except through one `code` box and Custom blocks.

Phase 7 adds that layer to the engine, the model file, the replay, and the editor, and moves the editor to AnyLogic's shape: a model tree, and one canvas per agent type. Statecharts are Phase 8, experiments in the editor Phase 9, placeable charts Phase 10.

## Goals

- An **agent type** has parameters, variables, functions, events, and lifecycle actions. **Main** is the top agent type and is the model.
- A **population** holds agents of one type. Agents are created and removed during a run.
- Agents **move** in the model's space, by place or by point, and an action runs on arrival.
- A function can be **scheduled to run later** (AnyLogic's dynamic event).
- Model **parameters** are experiment inputs by name.
- All of it in Python and in the model file, giving the same trace rows.
- The replay shows agents moving. The report has a Populations section.
- The editor has a **model tree**, **one canvas per agent type**, a palette in sections, and a properties panel in sections.
- Proof: **Kanjurmarg** rebuilt in Vaurez agrees with the AnyLogic results.

## Non-goals (later)

- Statecharts, messages between agents, links and networks (Phase 8).
- Experiments as tree nodes and run from the screen (Phase 9).
- Chart and data elements placed by the user, beyond today's floor chart (Phase 10).
- Controls that act during a run (Phase 11, needs live mode).
- Agents nested inside agents other than Main. Agents entering flowcharts (Enter, Exit). Discrete space and steps. Condition events (they arrive with statechart conditions in Phase 8).

## Anti-goals

- A second engine path. Agents use the same clock, rng, recorder, and space as blocks.
- A trace that changes for any model that exists today. Every current `.py` and `.vz.json` model gives byte-identical rows.
- A file model that runs differently from the same model in Python.
- Losing anything from an existing file when it opens on the one canvas.

## Constraints

- Trace schema and existing row kinds do not change. No new kinds are needed (see Trace).
- No new Python dependency. No new UI dependency unless the plan shows the hand-written version is larger.
- House rules in `AGENTS.md` hold: no em or en dashes, no AI attribution, `ponytail:` comments on shortcuts, never tune a seed, statistical checks at 99% on fixed seeds.
- The Vaurez repo is public. Do not copy files from the Kanjurmarg project into it. Reference numbers and a credit line only.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Keep everything in the `code` box, add only a tree and a canvas | no engine work; the team still cannot see or select a parameter, variable, or function, and experiments cannot name an input |
| **B (picked)** | Agent types as real elements, with an agent being an entity that can also act | one concept for "thing in the model", so the replay, trace, invariants, and looks already work for agents; entity types become agent types with no code |
| C | A separate agent engine beside the block engine | free design; two clocks to keep in step, two traces to merge, and agents could never enter a flowchart later |

## Design: engine

### Agent types

`Agent` subclasses `Entity`. An agent has an id, traced attributes, a location (`at`), and `create` and `destroy` rows like any entity. What it adds is behaviour.

```python
from vz import Model, Agent, param, var

class Passenger(Agent):
    route = param("PF1")        # fixed for the agent's life, set at creation
    speed = param(1.3)
    crossed = var(False)        # state; every change records an `attr` row

    def on_startup(self): ...   # after creation
    def on_arrival(self): ...   # when a move_to finishes
    def on_destroy(self): ...   # before removal

    def step(self, leg): ...    # any other method is a Function
```

- `param(default)`: read-only after creation. Passing an unknown name to the constructor is an error.
- `var(initial)`: read and write. A number, bool, or string value is traced as an `attr` row (`var` is `traced` with a clearer name; `traced` stays). `var(initial, traced=False)` holds any Python value and records nothing.
- Inside a method: `self.model`, `self.main`, `self.rng` (the replication's rng), `self.now`, `self.population`.

### Main

Main is the model. Its parameters, variables, functions, events, and populations are declared on the `Model`:

```python
model = Model(seed=1)
model.param("multiplier", 1.0)                 # read as model.main.multiplier
model.var("fob2", 0)                           # existing Var: numeric, records `var` rows
model.var("log", [], traced=False)             # new: any value, no rows
model.function(spawn)                          # def spawn(main, entrance): ...
passengers = model.population("passengers", Passenger)   # optional size=, init=
model.event("minute_tick", tick, every=1.0)    # see Events
```

`model.main` is one object per replication through which all of these are read by attribute: `main.multiplier`, `main.fob2` (read and assign; assignment records the `var` row), `main.spawn("north")`, `main.passengers`. `model.vars[...]` keeps working. Names are unique across Main's params, vars, functions, events, populations, blocks, and pools.

### Populations

```python
p = main.passengers.add(route="FOB2", at="naval_gate")   # creates one agent, runs on_startup
main.passengers.remove(p)                                  # runs on_destroy, records destroy
len(main.passengers); for a in main.passengers: ...; main.passengers.random()
```

- `size=N` and `init={...}` on `model.population` create N agents at the start of each replication. An `init` value may be a callable `(index[, rng])`.
- Order of iteration is order of creation. `random()` draws from the replication's rng.
- `at` is the agent's first location: a place id, a point `(x, y)`, or None.

### Movement

```python
self.move_to(to, speed=None, via="straight")   # to: place id or (x, y); via: "straight" or "paths"
self.jump_to(to)                               # no time
self.stop()                                    # stays at the point reached
self.moving                                    # bool
```

- Time is length over speed, exactly as the Move block computes it. `speed=None` uses the agent's `speed` param if it has one, else the space's speed.
- `move_to` returns at once. `on_arrival` runs when the agent gets there. A new `move_to` during a walk replaces it from the point reached.
- It needs `model.space`. Without one, the error names the agent type.

### Events and scheduled calls

```python
model.event("minute_tick", action, every=1.0, first=0.0)   # cyclic
model.event("open", action, at=30.0)                       # once
model.event("surge", action, rate=2.0)                     # exponential gaps, mean 1/rate
model.event("alarm", action)                               # fires only when restarted
main.events.alarm.restart(5.0); main.events.alarm.reset(); main.events.alarm.active
```

An agent type declares events the same way as class attributes (`tick = event(action_name, every=1.0)`); each agent gets its own, started at creation and reset at removal.

`self.after(delay, fn, *args)` runs `fn(*args)` after `delay`, and returns a handle with `cancel()`. This is AnyLogic's dynamic event, without a separate element: any function can be scheduled. Calls scheduled by an agent are cancelled when it is removed.

Actions run in zero time and must not `yield`. An action that raises names the agent type, the element, and the time, in the same form as a failing block.

### Trace

No new kinds, no schema change.

| What happens | Row |
|---|---|
| agent created | `create`, data `{"type", "attrs", "population"}`, block null |
| agent removed | `destroy`, block null |
| agent var changes | `attr`, block null |
| `move_to` | `move`, block null, same data as the Move block |
| `jump_to` | `move` with time 0 |
| Main traced var changes | `var`, as today |

Parameters are not rows: Main's values go in the run's meta (`graph.params`), an agent's in its `create` row's attrs. Events and scheduled calls record nothing by themselves; a model that wants a row calls `model.emit`.

Invariants learn that an entity with no block is an agent: it is in exactly one population from `create` to `destroy`, never in two walks at once, and each walk starts where the last one ended.

### Stats and report

`summarize` gains `populations`: per population, created, removed, and the size over time (mean, max, final), plus time alive for removed agents. The report gains a Populations section with a size chart per population. Main's `var` rows already chart.

### Experiments

A recipe input may bind a Main parameter by name: `params[multiplier]`. The Python factory form is unchanged. This is the "parameters and scenarios" gap that Kanjurmarg exposed.

## Design: model file

Additive, still `vz_model: 1`. An older Vaurez refuses the new keys by name, which is the right failure.

```json
{
  "params": [{"name": "multiplier", "default": 1.0, "x": 40, "y": 40}],
  "vars": [{"name": "fob2", "initial": 0}, {"name": "log", "initial": [], "traced": false}],
  "functions": [{"name": "spawn", "args": "entrance", "body": "self.passengers.add(at=entrance)"}],
  "events": [{"name": "minute_tick", "trigger": "cyclic", "first": 0, "every": 1, "action": "self.sample()"}],
  "populations": [{"name": "passengers", "agent": "Passenger", "size": 0, "init": {}}],
  "agents": [{
    "name": "Passenger",
    "params": [{"name": "route", "default": "PF1"}],
    "vars": [{"name": "crossed", "initial": false}],
    "functions": [{"name": "next_leg", "args": "", "body": "..."}],
    "events": [],
    "on_startup": "", "on_arrival": "self.next_leg()", "on_destroy": ""
  }]
}
```

- A function is `def name(self, <args>): <body>`. An action (`action`, `on_startup`, `on_arrival`, `on_destroy`) is a body with `self` only. In Main's elements `self` is `main`.
- `trigger` is `once` (`at`), `cyclic` (`first`, `every`), `rate` (`rate`), or `manual`. Numbers may be `{"code": ...}` as anywhere else.
- `entities` stays and means what it means today. An entity type and an agent type share one namespace; an `entities` item is an agent type with only attributes. The editor shows both as agent types.
- Every element may carry `x` and `y`, its position on its agent type's canvas.
- The `code` block stays, for constants and helpers that are not elements.
- The catalog (`modelfile.py`) describes these elements and their fields, so the checker reports every problem with its element and field, and the editor builds its panels from the same table.
- `space` gains `origin` (canvas x and y of the floor's zero point) and `scale` (canvas units per space unit). Missing, the loader assumes today's layout.

## Design: replay

- The state mirror (`serve/state.py`, `ui/src/replay.ts`) places an entity with no block on the floor by its `move` rows and `at`, and drops it on `destroy`.
- The entity drawer shows an agent's type, population, parameters, and variables over time.
- A model with populations and no blocks opens on the Floor view, and the Flow view is hidden.
- Agent looks use the existing `space.look(entity=TypeName, ...)`.
- The side charts add one series per population (its size).

The replay keeps its Flow and Floor views. Merging them is listed under Left open.

## Design: editor

AnyLogic's shape, Vaurez's styling.

```
+--------------------------------------------------------------------------+
| File  name  saved      [Edit] [Replay] [Results]     undo redo save  Run |
+--------------+-------------------------------------------+---------------+
| [Model][Pal] | [Main] [Passenger]                        | name - Kind   |
|              |                                           |               |
| Main         |   one canvas: blocks and connectors,      | > General     |
|  Blocks      |   parameters, variables, functions,       | > Action      |
|  Pools       |   events, populations, places, paths,     | > Advanced    |
|  Populations |   walls, shapes, charts                   | > Notes       |
|  Parameters  |                                           |               |
|  Variables   |                                           |               |
|  Functions   |                                           |               |
|  Events      |                                           |               |
|  Space       |                                           |               |
|  Shapes      +-------------------------------------------+               |
| Passenger    | [Problems] [Console]                      |               |
+--------------+-------------------------------------------+---------------+
| problems  counts  file path                                              |
+--------------------------------------------------------------------------+
```

- **Left dock, two tabs.** Model: a tree, Main first, then each agent type; inside, one group per kind, shown only when it has members. Clicking a row selects the element and brings it into view. Right click: rename, duplicate, delete. Palette: sections Process (today's blocks and pools), Agent (Parameter, Variable, Function, Event, Population, Agent type), Space (Point, Area, Line, Spot, Path, Wall, Scale), Presentation (Rect, Oval, Text, Stroke, Image, Chart). Search stays.
- **Centre: one tab per agent type, one canvas each.** Main's canvas holds everything Logic and Floor hold today, in one pan and zoom space, plus the new elements as small labelled icons. The floor is drawn at `space.scale` from `space.origin`. An existing file opens with its floor placed clear of its flowchart; nothing is written until the user saves. Another agent type's canvas holds its elements and its look (the shapes drawn there are the agent's figure, with the canvas origin as the agent's position).
- **Right: properties in sections** that fold and remember their state: General, then per kind (Action, Trigger, Movement, Advanced), then Notes. The header reads `name - Kind`. With nothing selected it shows the agent type's own properties; for Main that includes today's Model panel (seed, run settings, code, notes).
- **Bottom dock:** Problems (today's strip, as a tab) and Console (the last run's output and error, with the failing element as a link).
- **Tabs Edit, Replay, Results stay.** The `Logic | Floor` switch in Edit is removed.
- Code fields (function body, actions) use today's code widget.

## Acceptance: Kanjurmarg

The reference is the AnyLogic model in `/Users/harshitsinghbhandari/Downloads/main-quests/headway-ieor/Kanjurmarg-simulation` (credit: github.com/biprabhanu/Kanjurmarg-simulation). Its logic is in `engine/FobEngine.java`; its results for 3 scenarios by 30 seeds are in `anylogic_batch_results.csv` and `data/scenario_summary.csv`.

- Build `examples/dogfood/kanjurmarg.py` and `kanjurmarg.vz.json`: Passenger agents in a population, arrivals by rate events, a route drawn per passenger, walking by `move_to` between waypoints, crossings counted in Main variables, a one minute cyclic event for utilization. Both forms give the same rows on the same seed.
- Write `docs/dogfood/kanjurmarg.md` with EXPECTED numbers before the first run: for each scenario (baseline, +10%, +20%), the reference mean and standard deviation of FOB 2 crossings, FOB 3 crossings, direct PF1 passengers, and mean utilization of each FOB.
- Run 30 replications per scenario for 60 minutes. For each of those numbers, a two-sample comparison of Vaurez against the reference replications must not reject at 99%. AnyLogic's random numbers differ from Python's, so agreement is statistical and never row for row.
- A result outside the interval is checked on 3 seeds and reported, never tuned away.
- The three scenarios run as one Parameter Variation recipe over `params[multiplier]`.
- The 90 runs finish in under 5 minutes on this machine; if not, report the time and the busiest rows.

## Tests

- Unit: params (read-only, unknown name), vars (traced and not), functions, each event trigger, `restart`, `reset`, `after` and `cancel`, population add, remove, order, `random`, lifecycle order, movement time and arrival, a walk replaced mid-way, removal mid-walk.
- Identity: every existing example, dogfood, and validation model gives the rows it gives on `main` today.
- File and Python twins: Kanjurmarg and one small agent model give equal rows.
- Validation: a rate event's count is Poisson (mean and variance); a population fed at rate a with life L has mean size aL.
- Property: random agent models (populations, moves, removals, events) pass the invariants.
- UI: unit tests for the tree, the canvas transform between floor and canvas units, and the state mirror with block-less entities. Playwright: add a parameter, a function, and a population from the palette; select from the tree; open an existing floor model and see blocks and floor on one canvas; run Kanjurmarg and see agents walk.

## Stages (one pull request each, in order)

1. **Engine, file, Kanjurmarg.** Everything under Design: engine and Design: model file, the tests, and the acceptance. No UI change.
2. **Replay.** Agents in the Floor view, the drawer, the population series, the report section.
3. **Editor.** The tree, one canvas per agent type, the palette sections, the sectioned properties, the bottom dock.

Each stage gets its own plan in `docs/superpowers/plans/`, a `Built` section added to this spec listing decisions and deviations, and a `BUILD-LOG.md` entry.

## Calls (made by the orchestrator on 2026-12-19; Harshit may overturn any)

- An agent is an entity that can act, not a separate kind of thing.
- Main is the model, not a class the user writes.
- Code is Python with `self`, not bare names: `self.count += 1`. Python cannot assign to a bare name the way AnyLogic's Java does.
- No Dynamic Event element. `after(delay, fn, *args)` schedules any function.
- Event triggers: once, cyclic, rate, manual. Condition waits for Phase 8.
- The model file stays at version 1 and grows keys.
- `entities` and `agents` share one namespace and one place in the editor.
- The editor's one canvas keeps the flowchart library it uses today and draws the floor in the same pan and zoom space, rather than rewriting the flowchart by hand.
- The replay keeps Flow and Floor as two views in this phase.
- Kanjurmarg's files are not copied into the public repo; only reference numbers, with credit.

## Left open

- One canvas in the replay.
- Agents inside agents; agents entering flowcharts.
- A parameter's value editor (slider, range) for experiments: Phase 9.
- Search and replace across a model; z order; named view areas; hide toggles.
- Several models open in one window.

## Built: stage 1 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-agent-layer-stage1.md`. Engine in `src/vz/core/agent.py` and `model.py`; file in `modelfile.py`; acceptance in `docs/dogfood/kanjurmarg.md` and `bench/kanjurmarg.py`. Every example and dogfood model (both forms) and every validation case gives the trace it gave on `main` at `9f53779`: 35 digests of header (without the version) and rows, byte-identical. `vz validate` output is unchanged.

Decisions the spec left open, or where the build differs:

- **No process per agent.** An event occurrence, an `after` call, and an arrival are each one `env.timeout` with a callback, dropped by a token when cancelled.
- **The constructor** (`Pop.add(**values)`, `init`) takes params and vars (a var's start value); any other name is an error naming the type and what it has. `init` may also give `at`.
- **The `create` row carries `at`** (as move rows write a location) when the agent has one, so the replay can place it before its first move. Agent params go in `attrs` with the traced vars; a param whose value is not strict JSON is refused by the row's JSON check. ponytail: an agent held in a param (a target) cannot be traced; record its id if that is ever needed.
- **`stop()` records a `move` row** with time 0 from and to the point reached, so the replay and the invariants know where the walk ended. `jump_to` records its `from` (null when the agent had no location) and runs no `on_arrival`.
- **Events.** `at` is the time after the owner starts (for Main, the run's start; for an agent, its creation). `first` defaults to 0. Each number may be a callable of the owner, worked out each time the next occurrence is scheduled. `restart(delay)` cancels and fires after `delay`; a cyclic or rate event goes on from there; with no delay a cyclic event uses `first` and a rate event a fresh gap; once and manual events need a delay. The next occurrence is scheduled before the action runs, so an action may `reset` its own event.
- **Main** refuses an assignment to a param or to a name it does not have (a typo becomes an error); an agent does not, since it is a Python object the user writes. Main's own names (`model`, `main`, `rng`, `now`, `after`, `events`, `emit`) cannot be element names. Main's traced vars are today's numeric `Var`; `traced=False` holds any value, reset to a copy every replication. Uniqueness across Main's elements, blocks, and pools is enforced only once a model has an agent-layer element, so existing models keep what they accept.
- **Errors** name the owner and element: `vz: raised in agent type 'Faulty' (Faulty#0), function 'boom' at t=3.0 (replication 0)`, `vz: raised in main, event tick at t=1.5 ...`. The innermost frame whose first argument is an agent or main gives the element; a lambda action is named by its event.
- **The trace header** gains `graph.params` and `graph.populations` (`name`, `agent`) only when the model has them; no events, functions, or agent types.
- **Invariants.** A walk that had ended must start the next walk where it ended. ponytail: a walk cut short (a new move or a stop) is not checked against the point reached, which needs the geometry in the checker.
- **Stats.** `per_rep` gains `("population", name, m)` for `created`, `removed`, `mean_size`, `max_size`, `final_size`, `mean_time_alive`. Agents also count as roots in the system metrics (created, destroyed, time in system as time alive), as any entity does. Agent walks are not in the walking stats (`mean_distance`, `mean_speed`), which belong to Move blocks; a distance per population can come with stage 2's report. A population named in the header starts each replication at size 0, so one that never had an agent reports zeros; its `mean_time_alive` is then missing, as an average of nothing is.
- **Experiments.** The input is written `{"kind": "param", "id": "multiplier"}` (the spec's `params[multiplier]`). Metric scopes `var` (`mean`, `min`, `max`, `final` of a traced Main var) and `population` were needed to read Kanjurmarg's numbers, so they are in.
- **Model file.** A body is compiled as `def name(self, args)` in the code namespace, so a syntax error names the element and the line within the body; an event's action is named `event <name>` for the error note. A population of an `entities` type is refused by name (`'Box' is an entity type; a population holds an agent type`): the namespace is shared, but an entity type has no behaviour. `space.origin` and `space.scale` are checked and kept for the editor; the engine does not read them. `describe()` gains `elements` and `triggers`.
- **Validation** (Poisson count of a rate event; Little's law for a population) lives in the test suite (`tests/analytical/test_agent_validation.py`, `tests/unit/test_population_stats.py`), not in `vz validate`, so its output stays as it was.
- **Kanjurmarg.** Time is in minutes (speed 78 m/min). The one minute cyclic event records each minute's utilization (`fob2_util`, `fob3_util`) for minutes 1 to 59: an event at t = 60 does not fire in a run until 60. The mean utilization is therefore kept as crossings over (`horizon` times capacity), updated at each crossing, which is the reference's definition (the mean of its 60 minutes). The acceptance runs as `bench/kanjurmarg.py`, which prints the table and the wall time.

## Built: stage 2 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-agent-layer-stage2.md`. No engine change; traces are as stage 1 left them (35 digests byte-identical to `main`, `vz validate` identical).

- **State mirrors** (`serve/state.py`, `ui/src/replay.ts`, pinned by two new fixtures: a Kanjurmarg run, and a small model that walks over paths and to points, jumps, stops, and removes). The state gains `agents` (agent to population) and the floor gains `pos` (an agent standing where no place is) only when the header lists populations, so every older trace replays to the same state as before. Agents are kept out of `where`: they are in no block, and the Flow view has nothing to show of them.
- **The floor** places an agent from its `create` row's `at`; a walk with no block ends at a place (on a free slot, taken as the walk starts, as for a Move block) or at a point. A stop is its time 0 move row. Looks by type work as before: a figure carries its type. A drawing's `e` gains `population`.
- **The drawer** of an agent shows its type, population, when it was made and removed, its number of walks, its values at the start and at the playhead, and each var change up to the playhead (from `/api/entity`, which gains `agent`). Params and vars are shown in one table: the trace does not say which name is which.
- **A model with populations and no blocks** opens on the floor and has no Flow switch; with no space either, the replay says its agents have nothing to stand in.
- **Charts**: one per population (its size), first in the side column, live from the state.
- **`vz run`** prints a populations table; **the report** gains a Populations section (the numbers and a size chart per population). Found on the way: the report raised on a model with no blocks (the diagram), and its Walking section counted every `move` row into a table keyed by `to`, which an agent's walk to a point (an object) broke; now the diagram is left out when there are no blocks and Walking counts Move blocks only.
- **The canvas** reports `data-walking` (figures walking now), for the browser test, which runs Kanjurmarg, sees passengers walk, and opens one.

## Built: stage 3 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-agent-layer-stage3.md`. No engine or file format change; traces as before (35 digests byte-identical to `main`, `vz validate` identical).

- **Left dock**: Model tree (Main, then each agent type; groups shown only with members; click selects and shows the tab; right click: rename, duplicate, delete) and Palette in four sections. Process keeps the catalog's block groups as subheadings, so search and the palette tests hold. On an agent type's tab, what belongs on Main (blocks, pools, populations, space, shapes) is greyed out.
- **One canvas per agent type, Main first.** Main's canvas is the React Flow canvas with blocks, pools, connections, Main's elements as small nodes, and the floor as one node drawn to scale by the replay's own drawing at `space.origin` and `space.scale` (default 10 canvas units per floor unit; with no origin it stands right of the flowchart, worked out on the screen only). Dragging the floor writes `origin`. An agent type's canvas holds its params, vars, functions, and events.
- **Call: the floor is edited in the floor editor, opened in place of the canvas** (double click the floor, its tree row, or a Space or Presentation chip, which also picks the tool; "Back to the canvas" closes it). The `Logic | Floor` switch is gone, but markup is not drawn by hand on the React Flow canvas itself: that is the cost of the spec's call to keep the flowchart library. An agent type's look is still edited in the floor editor's looks, not drawn on its canvas.
- **Elements placed by the screen**: an element with no `x`, `y` is laid out on the screen only (rows of five above Main's flowchart, or from an agent canvas's top left); nothing is written until it is moved. Elements added from the palette go in rows of six round the middle of the view.
- **Properties**: sections fold and remember it per title in the browser. The header reads `name - Kind`. Element fields come from the catalog's `ELEMENTS` table: a value is typed as JSON (a bare word is a string; `78.0` is read as `78`, as JavaScript reads numbers, which changes no number the engine computes) or, with its Python box ticked, code. A changed trigger keeps only its own times and gets the one it needs. Main's panel keeps the model's settings; its old Variables table is gone, since vars are elements now.
- **Bottom dock**: Problems (today's strip as a tab; empty, it says "Nothing to fix.") and Console (the last run: going, finished with its row count, cancelled, or failed with its message, problems, and a link to the failing block).
- **After review**: a rename to a name already taken in its scope is refused for elements and agent types too (Main's elements share names with blocks and pools; an agent type's are its own; agent and entity types share theirs). The tree's own rows are `#space` and `#main`, apart from any block id. The first view of Main's canvas fits the flowchart and elements, never below a zoom of 0.8; the floor is a pan or Fit View away.
- **A new agent type is `MyAgent`** (AnyLogic's own first name): `Agent` is taken by `vz.Agent` in the code namespace, which the check refuses.
- **Unchanged means unwritten**: Save (and Ctrl+S) with no edit since the load or the last save writes nothing. A browser test opens every example file, clicks through the tree, tabs, and docks, saves, and finds each file byte for byte as it was.
- **Acceptance**: a browser test builds Kanjurmarg from an empty model in the editor alone (settings, code block, every element, the agent type and its actions, all 17 way-points on the floor and its speed), saves it, runs it on the screen, and gets trace rows equal to the shipped file's over 3 replications on the same seed (data compared as JSON, so 78 and 78.0 are one number), and every var's final value equal. Nothing needed hand-edited JSON.
- **Browser tests changed**: three tests opened the floor with the `Logic | Floor` switch; each now opens it from a palette chip (Point, Rect, Image), and nothing else in them changed.
- **Left open**: agents in the Flow view of a model with blocks and agents (the Flow view draws entities in blocks; agents are in none, so it needs a place on the flowchart to draw them, which is more than a cheap add); drawing an agent type's look on its own canvas; drawing floor markup directly on Main's canvas.
