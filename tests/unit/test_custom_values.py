"""Numeric fields of custom rows and vars in the output (F27, F28)."""
import json
import runpy
import statistics
from pathlib import Path

import pytest

from helpers import at, rows
from vz import Model
from vz.blocks import Custom
from vz.stats import summarize

DOG = Path(__file__).parents[2] / "examples/dogfood"


def test_custom_fields_count_sum_mean_per_block_and_field():
    m = Model()
    c = m.add(Custom("clock", None, inputs=0, outputs=0))
    at(m, 1.0, lambda: m.emit({"n": 2, "x": 1.5, "tag": "a", "ok": True}, block=c))
    at(m, 2.0, lambda: m.emit({"n": 4}, block=c))
    at(m, 3.0, lambda: m.emit({"n": 100}))  # no block
    st = m.run(until=5).stats
    g = lambda i, k: st[("custom", i, k)].mean
    assert (g("clock n", "count"), g("clock n", "sum"), g("clock n", "mean")) == (2, 6, 3)
    assert (g("clock x", "count"), g("model n", "sum")) == (1, 100)
    assert ("custom", "clock tag", "count") not in st and ("custom", "clock ok", "count") not in st


def test_warehouse_orders_per_truck_matches_a_hand_computation():
    model = runpy.run_path(str(DOG / "warehouse.py"))["model"]
    r = model.run(until=4 * 1440, warmup=1440, replications=2)
    hand = []
    for rep in range(2):
        xs = [json.loads(d)["truck"] for t, k, e, b, p, d in rows(r, ("custom",), rep=rep) if t >= 1440]
        hand.append(statistics.fmean(xs))
    assert r.stats[("custom", "truck_clock truck", "mean")].mean == pytest.approx(statistics.fmean(hand))


def test_inventory_on_hand_time_average_matches_a_hand_computation():
    model = runpy.run_path(str(DOG / "inventory_sS.py"))["model"]
    r = model.run(until=200, warmup=20, replications=2)
    hand = []
    for rep in range(2):
        pts = [(t, json.loads(d)["value"]) for t, k, e, b, p, d in rows(r, ("var",), rep=rep)
               if json.loads(d)["name"] == "on_hand"]
        area, (t0, v0) = 0.0, pts[0]
        for t, v in pts[1:] + [(200.0, None)]:
            area += v0 * (max(t, 20) - max(t0, 20))
            t0, v0 = t, v if v is not None else v0
        hand.append(area / 180)
    assert r.stats[("var", "on_hand", "mean")].mean == pytest.approx(statistics.fmean(hand))


def test_a_field_missing_from_a_replication_counts_zero_there():
    m = Model()
    c = m.add(Custom("c", None, inputs=0, outputs=0))
    at(m, 1.0, lambda: m.rep == 1 and m.emit({"n": 4}, block=c))
    st = m.run(until=5, replications=2).stats
    assert (st[("custom", "c n", "count")].mean, st[("custom", "c n", "mean")].mean) == (0.5, 4)
