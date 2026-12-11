# vz

An open discrete-event simulation platform on SimPy. Phase 1 is the headless core: a domain-neutral
block library (Source, Queue, Delay, Service, Seize/Release, SelectOutput, Batch/Unbatch,
Split/Combine, Hold, Wait, Custom), resource pools with schedules, preemption, and failures, and a
trace that records every event. Stats, reports, and validation all derive from the trace.

Every policy takes a built-in name or a Python callable, and every block can be subclassed. All
movement goes through ports and the trace, so user code is observed and invariant-checked like
built-in blocks.

## Install

```sh
uv sync                 # development (includes plotly, ciw, hypothesis)
npm --prefix ui ci && npm --prefix ui run build   # replay UI (needs Node); build it BEFORE pip install, or the wheel has no UI
pip install .           # runtime: simpy, pyarrow, rich
pip install ".[report]" # adds plotly for `vz report`
pip install ".[serve]"  # adds fastapi and uvicorn for `vz serve`
```

## Use

```python
from vz import Model, dist
from vz.blocks import Queue, Service, Sink, Source
from vz.resources import ResourcePool

model = Model(seed=1)
docs = model.add(ResourcePool("doctors", 2))
src = model.add(Source("arrivals", dist.expo(2.0)))
svc = model.add(Service("treat", docs, dist.tri(1, 2, 4)))
sink = model.add(Sink("home"))
model.connect(src.out, svc.inp)
model.connect(svc.out, sink.inp)
```

```sh
vz run model.py --until 1000 --reps 10 --warmup 100 --out trace.parquet   # summary tables; .jsonl also works
vz run model.py --by acuity --period 1440 --bin 60 --sl 0.33   # per attribute and per hour of day
vz trace trace.parquet --entity 42            # follow one entity through batches and clones
vz trace trace.parquet --entity 42 --journey  # one row per block visit: in, out, waited, outcome
vz trace trace.parquet --kind drop --summary  # filter by rep, block, kind, time; counts per kind and block
vz report trace.parquet                       # one offline HTML file with charts, from the trace alone
vz report trace.parquet --period 1440 --bin 60  # charts folded onto one day
vz serve trace.parquet                        # replay UI at http://127.0.0.1:8765: flowchart, moving dots, charts (--open, --port)
vz validate                                   # analytical cases on 3 fixed seeds: PASS, NOISE, or FAIL
vz validate --case md1 --deep --seeds 5       # longer runs to chase a small bias
```

**Buffers in front of a Service.** Entities waiting for units stay inside the Service, which has
unlimited capacity by default. So a finite `Queue` in front of it never fills, and nothing upstream
ever blocks. Give the Service `capacity=1` (one in service at a time) to make the buffer real.

**Release everything now.** A Hold opened and closed at the same instant lets only one entity
through, because blocks offer one entity at a time. To let a whole group go at once (a truck
departs), keep them in a `Wait` and call `free_all()`.

**Rules for user code.**
- A seed gives a byte-identical trace. Keep it that way in callbacks: iterate lists, dicts, or
  `sorted(a_set)`, never a set of strings (its order changes with `PYTHONHASHSEED`).
- Read `block.contents`, never change it; move entities with `send` and `remove()`, which may be
  called from any hook.
- `accept` is re-checked when the block frees space and at `model.signal()`.
- Traced attributes, `emit` data, and vars must be strict JSON: numbers, strings, bools, None, lists,
  and dicts, with no NaN or infinity.
- Sampled times must be numbers >= 0 (`math.inf` means never). A run fails after 1,000,000 trace
  rows at one instant (a loop where nothing takes time), and warns when it ends in a deadlock.

`examples/` has an M/M/1, a clinic (priorities, shifts, breakdowns), and an assembly line (batching,
fork and join, gates). `examples/dogfood/` has six larger models, each with its problem statement
and the expected numbers written before it was run: a factory line, a hospital emergency department,
a call center, a warehouse, an (s, S) inventory, and the emergency department again on a floor.

