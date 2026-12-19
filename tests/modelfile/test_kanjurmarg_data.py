"""Kanjurmarg's data elements (charts and data acceptance item 2): two Histogram Data fed by the
minute tick with each FOB's utilization hold 59 values a replication (minutes 1 to 59), whose mean is
the mean of the recorded fob2_util and fob3_util var values."""
import json
import statistics as st

import pytest

from mf import ROOT
from vz.core.trace import rows
from vz.modelfile import load, problems, read
from vz.stats import per_rep


def test_each_histogram_holds_the_minutes_utilizations():
    table = load(ROOT / "examples/dogfood/kanjurmarg.vz.json").run(until=60, replications=3).trace
    for rep, got in enumerate(per_rep(table)):
        for fob in ("fob2", "fob3"):
            ticks = [json.loads(r[9])["value"] for r in rows(table)
                     if r[0] == rep and r[3] == "var" and r[2] > 0 and json.loads(r[9])["name"] == f"{fob}_util"]
            held = [json.loads(r[9])["v"] for r in rows(table) if r[0] == rep and r[3] == "custom"
                    and json.loads(r[9]).get("data") == f"{fob}_util_hist"]
            assert len(ticks) == 59 and held == ticks
            assert got[("data", f"{fob}_util_hist", "count")] == 59
            assert got[("data", f"{fob}_util_hist", "mean")] == pytest.approx(st.fmean(ticks), rel=1e-12)


def test_the_file_has_a_time_plot_and_a_histogram_of_both():
    doc = read(ROOT / "examples/dogfood/kanjurmarg.vz.json")
    assert problems(doc) == []
    kinds = {c["kind"]: [s["source"] for s in c["series"]] for c in doc["charts"]}
    assert kinds == {"time_plot": [["var", "fob2_util"], ["var", "fob3_util"]],
                     "histogram": [["data", "fob2_util_hist"], ["data", "fob3_util_hist"]]}
