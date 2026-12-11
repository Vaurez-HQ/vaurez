# vz status

vz is a discrete-event simulator for queues, resources, and flows: clinics, emergency departments, factories, service desks. You can build a model in Python or draw it in a visual editor, run it, watch it replay on a flowchart or a 2D floor plan, and get a report. Every run records a full trace of what happened, and the same seed always gives exactly the same trace.

## What it can do today

**Build models**
- Write a model in Python, or draw it in the visual editor. Both produce the same model, saved as a plain JSON file you can version and share.
- Use a ready block library: sources, sinks, delays, queues, routing, seize and release, services, batching and unbatching, split and combine, hold and wait, and custom blocks for your own logic.
- Model staff and equipment as resource pools, with shift schedules, breakdowns, priorities, and preemption.
- Draw arrival and service times from standard distributions, including arrival rates that change over the day.

**Edit visually**
- Drag blocks from a searchable palette, connect them, and set every option in a generated settings panel.
- Preview a distribution before you run.
- Problems are flagged as you edit, before anything runs.
- Undo and redo, copy and paste, auto save, drafts, and a warning when the file changed elsewhere.

**Model physical space**
- Lay out a floor: rooms, points, corridors, walls, and a background floor plan drawn to scale.
- Place blocks and resources at locations. Walking between locations takes real simulated time along the shortest path, so layout affects your results.
- Dress the floor with shapes, text, images, and live charts. Give each kind of entity and resource its own look. Any visual property can follow the state of the run.

**Run and watch**
- Run with many replications from the editor, with progress and cancel. A failing model tells you which block failed and why.
- Replay a finished run on the flowchart or on the floor plan: play, pause, change speed (up to the whole run in a minute), and scrub backward.
- Click any entity to follow its full journey. Hover a location to see what is there.

**Run experiments**
- Parameter Variation: run every combination of the values you list for your inputs.
- Monte Carlo: run the same inputs many times, or draw uncertain inputs from a distribution, and see the spread of outcomes.
- Sensitivity Analysis: move one input at a time and see how far each result moves from the baseline.
- Every run keeps its inputs and its seed, so any single result can be rerun and checked. From the command line or Python; not yet in the editor.

**Get results**
- An HTML report with waiting times, queue lengths, utilization, throughput, and charts per block, resource, and variable.
- Walking results: distance and time walked per walking step, per route, and per entity, so you can compare layouts on numbers rather than by eye.
- Command line tools to run models, inspect traces, and produce reports, for scripting and batch work.

## How the engine works

**Simulation in Python.** The engine is written in Python on top of SimPy, a proven discrete-event library. A model is an ordinary Python object: blocks connected by ports, plus resource pools. Models drawn in the editor are saved as JSON and built into exactly the same Python model, so the editor and the code never drift apart.

**One controlled path for every event.** Entities move between blocks only through a port handshake: one block offers, the next accepts. Every seize, release, and preemption of a resource goes through one dispatcher. Since there is no other way to move an entity or take a resource, custom user logic is recorded and checked exactly like the built-in blocks.

**The trace is the source of truth.** Each of those events is written as a row in a trace: what happened, to which entity, at which block, at what time. Walking is recorded the same way, with the route taken. Statistics, the report, the replay, and the floor animation are all computed from the trace, never from a separate copy of the state. So what you see on screen always matches the numbers in the report.

**Checked on every run.** Consistency rules (no entity in two places, no resource over capacity, time never moving backward, every walk matching its path) are checked against the trace each time a model runs, not only in tests.

**Reproducible by design.** Each replication gets its own seeded random number generator, which user code can use as well. The same model and seed give a byte-identical trace, so any result can be rerun and audited.

**Replay, not live drawing.** A run finishes first, and then the replay rebuilds the state of the system at any moment from the trace. Periodic snapshots and loading around the playhead keep long runs smooth and let you scrub backward as easily as forward. Because the animation only reads the recorded trace, changing how something looks never requires a rerun.

**Local and isolated.** The editor and replay are a web interface served by a local Python backend; nothing leaves your machine. Each run happens in its own process, so a model that fails or hangs can be cancelled without taking down the editor. Visual expressions on the floor run in the page, over the replayed state, and only after you approve them for that file.

## How it is tested

- **Against theory.** Built-in validation cases compare results with known analytical answers for classic queueing systems, including walking models. They pass on several fixed seeds at 99% confidence.
- **Against another simulator.** Results are checked against Ciw, an independent queueing library.
- **On random models.** Property-based testing generates thousands of random models and checks every trace for consistency: no entity in two places, no resource over capacity, no time running backward.
- **For determinism.** The same seed gives a byte-identical trace, on every run.
- **On realistic models.** Six end-to-end models, including a hospital emergency department and a hospital floor with walking, had their expected numbers written down before they first ran.
- **Under attack.** A dedicated round of adversarial tests feeds the engine bad input, edge cases, and hostile models. Bad input gives a clear error naming the block; it never gives a silent wrong answer or a hang.
- **In the browser.** The editor and replay have their own unit tests and a browser test suite that builds a model, saves it, runs it, and replays it.

Over 1,350 engine tests and over 100 interface tests run on every change.

## What's next

Next, resources will walk too: a nurse going to a patient or a forklift crossing the floor, with crowding and limited corridor capacity, so busy floors slow down the way real ones do. Live mode will let you change parameters while a model runs and use sliders and buttons on the canvas to try scenarios interactively. Further out are conveyors, buildings with several floors, a 3D view of the same layout, a desktop app, and ready-made libraries for specific industries.
