"""What each chart draws (charts and data, stage 2): `chart_data` in serve/series.py, ported to
ui/src/dashboard.ts and pinned to it by ui/src/__fixtures__/dashboard.json (every chart kind and
every source kind). Regenerate with VZ_WRITE_FIXTURE=1."""
import json
import os
from pathlib import Path

import pytest

from vz import Agent, Model, dist, state, statechart, transition
from vz.blocks import Service, Sink, Source
from vz.core.trace import meta
from vz.resources.pool import ResourcePool
from vz.serve.series import chart_data, series

FIXTURE = Path(__file__).parents[2] / "ui/src/__fixtures__/dashboard.json"


class Cell(Agent):
    mood = statechart(initial="A", states=[state("A"), state("B")], transitions=[transition("A", "B", timeout=2.0)])


def model():
    m = Model(seed=7)
    staff = m.add(ResourcePool("staff", capacity=2))
    src, svc, out = m.add(Source("src", dist.expo(1.0))), m.add(Service("svc", {staff: 1}, dist.expo(1.5))), m.add(Sink("out"))
    m.connect(src.out, svc.inp)
    m.connect(svc.out, out.inp)
    m.var("n", 0)
    m.population("cells", Cell)
    m.dataset("d", value=lambda main: len(main.cells), every=1.0)
    m.dataset("pts")
    m.statistics("s")
    m.statistics("lvl", continuous=True)
    m.histogram_data("h", bins=4, low=0, high=1)
    m.output("o", value=lambda main: main.n)

    def tick(main):
        main.n += 1
        main.cells.add()
        u = main.rng.random()
        main.s.add(u * 3)
        main.lvl.add(main.n)
        main.h.add(u)
        main.pts.add(u, u * u)
    m.event("tick", tick, every=0.7)
    m.chart("lines", "time_plot", [{"source": s} for s in (["var", "n"], ["pool", "staff", "in_use"],
            ["pool", "staff", "utilization"], ["block", "svc", "contents"], ["population", "cells", "size"],
            ["population", "cells", "mood.B"], ["data", "d"])], window=4)
    m.chart("bands", "time_stack", [{"source": ["population", "cells", "mood.A"]}, {"source": ["population", "cells", "mood.B"]}])
    m.chart("scatter", "plot", [{"source": ["data", "pts"]}, {"source": ["data", "d"]}])
    m.chart("spread", "histogram", [{"source": ["data", "h"]}, {"source": ["data", "s"]}])
    for kind in ("bar", "stack", "pie"):
        m.chart(f"now_{kind}", kind, [{"source": s} for s in (["var", "n"], ["data", "s"], ["data", "lvl"], ["data", "d"],
                                                               ["data", "o"], ["pool", "staff", "utilization"])])
    return m


def test_chart_data_matches_the_fixture_and_its_numbers_hold():
    table = model().run(until=10, replications=1).trace
    g = meta(table)["graph"]
    s = series(table, 0, 0, 10, 41)
    cases = [{"at": at, "charts": chart_data(g, s, at)} for at in (0, 2.6, 7.25, 10)]
    small = series(table, 0, 0, 10, 41, cap=5)  # over the cap: h binned (its range is declared), the rest sampled
    capped = [{"at": at, "charts": chart_data(g, small, at)} for at in (0, 2.6, 7.25, 10)]
    text = json.dumps({"graph": g, "series": s, "cases": cases, "capped": small, "capped_cases": capped},
                      sort_keys=True, allow_nan=False)
    if os.environ.get("VZ_WRITE_FIXTURE"):
        FIXTURE.write_text(text)
    assert FIXTURE.exists() and FIXTURE.read_text() == text, "dashboard fixture stale: rerun with VZ_WRITE_FIXTURE=1"
    at = {c["at"]: {x["name"]: x for x in c["charts"]} for c in cases}
    lines = at[7.25]["lines"]
    assert lines["t"][0] >= 7.25 - 4 and lines["t"][-1] <= 7.25 and len(lines["y"]) == 7
    assert all(0 <= u <= 1 for u in lines["y"][2])
    assert at[10]["now_bar"]["values"][4] == 15  # the Output at the end: n after 15 ticks at 0, 0.7, .., 9.8 is 15
    spread = at[10]["spread"]
    assert spread["edges"][0] == 0 and len(spread["edges"]) == 5 and sum(spread["counts"][0]) == 15
    assert at[0]["now_pie"]["values"][4] is None  # no Output before the end
    scatter = at[2.6]["scatter"]
    assert len(scatter["x"][0]) == 4 and scatter["y"][0] == [x * x for x in scatter["x"][0]]


def test_a_histogram_with_no_values_and_no_range_has_no_bins():
    g = {"data": [{"name": "h", "kind": "histogram", "bins": 3, "low": None, "high": None}],
         "charts": [{"name": "c", "kind": "histogram", "series": [{"source": ["data", "h"]}]}]}
    assert chart_data(g, {"t": [0, 1], "data": {"h": {"t": [], "x": [], "v": []}}}, 1) == [
        {"name": "c", "kind": "histogram", "edges": [], "counts": [[]]}]


def test_over_the_cap_a_declared_histogram_is_binned_and_the_rest_sampled():
    table = model().run(until=10, replications=1).trace
    g = meta(table)["graph"]
    full, small = series(table, 0, 0, 10, 41), series(table, 0, 0, 10, 41, cap=5)
    h = small["data"]["h"]
    assert h["binned"] and h["edges"] == [0, 0.25, 0.5, 0.75, 1] and h["n"][-1] == 15 and sum(h["counts"][-1]) == 15
    assert small["data"]["s"]["w"] == 4 and len(small["data"]["s"]["v"]) == 5  # 15 points: 0, 4, 8, 12, and the last
    assert small["data"]["pts"]["v"][-1] == full["data"]["pts"]["v"][-1]
    exact = {c["name"]: c for c in chart_data(g, full, 10)}
    got = {c["name"]: c for c in chart_data(g, small, 10)}
    # at a grid point a binned histogram counts exactly; the sampled Statistics is off by under k per bin
    assert sum(got["spread"]["counts"][0]) == sum(exact["spread"]["counts"][0]) == 15
    alone = {**g, "charts": [{"name": "hh", "kind": "histogram", "series": [{"source": ["data", "h"]}]}]}
    for at in (2.5, 7.5, 10):  # grid points: the binned counts are exact there
        assert chart_data(alone, small, at) == chart_data(alone, full, at)
    assert abs(sum(got["spread"]["counts"][1]) - 15) <= 5  # 5 points of weight 4: 20, off by under k per point
    assert got["now_bar"]["values"][1] is not None
    # under the cap nothing changes
    assert series(table, 0, 0, 10, 41, cap=100) == full


def test_the_report_and_the_default_cap():
    from vz.serve.series import CAP
    assert CAP == 2000
