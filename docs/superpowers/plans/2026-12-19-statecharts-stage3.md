# Statecharts stage 3: the editor, and acceptance item 5

Spec: `docs/superpowers/specs/2026-12-19-statecharts-design.md` ("Design: editor", acceptance item 5). Base: `main` at `099b7ad` (stage 2 merged). One worker, inline, test first, one commit per task.

Baseline: the 73 digests of stage 2 (every example and dogfood model in both forms, Bass, every validation case on seeds 11, 12, 13) and the `vz validate` output, on `099b7ad`. At the end every digest but Bass's two is byte-identical; Bass's rows change by the floor only (task 4).

## Tasks

1. **Plan and log.** This plan; the PR #26 merge in the build log.
2. **Stage 2 review notes.** `statechart_fills` carries every chart with a fill (the replay still colours figures by the first); the floor legend keys a state by its agent type too; and the note on splitting `population.chart` on the first dot, answered with a test that a population name is a Python identifier.
3. **`on_message` in the file.** An agent type's `on_message` body (with `msg` and `sender`), checked and built; the editor's agent panel edits it.
4. **Bass on a grid floor.** Both twins put the N people on a grid (by index, no random draw), so adoption is drawn from the same numbers; `bench/bass.py` rerun, `bass.md` updated.
5. **Edits** (`ui/src/edit/statecharts.ts`): every statechart edit as a pure function on the document: add a chart, a state, a branch, a final state, a transition; set and rename (names follow in transitions, parents, and initials); remove; change a trigger; set a state's parent by where it is dropped; move a composite with its children; selection keys that are the file's problem paths.
6. **Palette and tree.** A Statechart section (Statechart, State, Transition, Branch, Final state), on Main's canvas and an agent type's; the tree lists each owner's statecharts with their states and transitions.
7. **Canvas.** States as resizable rounded nodes (children inside their parent), an entry point arrow to the initial state, branch diamonds, final ringed dots; transitions as edges with a trigger icon at the start; an internal transition as a loop inside its state; drawing an edge between states makes a transition.
8. **Properties.** Statechart, State, Transition, Branch, and Final state panels in folding sections, with the `name - Kind` header.
9. **Problems.** A click on a statechart problem selects the state or transition.
10. **Browser tests.** Acceptance item 5: Bass built from an empty model in the editor alone, saved, run, equal rows to the shipped file; every example opens and saves byte for byte; the four screenshots.
11. **Close.** Digests, full suite, `vz validate`, UI unit and browser tests, UI build; "Built: stage 3"; build log; one pull request, not merged.
