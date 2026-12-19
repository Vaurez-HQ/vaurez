# Statecharts (Phase 8): design

Date: 2026-12-19. Author: the orchestrator, under Harshit's standing grant for Phases 7 to 10 (same day). Builds on Phase 7 (agent layer), merged to `main` at `51604a6`.

## Intent

Six of the seventeen AnyLogic models on Harshit's disk use statecharts (the Bass diffusion variants, Zombies, RatMaze, BuggySim). An agent in those models is mostly its statechart: a set of states, and transitions fired by a timeout, a rate, a condition, a message, or an arrival. Vaurez has agents but no states, so none of those models can be rebuilt. This phase adds statecharts to the engine, the model file, the replay, and the editor.

## Goals

1. An agent type (and Main) can own one or more statecharts.
2. The five AnyLogic triggers: timeout, rate, condition, message, arrival.
3. Composite (nested) states, branches, final states, internal transitions, entry and exit actions, transition guards and actions.
4. Messages between agents, and from Main to agents.
5. State changes are in the trace, so the replay, the stats, the report, and experiments see them with no special case.
6. The editor draws a statechart on the agent type's canvas, with a Statechart palette section, in AnyLogic's manner.
7. Acceptance: Bass diffusion rebuilt and checked against theory.

## Non-goals (later)

- History states (shallow and deep). No model on disk needs them for its result.
- Agent networks and `send` to "all connected". A message goes to one agent, a population, or a random agent of a population.
- Agents shown in the Flow view; drawing an agent's look on its canvas (both left open by Phase 7).
- Statecharts on entity types that flow through blocks.

## Anti-goals

- A new trace kind or a schema change. Existing traces must stay byte-identical.
- A SimPy process per agent or per transition. Phase 7 uses one timeout with a callback per scheduled thing; this phase does the same.
- A second way to do what events already do. A statechart is for state; a cyclic tick stays an event.

## Constraints

- Every existing example, dogfood model, and validation case gives the trace it gives on `main` at `51604a6`, byte for byte.
- Determinism: the same seed gives the same rows. Transitions that become due at the same time fire in a fixed order (below).
- The house rules in `AGENTS.md`.

## Approaches considered

1. **A statechart as data on the agent type, run by a small interpreter in the engine** (chosen). States and transitions are declared; the engine schedules the active state's outgoing triggers. The model file, the editor, and the replay all read the same declaration.
2. **States as Python methods (a generator per agent that yields waits).** Natural to write, but it is a process per agent, it cannot be drawn, and the file cannot hold it.
3. **A third-party statechart library.** A new dependency for about 300 lines, and none knows the simulation clock.

## Design: engine

New module `src/vz/core/statechart.py`, exported from `vz` as `statechart`, `state`, `transition`, `branch`, `final`.

```python
class Person(vz.Agent):
    contact_rate = vz.param(10.0)

    adoption = vz.statechart(
        initial="Potential",
        states=[
            vz.state("Potential"),
            vz.state("Adopter", on_enter=lambda self: self.main.count_adopter()),
        ],
        transitions=[
            vz.transition("Potential", "Adopter", rate=lambda self: self.main.ad_effect, name="ad"),
            vz.transition("Potential", "Adopter", message="buy", name="word_of_mouth"),
            vz.transition("Adopter", "Adopter", internal=True,
                          rate=lambda self: self.contact_rate, action=lambda self: self.tell()),
        ],
    )
```

### States

- `state(name, parent=None, on_enter=None, on_exit=None, initial=None)`. A state with children is composite; `initial` names the child entered when the composite is entered. Names are unique within one statechart.
- `final(name, on_enter=None)`: entering it ends the statechart for that agent; no transition leaves it. It does not remove the agent; the action may.
- `branch(name)`: a decision point with no time spent in it. Its outgoing transitions carry `condition` only, are tried in declaration order, and the last may be `default=True`. A branch with no transition that holds is an error naming the agent and the branch.
- The active state of an agent is one leaf state per statechart, plus its ancestors. `self.<chart>.state` is the leaf's name; `self.<chart>.in_state("Name")` is true for the leaf and its ancestors.

