# Agent layer, stage 3: the editor

Spec: `docs/superpowers/specs/2026-12-19-agent-layer-design.md`, "Design: editor". Recon: the AnyLogic UI recon of 2026-12-19. The bar: near to AnyLogic's layout.

## Shape

- **Left dock**, two tabs. *Model*: a tree, Main first, then each agent type; inside, one group per kind with members (Blocks, Pools, Populations, Parameters, Variables, Functions, Events, Space); a click selects the element and shows its tab; right click: rename, duplicate, delete. *Palette*: sections Process (every block and Pool), Agent (Parameter, Variable, Function, Event, Population, Agent type), Space (Point, Area, Line, Spot, Path, Wall, Scale), Presentation (Rect, Oval, Text, Stroke, Chart, Image); search stays. On an agent type's tab only the Agent section's elements of an agent type apply; the rest are shown disabled.
- **Centre**: one tab per agent type, Main first. Main's canvas is today's React Flow canvas holding blocks, pools, and connections, plus params, vars, functions, events, and populations as small labelled nodes, plus the floor as one node drawn at `space.scale` from `space.origin`. An agent type's canvas holds its params, vars, functions, and events. The `Logic | Floor` switch is gone.
- **The floor**: drawn on Main's canvas, in the same pan and zoom. Dragging it sets `space.origin`. Its markup and shapes are edited in the floor editor, which opens in place of the canvas from the floor node, the Space and Presentation palette sections, or the tree's Space row, and closes back to the canvas. A file with no `origin` gets its floor placed right of its flowchart on the screen, and nothing is written for it until the user moves it. ponytail: markup is not drawn by hand on the React Flow canvas itself; the floor editor stays one focused mode, which is what the spec's call (keep the flowchart library) costs.
- **Right**: properties in sections (`<details>`) that remember open or closed per section name; the header reads `name - Kind`. Blocks: General (id and own fields), Advanced (the fields every block has). Elements: General, Trigger, Action, Advanced, from the catalog's `ELEMENTS`. Nothing selected: the agent type's own properties (an agent type: name and its three actions; Main: today's Model panel: name, seed, Run, entity types, Code, Notes).
- **Bottom dock**: Problems (today's strip, as a tab) and Console (the last run: going, done, or failed with its message and problems, and the failing element as a link).
- **Edits** are pure functions on the document (`ui/src/edit/elements.ts`), so undo, drafts, auto save, and the check work as for blocks. Elements without `x`, `y` are placed on the screen only; nothing is written until one is moved.
- **Unchanged means unwritten**: Save with no edit since the last save or load writes nothing, so every existing file stays byte-identical when opened, clicked through, and saved.

## Tasks (test first, one commit each)

1. This plan; the stage 2 merge in `BUILD-LOG.md`.
2. `elements.ts`: add, set, rename, duplicate, remove, and move elements of Main and of agent types, and agent types themselves; Save does nothing when nothing changed.
3. Left dock: the Model tree and the Palette in sections.
4. Centre: tabs per agent type; element nodes; the floor node on Main's canvas; the floor editor in place of the switch.
5. Right: properties in sections for blocks, pools, elements, agent types, and Main.
6. Bottom dock: Problems and Console.
7. Browser tests: existing floor tests moved off the switch; every example opens, is clicked through, saves, and stays byte-identical; add a parameter, a function, and a population from the palette; select from the tree; a floor model shows blocks and floor on one canvas; Kanjurmarg built from an empty model and run, its numbers equal to the shipped file's on the same seed; four screenshots.
8. Identity, suites, `vz validate`, build; "Built: stage 3" in the spec; `BUILD-LOG.md`.

## As built

Tasks 3 and 4 went in one commit (both rework how the editor adds and selects), and 5 and 6 in one (the panel and the dock share the editor's layout change). Decisions and what is left open: the spec's "Built: stage 3".
