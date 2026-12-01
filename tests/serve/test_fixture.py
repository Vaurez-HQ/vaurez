"""ui/src/__fixtures__/assembly.json pins Python `apply` for the TypeScript port.

Regenerate with: VZ_WRITE_FIXTURE=1 uv run pytest tests/serve/test_fixture.py
"""
import copy
import json
import os
from pathlib import Path

from vz.serve.state import Index, apply, new_state

PATH = Path(__file__).parents[2] / "ui/src/__fixtures__/assembly.json"


def _build(table):
    idx = Index(table, 0)
    rows, s, states = idx.rows[:5000], new_state(idx.meta), []
    for i, r in enumerate(rows):
        apply(s, r)
        if i % 1000 == 999:
            states.append(copy.deepcopy(s))
    return json.dumps({"meta": idx.meta, "rows": rows, "states": states}, sort_keys=True, allow_nan=False)


def test_fixture_matches_apply(assembly):
    text = _build(assembly)
    if os.environ.get("VZ_WRITE_FIXTURE"):
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(text)
    assert PATH.exists() and PATH.read_text() == text, "fixture stale: rerun with VZ_WRITE_FIXTURE=1"
