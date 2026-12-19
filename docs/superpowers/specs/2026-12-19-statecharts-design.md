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
