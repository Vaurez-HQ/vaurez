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


def clinic(**top):
    """A model document with a scheduled pool: arrivals -> Service on `staff` -> Sink."""
    return {"vz_model": 1, "name": "clinic", "seed": 5,
            "pools": [{"id": "staff", "schedule": [[0, 1], [100, 2]], "period": 200},
                      {"id": "rooms", "capacity": 3}],
            "blocks": [{"id": "arrivals", "type": "Source", "interarrival": {"dist": "expo", "args": [2.0]},
                        "entity": {"code": "Entity"}},
                       {"id": "visit", "type": "Service", "resources": {"staff": 1, "rooms": 1},
                        "delay": {"dist": "tri", "args": [0.5, 1.0, 3.0]}, "capacity": 4, "preempt": False},
                       {"id": "done", "type": "Sink"}],
            "connections": [{"from": "arrivals", "out": "out", "to": "visit", "in": "inp"},
                            {"from": "visit", "out": "out", "to": "done", "in": "inp"}], **top}


CLINIC_INPUTS = {"early_staff": {"kind": "pool", "id": "staff", "path": ["schedule", 0, 1]},
                 "rooms": {"kind": "pool", "id": "rooms", "path": ["capacity"]},
                 "visit_mode": {"kind": "block", "id": "visit", "path": ["delay", "args", 1]},
                 "gap": {"kind": "block", "id": "arrivals", "path": ["interarrival", "args", 0]},
                 "preempt": {"kind": "block", "id": "visit", "path": ["preempt"]}}


def clinic_spec(**over):
    s = {"vz_experiment": 1, "mode": "variation", "until": 400, "warmup": 50, "seed": 9, "replications": 2,
         "inputs": CLINIC_INPUTS,
         "metrics": {"done": ["block", "done", "entries"], "wait": ["block", "visit", "mean_wait"],
                     "staff_busy": ["pool", "staff", "utilization"]},
         "grid": {"early_staff": [1, 2], "rooms": [1, 3]}}
    s.update(over)
    return {k: v for k, v in s.items() if v is not None}