### A floor, and walks that take time

A model may have a space: places, the paths between them, and walls. Blocks and pools sit at places,
and a `Move` block walks an entity to one. The walk takes its length over the walker's speed.

```python
from vz.blocks import Move
from vz.space import Space

sp = m.space = Space(speed=1.4, unit="m")          # the default walking speed
door = sp.point("door", 2, 20)
line = sp.line("desk_line", [(12, 20), (12, 30)])  # a queue line; its first point is the head
beds = sp.area("beds", 30, 8, 14, 10, spots=[(32, 10), (36, 10)])
sp.path(door, line)
sp.path(line, beds, points=[(22, 24)])             # a bend on the way

src  = m.add(Source("arrivals", dist.expo(10), place=door))
walk = m.add(Move("to_desk"))                      # to: the place of the next block
desk = m.add(Queue("desk", place=line))
```

`Move(id, to=None, *, speed=None, via="paths")`: `to` is a place or `callable(entity[, rng])`;
`speed` is a number, a distribution, or `callable(entity, t[, rng])`; `via="straight"` ignores the
paths. `capacity=5` makes it a corridor for five. Each walk is one `move` row in the trace, with
its route, length, and time; `vz run` shows the mean distance per Move. A model with no space runs
exactly as before. Try `uv run vz run examples/dogfood/hospital_floor.py --until 4000`. Replay such a run
(`vz serve`, or Run in `vz edit`) and it plays on its floor: figures walk their routes, stand in
lines and on spots, and each resource unit stands in its room or beside whoever holds it. A
`Floor | Flow` switch keeps the flowchart one click away. The floor can carry a drawing of your own: shapes (`rect`, `oval`, `line`, `text`, `chart`, groups),
a look per entity type and pool, and a style per place. Any property may be JavaScript, worked out
in the page on every frame of the replay, and a click can act on the replay:

```python
from vz.space import js, oval, rect, text

floor.draw(rect(js("37.6 + 5 * (i % 4)"), 25.2, 2.8, 1.6, repeat=4, fill="#dfe6f1"),
           text(46, 37.5, js("'beds ' + s.pool('beds').busy + ' of ' + s.pool('beds').capacity")))
floor.look(entity="Patient", face=True, on_click="view.open(e)",
           shapes=[oval(0, 0, 0.42, 0.78, fill=js("s.t - e.since > 30 ? 'crimson' : 'teal'"))])
```

The model's logic stays Python; only the drawing is JavaScript, and it changes no number of the
run. The page asks before it runs a file's JavaScript.

None of this needs code: in `vz edit`, the Edit tab's `Logic | Floor` switch opens the floor editor.
Draw points, areas, lines, spots, paths, and walls; put blocks and pools on places; draw shapes and
looks, with a `js` switch on every property; set a plan as the background picture and scale it from
two points. Then Run plays the model on the floor you drew, and the report gains a Walking section:
how far and how fast each Move walked, the routes taken, and the distance per entity
([spec](docs/superpowers/specs/2026-12-06-2d-animation-design.md)).

![Replay UI: hospital ED at t = 4000](docs/replay/flow.png)

## Model files

A model can also live in one JSON file, `name.vz.json`. It loads into the same `Model` the Python
API builds and gives the same trace rows on the same seed. This is `examples/mm1.vz.json`:

```json
{
  "vz_model": 1,
  "name": "mm1",
  "seed": 1,
  "blocks": [
    {"id": "arrivals", "type": "Source", "interarrival": {"dist": "expo", "args": [2.0]}},
    {"id": "queue", "type": "Queue"},
    {"id": "server", "type": "Delay", "delay": {"dist": "expo", "args": [1.0]}, "capacity": 1},
    {"id": "done", "type": "Sink"}
  ],
  "connections": [
    {"from": "arrivals", "out": "out", "to": "queue", "in": "inp"},
    {"from": "queue", "out": "out", "to": "server", "in": "inp"},
    {"from": "server", "out": "out", "to": "done", "in": "inp"}
  ]
}
```