### Transitions

`transition(source, target, *, timeout=None, rate=None, condition=None, message=None, arrival=False, guard=None, action=None, internal=False, default=False, name=None)`. Exactly one trigger, except from a branch.

| Trigger | Fires |
|---|---|
| `timeout` | that long after the source state was entered. A number or a callable of the agent, worked out on entry. |
| `rate` | after an exponential gap with that rate, drawn on entry from the agent's `rng`. A callable is worked out on entry. Rate 0 never fires. |
| `condition` | when the callable of the agent is true. Checked on entry, then after every action the engine runs (below). |
| `message` | when the agent receives a message equal to this value, or, if it is a callable, one for which it returns true. |
| `arrival` | when the agent's `move_to` arrives. |

- `guard`: checked when the trigger fires; false means the transition does not fire. A timeout whose guard is false is spent; a rate draws a fresh gap; a message is consumed only by a transition that fires.
- Order of a firing: exit actions from the leaf up to (not including) the common ancestor, the transition's action, entry actions down to the new leaf. Leaving a state cancels every trigger scheduled for it and its children.
- `internal=True`: the action runs, no state is left or entered, and a timeout or rate is scheduled again. Source and target must be the same state.
- A transition from a composite state fires from any of its children.
- Same time, more than one due: the transition declared first wins; the others are cancelled with the state. Inner states are tried before outer.

### Conditions

After every action the engine runs for the model (an event, an `after` call, an arrival, a message delivery, a transition) it checks the condition transitions of every agent that has one active, in creation order, and repeats until none fires. A loop of more than 1000 rounds at one time is an error naming the agents involved. ponytail: every active condition is checked after every action, which is O(agents with a condition) per action; if that shows in a profile, have conditions declare what they read.

### Messages

- `self.send(msg, to)`: `to` is an agent, a population (every agent in it, in creation order), or `population.random()`. `main.send(msg, to)` likewise. Delivery is at the same time, after the current action finishes, in send order.
- A message goes to each of the receiver's statecharts (the first transition that takes it fires, per chart), then to `on_message(self, msg, sender)` if the type defines it. A message nothing takes is dropped silently, as in AnyLogic.
- A message to an agent removed before delivery is dropped.

### Main

Main may own statecharts, declared with `model.statechart(name, ...)`. Triggers are the same except `arrival`.

### Trace

No new kinds, no schema change. A state change is an `attr` row with block null, key the statechart's name, value the new leaf state's name. The first state is in the agent's `create` row's attrs under the same key. Main's statecharts record a `custom` row `{"statechart": name, "state": leaf}`. Messages record nothing; a model that wants a row calls `emit`.

A statechart may not share a name with a param or var of its owner.

Invariants learn: a state value in an `attr` row for a statechart key is a declared leaf state of that chart (the header lists charts and their leaf states per agent type, under `graph.statecharts`, only when the model has them).

### Stats, report, experiments

- `per_rep` gains `("population", name, "<chart>.<state>.mean")` and `.final`: the count of agents in that leaf state over time and at the end. Composite states are not summed in the stats; the report may.
- The report's Populations section gains, per statechart, a stacked chart of counts by state over time.
- Experiments: the `population` metric scope takes those metric names with no further change.

## Design: model file

Additive, still `vz_model: 1`. On an agent type (and on the top level for Main):

```json
"statecharts": [{
  "name": "adoption", "initial": "Potential",
  "states": [
    {"name": "Potential", "x": 40, "y": 60, "w": 140, "h": 50, "fill": "#8ab4f8"},
    {"name": "Adopter", "on_enter": "self.main.count_adopter()", "x": 40, "y": 200}
  ],
  "transitions": [
    {"name": "ad", "from": "Potential", "to": "Adopter", "trigger": "rate", "rate": {"py": "self.main.ad_effect"}},
    {"name": "word_of_mouth", "from": "Potential", "to": "Adopter", "trigger": "message", "message": "buy"}
  ]
}]
```

