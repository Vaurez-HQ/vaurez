"""Helpers shared by the experiment tests."""
from pathlib import Path

from vz import Model, dist
from vz.blocks import Delay, Sink, Source

ROOT = Path(__file__).parents[2]
CALLS = []  # every (inputs, seed) a factory below was called with


def line(inputs, seed):
    """Source every `gap` (n entities) -> Delay `delay` -> Sink: every number is known."""
    CALLS.append((dict(inputs), seed))
    m = Model(seed=seed)
    src = m.add(Source("src", inputs["gap"], limit=inputs["n"]))
    d = m.add(Delay("d", inputs["delay"]))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    return m


def noisy(inputs, seed):
    """Exponential arrivals and delays: each replication differs."""
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(inputs["gap"])))
    d = m.add(Delay("d", dist.expo(inputs["delay"])))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    return m


def spec(**over):
    """A valid variation recipe for `line`, with the given keys replaced (None removes one)."""
    s = {"vz_experiment": 1, "mode": "variation", "until": 100, "warmup": 0, "seed": 7, "replications": 2,
         "inputs": {"gap": {"default": 1.0}, "n": {"default": 3}, "delay": {"default": 2.5}},
         "metrics": {"done": ["block", "sink", "entries"], "time": ["system", "", "mean_time_in_system"]},
         "grid": {"n": [3, 5], "delay": [2.5, 4.0]}}
    s.update(over)
    return {k: v for k, v in s.items() if v is not None}
