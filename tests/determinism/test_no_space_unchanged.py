"""Models with no space keep the trace file they had before the space work (2D stage 1): the
header (without the vz version) and every row. The digests were taken before that work began."""
import hashlib
import runpy
from pathlib import Path

import pytest

from vz.core import trace

ROOT = Path(__file__).parents[2]


def digest(stem, until) -> str:
    result = runpy.run_path(str(ROOT / f"{stem}.py"))["model"].run(until=until, replications=2)
    head = {k: v for k, v in result.meta.items() if k != "version"}
    h = hashlib.sha256(trace.dumps(head).encode())
    for row in trace.rows(result.trace):
        h.update(repr(row).encode())
    return h.hexdigest()


PINNED = {
    ("examples/mm1", 500): "b8d90956b0f44bc14922b80fb62da14314b92a6a70185e2a5ad614b3a0c4c185",
    ("examples/assembly", 2000): "f8b6ae5aff10c33afbb361c708eec49547c5f67378f3d037a77fa5f535ac46ef",
    ("examples/clinic", 2000): "177794c7d26c4f401d15b1102bcd4dfe7236fbd5d1a4ee3daf1a5711cc94819f",
    ("examples/dogfood/factory_line", 3000): "f29d248984cd723a629f4efd3e750415481f45861ea0744998f0d94e2243d273",
    ("examples/dogfood/hospital_ed", 3000): "e4a2d804f02cec260504a6c3e79f57989a203602d34582b83c88cbd2cc7e9744",
    ("examples/dogfood/call_center", 3000): "46f7606b83a7f31f7903d27d5350896f78e6ba5ac7191b0b13d7783b594cb7e7",
    ("examples/dogfood/inventory_sS", 500): "4eb6972a728742262a20f6781c7a2e0c6383d8bc1851caf2febf1b4b2147bae0",
    ("examples/dogfood/warehouse", 3000): "48af1da9b64ece0e43982decc172462719100d344a79f16cc8a6822b348a8f06",
}


@pytest.mark.parametrize("stem,until,want", [(s, u, d) for (s, u), d in PINNED.items()], ids=lambda v: str(v).split("/")[-1][:16])
def test_models_without_a_space_keep_their_trace(stem, until, want):
    assert digest(stem, until) == want
