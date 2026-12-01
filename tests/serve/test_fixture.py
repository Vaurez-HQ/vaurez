"""ui/src/__fixtures__/*.json pin Python `apply` for the TypeScript port.

Regenerate with: VZ_WRITE_FIXTURE=1 uv run pytest tests/serve/test_fixture.py
"""
import copy
import json
import os
from pathlib import Path

from vz import Model, dist
from vz.blocks import Delay, Sink, Source
from vz.cli import load_model
from vz.serve.state import Index, apply, new_state

DIR = Path(__file__).parents[2] / "ui/src/__fixtures__"
KINDS = {"create", "enter", "exit", "batch", "unbatch", "destroy", "drop", "block", "unblock",
         "seize", "release", "fail", "repair", "capacity", "var", "gate"}


def _drops():
    m = Model(seed=1)
    s = m.add(Source("a", dist.expo(1.0)))
    d = m.add(Delay("d", dist.expo(3.0), capacity=1, on_full="drop"))
    k = m.add(Sink("k"))
    m.connect(s.out, d.inp)
    m.connect(d.out, k.inp)
    return m.run(until=200).trace


def _build(table, n, every):
    idx = Index(table, 0)
    rows, s, states = idx.rows[:n], new_state(idx.meta), []
    for i, r in enumerate(rows):
        apply(s, r)
        if i % every == every - 1:
            states.append(copy.deepcopy(s))
    assert len(rows) == n
    text = json.dumps({"meta": idx.meta, "rows": rows, "states": states, "every": every},
                      sort_keys=True, allow_nan=False)
    return text, {r[2] for r in rows}


def test_fixtures_match_apply(assembly, clinic):
    inventory = load_model("examples/dogfood/inventory_sS.py").run(until=500, replications=1).trace
    cases = {
        "assembly": (assembly, 5000, 1000),
        "clinic": (clinic, 1200, 400),
        "inventory": (inventory, 1000, 500),
        "drops": (_drops(), 800, 400),
    }
    seen = set()
    for name, (table, n, every) in cases.items():
        text, kinds = _build(table, n, every)
        seen |= kinds
        path = DIR / f"{name}.json"
        if os.environ.get("VZ_WRITE_FIXTURE"):
            DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        assert path.exists() and path.read_text() == text, f"{name} fixture stale: rerun with VZ_WRITE_FIXTURE=1"
    assert KINDS <= seen, f"fixtures miss kinds {KINDS - seen}"
