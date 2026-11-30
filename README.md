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
pip install .           # runtime: simpy, pyarrow, rich
pip install ".[report]" # adds plotly for `vz report`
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
vz trace trace.parquet --entity 42            # follow one entity through batches and clones
vz trace trace.parquet --kind drop --summary  # filter by rep, block, kind, time; counts per kind and block
vz report trace.parquet                       # one offline HTML file with charts, from the trace alone
vz validate                                   # analytical cases on 3 fixed seeds: PASS, NOISE, or FAIL
vz validate --case md1 --deep --seeds 5       # longer runs to chase a small bias
```

`examples/` has an M/M/1, a clinic (priorities, shifts, breakdowns), and an assembly line (batching,
fork and join, gates).

## How correctness is checked

- Trace invariants on every run in the test suite (conservation, capacity, ordering, resources).
- Analytical cases in `vz.validation` (M/M/1, M/M/c, M/M/c/K, M/D/1, Jackson, priority queues,
  impatience, balking, failures), shared by `vz validate` and the tests.
- A Ciw oracle on networks without closed forms (blocking, feedback, preemption, reneging, baulking).
- Golden traces, byte-identical determinism, and hypothesis tests over random model graphs.

Design and decisions: [docs/superpowers/specs/2026-11-30-vz-core-design.md](docs/superpowers/specs/2026-11-30-vz-core-design.md).