State keys: `name`, `kind` (`state` default, `branch`, `final`), `parent`, `initial`, `on_enter`, `on_exit`, `x`, `y`, `w`, `h`, `fill`. Transition keys: `name`, `from`, `to`, `trigger`, the trigger's own value, `guard`, `action`, `internal`, `default`. Values follow Phase 7's rule: JSON, or `{"py": "..."}` for code. `problems()` reports, without raising: an unknown state, no initial, two triggers, a branch transition with a trigger, an unreachable state (a warning), a transition out of a final state, a clash with a param or var name.

## Design: replay

- A figure takes its fill from its state's `fill` when the agent's type has a statechart with fills (the first chart, if several); a look by type still gives the shape.
- The agent drawer shows each statechart's current state and the list of changes up to the playhead.
- Charts: per population and chart, the stacked count by state, live from the state mirror. The mirror gains state counts only when the header lists statecharts, so older traces replay as before.

## Design: editor

- Palette gains a **Statechart** section: Statechart entry point, State, Transition, Branch, Final state. Enabled on an agent type's canvas (and on Main).
- States are nodes on the agent type's canvas: resizable rounded rectangles; a state dropped inside another becomes its child. The entry point is a small arrow node pointing at the initial state; an entry point inside a composite sets its `initial`. Branch is a diamond, final state a ringed dot.
- Transitions are edges drawn from state to state, with a small icon at the start for the trigger (clock, rate, question mark, envelope, arrival flag), as AnyLogic draws them. An internal transition is a loop drawn inside the state.
- Properties: State (name, fill, entry action, exit action), Transition (name, trigger and its value, guard, action), Branch, Final state, in folding sections with the `name - Kind` header.
- The Model tree lists each agent type's statecharts, with states and transitions beneath.
- Problems lists `problems()`; clicking one selects the state or transition.

## Acceptance: Bass diffusion

`examples/dogfood/bass.py` and `bass.vz.json`: a population of N people, each with the `adoption` statechart above. Potential to Adopter by a rate `p` (advertising) and by a `buy` message; an adopter contacts a random person at rate `c` and the contact adopts with probability `f` (so `q = c * f`). Expected numbers go in `docs/dogfood/bass.md` before the first run.

1. **Exact, advertising only** (`q = 0`): adopters at time t are Binomial(N, 1 - exp(-p t)). Check the mean count at three times against that at 99% over 400 replications, fixed seeds, and again on two more seeds.
2. **Exact, two state chain**: an agent flipping A to B at rate a and back at rate b spends b / (a + b) of the time in A. Check the stats' mean count against that at 99%.
3. **Full Bass** (N = 10,000, p = 0.01, q = 0.4 or the values in the AnyLogic model on disk if it differs, horizon to saturation): the mean adoption curve over 30 replications lies within 2 percent of N of the Bass closed form F(t) = (1 - exp(-(p+q)t)) / (1 + (q/p) exp(-(p+q)t)) at ten evenly spaced times. This is a stated tolerance, not a statistical test: the agent model and the differential equation differ by a finite N term.
4. **Triggers**: a small model per trigger (timeout, condition, message, arrival, branch, composite, final, internal) with a hand-computed trace.
5. The Bass model is also built from an empty model in the editor in a browser test, saved, run, and gives the same rows as the shipped file on the same seed.
6. Wall time: full Bass, 30 replications, stated in the report; no limit set.

The AnyLogic Bass models on disk are reference reading only. Do not copy their files into the repo.

## Tests

Unit (each trigger, ordering, guards, composite exit and entry order, cancel on exit, messages, removal during a firing), property (random statecharts pass the invariants; the same seed gives the same rows), golden (one small trace), model file (round trip, `problems()` never raises on any JSON value), analytical (items 1 and 2 above, in the test suite, so `vz validate` output is unchanged), replay parity fixture (Python and TypeScript mirrors agree), browser tests.

## Stages (one pull request each, in order)

1. Engine, model file, stats, experiments, Bass acceptance items 1 to 4 and 6.
2. Replay and report.
3. Editor, and acceptance item 5.