```sh
vz run examples/mm1.vz.json   # flags work as for a .py model and win over the file's "run" defaults
```

Logic is Python text: a top-level `"code"` string for constants, helpers, and Custom generators,
and `{"code": "<expression>"}` in any field. Opening a file runs its code, as `vz run model.py`
does. Every example and dogfood model has a `.vz.json` twin. Format and rules:
[docs/superpowers/specs/2026-12-02-model-file-design.md](docs/superpowers/specs/2026-12-02-model-file-design.md).

## Editing a model on screen

```sh
npm --prefix ui ci && npm --prefix ui run build
uv run vz edit --open                     # this folder: a start screen with its models, New, and Recent
uv run vz edit my_model.vz.json --open    # straight into one file (made on the first save if it is not there)
```

The editor works inside one folder (where it was started, or the file's own) and touches only the `.vz.json` files in it. **File** has New, Open, Save, Save as, Rename, and the downloads of the last run's trace and report. **Auto save** is a toggle. Unsaved edits are kept as a draft in the browser and offered back after a crash or a closed tab, and a file changed on disk by something else is never overwritten without asking. Right-click a block, a connection, or the canvas for a menu; press `?` for the shortcuts.

A palette of blocks and pools, a canvas, and a settings panel for whatever is selected. **Run** runs the model on the screen in its own process (with progress and Cancel), then opens the **Replay** tab on that run; **Results** shows the report (`pip install "vz[report]"`) and a link to download the trace. Problems show while you edit: a missing setting, a port with nothing connected, a Python syntax error. The editor's own process never runs the code in the file. Pressing Run does, in a child process, and asks first when the model holds Python. Design: `docs/superpowers/specs/2026-12-02-editor-design.md`, `docs/superpowers/specs/2026-12-02-run-and-results-design.md`, `docs/superpowers/specs/2026-12-02-editor-basics-design.md`. Browser tests: `npm --prefix ui run e2e` (after the UI build).

## Experiments

One recipe runs a model many times and keeps what each run was given and what it gave. Three modes, one runner:

- **Parameter Variation** (`"mode": "variation"`): every combination of the lists in `grid`.
- **Monte Carlo** (`"mode": "monte_carlo"`): the baseline many times, or with `sampling`, one case per draw of the uncertain inputs.
- **Sensitivity Analysis** (`"mode": "sensitivity"`): the baseline, then one input at a time over its list in `axes`.

```sh
vz experiment examples/dogfood/hospital_floor_variation.vzexp.json --out hospital-variation   # add --keep-traces for each case's trace
```

This is that recipe. `model` is a `.vz.json` path beside it; an input is a name for one number or flag the model file already holds (a block or pool setting, then field names and array offsets; or the space's `speed`, `width`, or `height`); a metric is a key of `vz.stats.per_rep`: `["system", "", name]`, `["block", id, name]`, or `["pool", id, name]`.

```json
{
  "vz_experiment": 1,
  "model": "hospital_floor.vz.json",
  "mode": "variation",
  "until": 43200,
  "warmup": 2880,
  "seed": 202,
  "replications": 5,
  "inputs": {
    "night_doctors": {"kind": "pool", "id": "doctors", "path": ["schedule", 0, 1]}
  },
  "metrics": {
    "discharged": ["block", "discharged", "entries"],
    "left_without_being_seen": ["block", "lwbs", "entries"],
    "bed_wait": ["block", "get_bed", "mean_wait"],
    "doctor_utilization": ["pool", "doctors", "utilization"]
  },
  "grid": {"night_doctors": [2, 3, 4, 5, 6]}
}
```

The value in the file is an input's default; `"baseline": {"night_doctors": 4}` overrides it. Monte Carlo with sampled inputs takes `"sampling": {"draws": 8, "inputs": {"arrival_interval": {"dist": "tri", "args": [8, 10, 12]}}}` (`uniform`, `tri`, or `{"choices": [2, 3, 4]}`); sensitivity takes `"axes": {"night_doctors": [2, 3, 4, 5, 6], "beds": [6, 8, 10]}`. The four hospital recipes are in `examples/dogfood/`.

The output directory must be new or empty. It gets:

| file | what |
|---|---|
| `results.json` | everything: the recipe, the model file's SHA-256, each case's inputs, seed, replications, and summary (count, mean, 95% interval), and per mode the summary rows or the distributions. Written last, so its presence means the experiment finished. |
| `replications.csv` | one row per case and replication: `case`, `rep`, `seed`, `inputs` (JSON), and a `metric.<name>` column per metric |
| `summary.csv` | one row per case shown and metric: `n`, `mean`, `half`, `lo`, `hi`; for sensitivity also `axis`, `value`, and `delta` (the mean less the baseline's) |
| `traces/case-NNNN.parquet` | with `--keep-traces`: the ordinary trace of each case, for `vz trace`, `vz report`, and `vz serve` |

Every case of a variation or a sensitivity runs on the experiment's seed, so replication `k` of one case is seeded like replication `k` of another. A sampled draw has its own model seed, saved with its inputs: build the model with both and you get that case's trace again. A value the model would refuse stops the experiment before anything runs when the file's own check can see it, and otherwise at its case, named with its inputs; a failed experiment leaves no files.

From Python, the same recipe (without `model`) and either a model file or a factory that returns a fresh model for each case:

```python
from vz import Model
from vz.blocks import Delay, Sink, Source
from vz.experiments import run_experiment

def make_model(inputs, seed):  # the whole input map, read-only, and the seed the model must carry
    m = Model(seed=seed)
    src = m.add(Source("src", inputs["gap"]))
    d = m.add(Delay("d", inputs["delay"], capacity=1))
    done = m.add(Sink("done"))
    m.connect(src.out, d.inp)
    m.connect(d.out, done.inp)
    return m

result = run_experiment(make_model, {
    "vz_experiment": 1, "mode": "sensitivity", "until": 1000, "seed": 7, "replications": 5,
    "inputs": {"gap": {"default": 2.0}, "delay": {"default": 1.5}},
    "metrics": {"done": ["block", "done", "entries"], "time": ["system", "", "mean_time_in_system"]},
    "axes": {"gap": [1.8, 2.0, 2.5], "delay": [1.0, 1.5]},
})
for row in result.summary:  # also result.cases, result.replications, result.distributions, result.data
    print(row["axis"], row["value"], row["metric"], row["mean"], row["delta"])
```

`run_experiment(path_or_factory, spec, out=None, keep_traces=False)` gives the records `results.json` holds. Design: [docs/superpowers/specs/2026-12-11-experiments-design.md](docs/superpowers/specs/2026-12-11-experiments-design.md). The hospital results: [docs/dogfood/hospital_floor-experiments.md](docs/dogfood/hospital_floor-experiments.md). An Experiments tab in the editor is later work.

## How correctness is checked

- Trace invariants on every run in the test suite (conservation, capacity, ordering, resources).
- Analytical cases in `vz.validation` (M/M/1, M/M/c, M/M/c/K, M/D/1, Jackson, priority queues,
  impatience, balking, failures), shared by `vz validate` and the tests.
- A Ciw oracle on networks without closed forms (blocking, feedback, preemption, reneging, baulking).
- Golden traces, byte-identical determinism, and hypothesis tests over random model graphs.

Design and decisions: [docs/superpowers/specs/2026-11-30-vz-core-design.md](docs/superpowers/specs/2026-11-30-vz-core-design.md).
