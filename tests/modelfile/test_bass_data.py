"""Bass's Output and chart (charts and data acceptance item 3): the half adoption time is the time
of the N/2th adoption in the rows, exactly; the file draws a Time Stack Chart of both states."""
import json
import runpy

from mf import ROOT
from vz.core.trace import rows
from vz.modelfile import problems, read
from vz.stats import per_rep


def test_the_output_is_the_time_of_the_half_adoption():
    m = runpy.run_path(str(ROOT / "examples/dogfood/bass.py"))["make"](n=200, seed=2)
    table = m.run(until=40, replications=2).trace
    for rep, got in enumerate(per_rep(table)):
        adopted = sorted(r[2] for r in rows(table) if r[0] == rep and r[3] == "attr"
                         and json.loads(r[9]).get("adoption") == "Adopter")
        out = [json.loads(r[9]) for r in rows(table) if r[0] == rep and r[3] == "custom" and r[9] and
               json.loads(r[9]).get("data") == "half_adoption"]
        assert out == [{"data": "half_adoption", "v": adopted[99]}]
        assert got[("data", "half_adoption", "value")] == adopted[99]


def test_the_file_has_a_time_stack_chart_of_both_states():
    doc = read(ROOT / "examples/dogfood/bass.vz.json")
    assert problems(doc) == []
    assert [(c["kind"], [s["source"] for s in c["series"]]) for c in doc["charts"]] == [
        ("time_stack", [["population", "people", "adoption.Potential"], ["population", "people", "adoption.Adopter"]])]