## Calls (made by the orchestrator on 2026-12-19; Harshit may overturn any)

- State changes are `attr` rows, not a new kind. Keeps traces compatible and makes every existing tool see states for free.
- No history states and no networks in this phase.
- Conditions are checked after every action, not on a timer. Simple and exact; the cost is named above.
- A message that nothing takes is dropped silently, as AnyLogic does.
- The acceptance is against theory, not against an AnyLogic run: no AnyLogic batch numbers for Bass are on disk, and theory is the stronger check.
- States are drawn on the existing agent canvas with the existing flowchart library.
- Three staged pull requests by one worker, as in Phase 7.

## Left open

- History states; agent networks; statecharts on entity types.
- Summing composite states in the stats.
- What the builder decides beyond this goes in a "Built" section per stage, as in the Phase 7 spec.

## Built: stage 1 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-statecharts-stage1.md`. Engine in `src/vz/core/statechart.py` (with hooks in `agent.py` and `model.py`); file in `modelfile.py`; stats in `stats.py`; acceptance in `docs/dogfood/bass.md`, `examples/dogfood/bass.py` and `bass.vz.json`, and `bench/bass.py`. Every example and dogfood model (both forms) and every validation case on seeds 11, 12, and 13 gives the trace it gave on `main` at `51604a6`: 71 digests of header (without the version) and rows, byte-identical. `vz validate` output is unchanged.

Calls beyond the spec, or where the build differs:

