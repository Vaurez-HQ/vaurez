import builtins
import runpy

import pytest

from vz import Model
from vz.blocks import Seize, Delay, Release, Sink, Source
from vz.cli import main
from vz.core import trace
from vz.resources import ResourcePool
from vz.stats import pool_levels


@pytest.fixture(scope="module")
def clinic_trace(tmp_path_factory):
    path = tmp_path_factory.mktemp("rep") / "clinic.parquet"
    runpy.run_path("examples/clinic.py")["model"].run(until=1500, replications=3).write(path)
    return path


def test_report_has_every_block_and_pool_and_no_external_scripts(clinic_trace, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    main(["report", str(clinic_trace), "--no-open"])
    html = clinic_trace.with_suffix(".html").read_text()
    assert not opened
    g = trace.meta(trace.read(clinic_trace))["graph"]
    for item in (*g["blocks"], *g["pools"]):
        assert item["id"] in html
    assert "<script src=" not in html
    sections = html.split('<section id="')[1:]
    charts = [s for s in sections if s.startswith(("contents", "pools", "time-in-system", "replications"))]
    assert len(charts) == 4
    assert all("plotly-graph-div" in s for s in charts)


def test_report_opens_browser_and_honors_output(clinic_trace, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    out = tmp_path / "r.html"
    main(["report", str(clinic_trace), "-o", str(out)])
    assert out.exists() and opened and opened[0].endswith("r.html")


def test_missing_plotly_gives_install_hint(clinic_trace, monkeypatch):
    real = builtins.__import__

    def no_plotly(name, *a, **kw):
        if name.startswith("plotly"):
            raise ImportError(name)
        return real(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", no_plotly)
    with pytest.raises(SystemExit) as e:
        main(["report", str(clinic_trace), "--no-open"])
    assert "pip install vz[report]" in str(e.value)


def test_pool_levels_golden():
    """Source every 1.0 (2 entities) seizes a 1-unit pool, holds 1.5, releases. Entity 1 waits from 2.0 to 2.5."""
    m = Model(seed=0)
    pool = m.add(ResourcePool("p", 1))
    chain = [m.add(Source("src", 1.0, limit=2)), m.add(Seize("sz", pool)), m.add(Delay("d", 1.5)),
             m.add(Release("rel")), m.add(Sink("sink"))]
    for a, b in zip(chain, chain[1:]):
        m.connect(a.out, b.inp)
    lv = pool_levels(m.run(until=10).trace, "p")
    assert lv["busy"] == [(0.0, 0), (1.0, 1), (2.5, 0), (2.5, 1), (4.0, 0)]
    assert lv["capacity"] == [(0.0, 0), (0.0, 1)]
    assert lv["failed"] == [(0.0, 0)]


def test_report_by_adds_grouped_tables(tmp_path):
    from vz import Entity, Model, traced
    from vz.blocks import Sink, Source
    from vz.report import build_report

    class Job(Entity):
        kind = traced("a")

    m = Model()
    m.connect(m.add(Source("src", 1.0, limit=3, entity=lambda: Job(kind="z"))).out, m.add(Sink("k")).inp)
    html = build_report(m.run(until=5).trace, by=["kind"])
    assert "By kind" in html and "<td>z</td>" in html


def test_report_has_a_chart_per_var_and_custom_fields():
    from vz import Model
    from vz.blocks import Custom
    from vz.report import build_report
    m = Model()
    v = m.var("stock", 3)
    c = m.add(Custom("c", None, inputs=0, outputs=0))

    def tick(block):
        yield block.env.timeout(1.0)
        v.add(2)
        block.model.emit({"n": 7}, block=block)

    c.start = tick
    html = build_report(m.run(until=5).trace)
    assert "Var stock" in html and "Custom row fields" in html and "<td>c n</td>" in html


# readable report (F10)

def test_each_block_has_its_own_contents_figure_and_sinks_get_rate_charts(clinic_trace):
    from vz.report import build_report
    tbl = trace.read(clinic_trace)
    html = build_report(tbl)
    g = trace.meta(tbl)["graph"]
    contents = html.split('<section id="contents">')[1].split("</section>")[0]
    assert contents.count("plotly-graph-div") == len(g["blocks"])
    for b in g["blocks"]:
        assert f"Contents of {b['id']}" in contents
    sinks = [b["id"] for b in g["blocks"] if b["type"] == "Sink"]
    rates = html.split('<section id="output-rate">')[1].split("</section>")[0]
    assert rates.count("plotly-graph-div") == len(sinks)
    assert '<section id="diagram"><h2>' in html and "<svg" in html


def test_folded_bins_average_over_days_and_replications():
    from vz.report import folded
    # level 2 on [0, 5), 0 on [5, 10), repeating: period 10, bins of 5
    series = [(0.0, 2), (5.0, 0), (10.0, 2), (15.0, 0)]
    assert folded([series, series], until=20, warm=0, period=10, bin=5) == [2.0, 0.0]
    assert folded([series], until=20, warm=12, period=10, bin=5) == [2.0, 0.0]  # 12..15 and 15..20


def test_layers_put_each_block_after_its_upstream():
    from vz.report import layers
    g = {"blocks": [{"id": x} for x in "abcd"],
         "connections": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "c", "to": "b"},
                         {"from": "a", "to": "d"}]}
    assert layers(g) == {"a": 0, "b": 1, "d": 1, "c": 2}


def test_report_period_folds_charts(clinic_trace):
    from vz.report import build_report
    html = build_report(trace.read(clinic_trace), period=100, bin=10)
    assert "mean over periods" in html


def walking_table():
    from vz.blocks import Move
    from vz.space import Space
    m = Model(seed=1)
    sp = m.space = Space(unit="m")
    sp.point("a", 0, 0), sp.point("b", 10, 0), sp.point("c", 10, 5)
    sp.path("a", "b"), sp.path("b", "c")
    blocks = [Source("src", 1.0, limit=20, place="a"), Move("to_b", to="b", speed=2), Move("to_c", to="c", speed=1), Sink("out")]
    for b in blocks:
        m.add(b)
    for x, y in zip(blocks, blocks[1:]):
        m.connect(x.out, y.inp)
    return m.run(until=100, replications=2).trace


def test_report_has_a_walking_section_for_a_model_with_moves():
    from vz.report import build_report, walking
    from vz.stats import summarize
    table = walking_table()
    html = build_report(table)
    section = html.split('<section id="walking">')[1].split("</section>")[0]
    assert "Walking" in section and "(m)" in section  # the floor's unit is in the headers
    for move in ("to_b", "to_c"):
        assert f"<td>{move}</td>" in section
    # the routes walked: from, to, how many walks in all replications, and the length of each
    assert "<td>a</td><td>b</td><td>40</td><td>10</td>" in section
    assert "<td>b</td><td>c</td><td>40</td><td>5</td>" in section
    # every entity that left walked 15 m
    assert "per entity that left" in section and "15" in section
    assert html.index('id="walking"') < html.index('id="contents"')  # after the summary, before the charts
    assert walking(table, trace.meta(table), summarize(table)) == f'<section id="walking">{section}</section>'


def test_report_of_a_model_with_no_moves_has_no_walking_section(clinic_trace):
    from vz.report import build_report
    assert 'id="walking"' not in build_report(trace.read(clinic_trace))


def test_walks_before_warmup_are_not_in_the_routes():
    from vz.blocks import Move
    from vz.report import walking
    from vz.space import Space
    from vz.stats import summarize
    m = Model(seed=1)
    sp = m.space = Space()
    sp.point("a", 0, 0), sp.point("b", 10, 0), sp.path("a", "b")
    blocks = [Source("src", 1.0, limit=20, place="a"), Move("go", to="b", speed=5), Sink("out")]
    for b in blocks:
        m.add(b)
    for x, y in zip(blocks, blocks[1:]):
        m.connect(x.out, y.inp)
    table = m.run(until=100, warmup=10.5).trace
    assert "<td>a</td><td>b</td><td>10</td><td>10</td>" in walking(table, trace.meta(table), summarize(table))  # walks at t = 11 to 20


def test_populations_section_has_a_stacked_chart_per_statechart():
    from vz.report import build_report
    bass = runpy.run_path("examples/dogfood/bass.py")["make"](n=50, seed=2)
    html = build_report(bass.run(until=20, replications=2).trace)
    section = html.split('<section id="populations">')[1].split("</section>")[0]
    assert "people: adoption by state (replication 0)" in section
    assert section.count('"stackgroup":"one"') == 2  # one band per state, Potential and Adopter
    assert '"fillcolor":"#8ab4f8"' in section and '"fillcolor":"#f28b82"' in section


def test_the_stacked_bands_share_one_timeline_and_add_up_to_the_population():
    import json, re
    from vz.report import build_report
    bass = runpy.run_path("examples/dogfood/bass.py")["make"](n=50, seed=2)
    html = build_report(bass.run(until=20, replications=1).trace)
    section = html.split('<section id="populations">')[1].split("</section>")[0]
    figs = [json.loads(x) for x in re.findall(r'Plotly.newPlot\(\s*"[^"]+",\s*(\[.*?\]),\s*\{', section, re.S)]
    bands = next(f for f in figs if len(f) == 2 and all(t.get("stackgroup") == "one" for t in f))
    assert bands[0]["x"] == bands[1]["x"] and bands[0]["x"][-1] == 20
    assert {a + b for a, b in zip(bands[0]["y"], bands[1]["y"])} == {50}


def test_a_stage_2_trace_with_fills_as_one_object_still_reports_its_states_in_their_fills():
    from vz.core import trace as tr
    from vz.report import populations
    from vz.stats import summarize
    bass = runpy.run_path("examples/dogfood/bass.py")["make"](n=50, seed=2)
    table = bass.run(until=20, replications=1).trace
    m = tr.meta(table)
    m["graph"]["statechart_fills"] = {"Person": {"chart": "adoption", "fills": {"Potential": "#8ab4f8", "Adopter": "#f28b82"}}}
    section = populations(table, m, summarize(table))
    assert '"fillcolor":"#8ab4f8"' in section and '"fillcolor":"#f28b82"' in section
