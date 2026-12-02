"""Helpers shared by the model file tests."""
import copy, json
from pathlib import Path

ROOT = Path(__file__).parents[2]
_MM1 = json.loads((ROOT / "examples/mm1.vz.json").read_text())


def rows(model, until, reps=2):
    return model.run(until=until, replications=reps).trace.to_pylist()


def mm1(**top):
    """A fresh copy of the MM1 document with the given top-level keys set."""
    return {**copy.deepcopy(_MM1), **top}