- **Code values are `{"code": ...}`**, as everywhere else in the file (the spec's `{"py": ...}` named Phase 7's rule, which is `code`). `condition`, `guard`, and a code `message` are expressions; `on_enter`, `on_exit`, and `action` are bodies with `self`. A code `message` is an expression of `self` and `msg`; in Python a callable message is `fn(owner, msg)`.
- **Order at creation**: the `create` row (with each chart's first leaf in `attrs`), then the agent's events start, then each chart is entered (entry actions top-down, timers scheduled), then `on_startup`. Main's charts start after Main's events, and Main's first state is a `custom` row (Main has no `create` row).
- **A state's row comes when its leaf is entered, before the leaf's `on_enter`**; a state's timeouts and rates are worked out and scheduled after its `on_enter`, so an entry action may set what they read.
- **Settling.** Every action runs in a scope (`agent._scope`); when the outermost one ends, conditions fire round after round in creation order (Main first) until none fires, then the next queued message is delivered (itself an action, followed by conditions again), until no message is left. `Population.add`, `remove`, and the run's start are scopes too, so agents made together at the start are all made before any condition is checked. With no chart and no message, settling does nothing, which is why existing traces are unchanged.
- **Same time.** Each timer has its own callback; a callback fires, of the timers due now, the one with the innermost source, then the one declared first. A transition from an outer state that is still due after an inner one fired (its state was not left) fires after it at the same time.
- **Branches**: the chart's or a composite's `initial` may not be a branch; a transition out of a branch has a condition or `default`, no guard, and is not internal; branch conditions are worked out after the incoming transition's action.
- **Messages**: Main can receive (`send(msg, main)`), so Main's message transitions work. `send` to anything but an agent, Main, or a population is an error, so `population.random()` of an empty population (None) is refused rather than dropped. `on_message(self, msg, sender)` is Python only in this stage; the file gets it with the editor. `send` is now a name Main and agents have, so an element may not take it.
- **Arrival** transitions fire after `on_arrival`, in the same action.
- **Removal** stops the agent's charts without running exit actions (as AnyLogic does); a firing under way stops at its next step.
- **Loops at one time**: conditions past 1000 rounds, as specified. Two more that record no row, so the row limit would never stop them, are errors too: an internal transition whose timeout is 0 (or rate infinite), and more than 1,000,000 message deliveries at one time.
- **The header** lists the charts of the agent types of the model's populations; Main's charts are not in it (their `custom` rows name the chart).
- **Names**: an agent type's params, vars, functions, events, and statecharts share one namespace (they are one class's attributes), so the file reports a clash as a duplicate name; Main's charts share Main's names.
- **An unreachable state is a warning**: a problem may carry `"warning": true`; `build` and experiments skip warnings (`modelfile.errors`). It is only reported on a chart with no error, so one bad `initial` does not bring a list of warnings. Until stage 3 the editor's strip shows it as a problem.
- **The editor sees nothing new yet**: the statechart fields are in `describe()["statecharts"]`, not in `ELEMENTS` (which builds the editor's panels), so the stage 1 editor is unchanged; the browser test that opens every example opens Bass and saves it byte for byte.
- **Stats** count agents per leaf state for populations in the header, from the `create` row's attrs and the `attr` rows. **Experiments** check a `<chart>.<state>.mean` or `.final` name's form when the recipe is read, and the chart and state against the model each case builds.
- **`Population.random`** keeps its list between adds and removes (same draws); Bass draws once per contact. ponytail: a model that adds and draws in turn still rebuilds the list per draw.
- **Bass.** The AnyLogic lab model's numbers differ from the spec's (N 5000, p 0.1, contact rate 1, adoption fraction 0.1, so q 0.1), so they are the acceptance (case A) and the spec's are run as case B (contact rate 1, fraction 0.4). The horizon is 40 days, where both curves have saturated (the lab model runs 100). A contact goes to any person, the sender included. Results: `docs/dogfood/bass.md`.
- **Order of writing**: Bass items 1 and 2 are exact checks in the test suite whose expected values were fixed as formulas in the test before it ran; `docs/dogfood/bass.md` was written after that first run and before any run of the Bass model itself.
- **After review** (PR #25): the 1000 round limit counts condition rounds in a row and starts again before each message delivery, so many messages that each make one condition fire are not a loop; and a statechart's name is its attribute's (`name=` that differs, or one chart under two attribute names, is a TypeError), since rows and lookups go by the name.

## Built: stage 2 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-statecharts-stage2.md`. Replay in `serve/state.py`, `serve/series.py`, `ui/src/replay.ts`, `charts.ts`, `Charts.tsx`, `EntityPanel.tsx`, `floor/scene.ts`, `floor/Floor.tsx`, `floor/shapes.ts`; report in `report.py`; `stats.state_levels`. Every example and dogfood model (both forms) and every validation case on seeds 11, 12, 13 gives the trace it gave on `main` at `98fa68a`, header and rows, except Bass, whose rows are identical and whose header gains `statechart_fills` (below). `vz validate` output is unchanged.

Calls beyond the spec, or where the build differs:

- **Fills travel in the header.** The replay reads only the trace, so a state's fill must be in it: `state()` and `final()` take `fill=`, the file passes its states' `fill`, and the header gains `graph.statechart_fills` (per agent type: its first chart with a fill, and each leaf's fill, a leaf with none taking its nearest ancestor's) only when a state has a fill. This is the one header change: Bass's (both twins, which now give the same fills). No row changes.
- **The shipped Bass keeps no space**, so its rows stay as on `main`; with no space its people have nothing to stand in, and the replay says so (Phase 7's rule) while its stacked chart still shows. The browser test and the screenshots use a copy with 300 people on a grid floor. Giving the shipped Bass a floor would change its rows; that is Harshit's call.
- **State mirrors** gain `charts` (population, chart, leaf, count) and `chart_of` (each agent's leaf per chart) only when the header lists statecharts; a new fixture (a small Bass and cells through a composite and a final state that removes them) pins Python and TypeScript to each other. Main's statecharts are not mirrored: they are `custom` rows, and no view draws them yet.
- **Figures**: a figure of a type with state fills is drawn in its state's fill whatever "colour by" says; a look by type keeps its shapes, and each shape that fills takes the state's fill. The legend lists the states' fills in place of that type's colour.
- **The stacked chart** is one per population and chart in the side column, drawn as running sums filled to zero (uPlot has no stacking), y from zero, states without a fill in a fixed palette, with a small legend; the caption gives each state's count at the playhead.
- **The drawer** shows each chart as a small table: the state at the playhead in its header, and each change up to the playhead; chart names are kept out of the values table, which is left out when an agent has no param or var.
- **The report** draws, per population and chart, stacked bands for replication 0 on one shared timeline (plotly stacks by x, so each state is sampled at every change time), in the states' fills. Composite states are not summed (left open by the spec).

## Built: stage 3 (2026-12-19)

Plan: `docs/superpowers/plans/2026-12-19-statecharts-stage3.md`. Editor in `ui/src/edit/statecharts.ts` (every edit a pure function, and `chartView`, what the canvas draws), `ChartNodes.tsx`, and changes to `Canvas.tsx`, `Editor.tsx`, `Panel.tsx`, `Palette.tsx`, `Tree.tsx`. Every digest but Bass's two is byte-identical to `main` at `099b7ad`, and `vz validate` output is unchanged.

Calls beyond the spec, or where the build differs:

- **Keys are the file's problem paths** (`agents.Person.statecharts.adoption.states.Adopter`, `....transitions.ad`, or `....transitions[3]` for an unnamed one), so the canvas, the tree, the panel, and a click on a problem all name a state or transition the same way.
- **States are top-level nodes, not React Flow sub-flows.** A child is drawn over its parent (z by depth); moving a composite moves its children with it; a state takes as parent the smallest plain state its middle stands in, when it is dropped or moved, and a parent with no initial takes it. A click on a State chip puts the new state under the chart's lowest state; only a drop puts one inside another.
- **The entry point is the chart.** The Statechart chip makes a chart (its entry point and a first state); a composite's initial is chosen in its panel, as there is no entry point inside a composite.
- **Transitions are drawn** from a state's edge to another state (loose connection: any handle to any). A drag from a state to itself, or the Transition chip on a picked state, makes an internal transition, drawn as a loop on its state. Out of a branch, the first transition is the default and each later one a condition put before it. A new transition is a timeout of 1; a new trigger keeps the transition's other keys and starts at a timeout or rate of 1, a condition of `False`, or the message `"go"`.
- **Warnings** (an unreachable state) are listed under Problems with a tag, mark nothing red, and do not disable Run.
- **`on_message`** is in the file (a body with `self`, `msg`, `sender`) and in the agent panel.
- **Bass stands its people on a grid floor** (100 wide, by index): its rows gain each `create` row's `at` and nothing else (the rows with `at` removed hash as before), so `bench/bass.py` gives tables identical to `docs/dogfood/bass.md`.
- **The stage 2 review notes**: `statechart_fills` carries every chart with a fill, as a list per agent type in declaration order (the header is written with sorted keys); the floor legend keys a state by its type; the note on `population.chart` names holds already, since a population name is a Python identifier (a test pins it).
- **Main's statecharts in the replay charts: not done.** It is not cheap: the header would need Main's leaf states, both state mirrors a new part, and a fixture. Main's charts are `custom` rows, readable in the trace.
- **Acceptance item 5**: a browser test builds Bass from an empty model with the editor alone, saves it, runs it on the screen, and gets rows identical to the shipped file's on the same seed (29,988 rows, 2 replications of 40 days). No file is edited by hand. One field takes JSON text: the population's start values, `{"at": {"code": "lambda i: (i % 100 + 0.5, i // 100 + 0.5)"}}`, typed in the population's start values box (the editor's own widget for `init`, as in Phase 7).
- **Found and fixed on the way**: the canvas's selection handler was new on every render, so returning from the floor editor with the floor picked looped until React stopped it; and a pick on an internal transition (on no node or edge) was undone by the canvas at once.
- **Left open**: history states, an entry point inside a composite, a drop that picks its chart by where it lands (it takes the chart of what is picked, else the first), drawing an external self transition (set by unticking internal), Main's statecharts in the replay.
- **After review** (PR #27): the read side takes a stage 2 trace's `statechart_fills` (one object per type) as a list of one; a resize settles parents again (the state, its children, and every state whose middle stands in its old or new box); a composite's initial is a short dashed arrow from a dot by the child's top left corner to its edge, so it never crosses the child's name. Deleting a chart's entry dot deletes the chart, as before; undo brings it back.
