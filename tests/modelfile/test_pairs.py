"""The proof: every example model, written as a file, gives the same trace rows as its .py version."""
import runpy
import pytest
from mf import ROOT, rows
from vz.modelfile import load

PAIRS = [("examples/mm1", 500), ("examples/assembly", 2000), ("examples/clinic", 2000),
         ("examples/dogfood/factory_line", 3000), ("examples/dogfood/hospital_ed", 3000),
         ("examples/dogfood/call_center", 3000), ("examples/dogfood/inventory_sS", 500),
         ("examples/dogfood/warehouse", 3000), ("examples/dogfood/hospital_floor", 3000), ("examples/dogfood/kanjurmarg", 60),
         ("examples/dogfood/bass", 8)]


@pytest.mark.parametrize("stem,until", PAIRS, ids=lambda v: str(v).split("/")[-1])
def test_file_gives_the_same_rows_as_python(stem, until):
    py = runpy.run_path(str(ROOT / f"{stem}.py"))["model"]
    assert rows(load(ROOT / f"{stem}.vz.json"), until) == rows(py, until)


def test_every_python_example_has_a_file():
    stems = {p.with_suffix("") for d in ("examples", "examples/dogfood") for p in (ROOT / d).glob("*.py")}
    assert stems == {ROOT / s for s, _ in PAIRS}
