"""The report's Charts section and Data table (charts and data, stage 2)."""
import html
import runpy
import sys
from pathlib import Path

from vz.report import build_report
from vz.stats import summarize

sys.path.insert(0, str(Path(__file__).parents[1] / "serve"))
from test_dashboard import model as every_kind  # noqa: E402


def test_kanjurmarg_report_draws_its_charts_and_lists_its_data():
    m = runpy.run_path("examples/dogfood/kanjurmarg.py")["make"]()
    table = m.run(until=10, replications=2).trace
    page = build_report(table)
    assert '<section id="charts">' in page and '<section id="data">' in page
    for title in ("FOB utilization each minute (%)", "Minute utilization (%)"):
        assert html.escape(title) in page
    st = summarize(table)
    for name in ("fob2_util_hist", "fob3_util_hist"):
        for metric in ("count", "mean", "min", "max", "std"):
            assert html.escape(str(st[("data", name, metric)])) in page


def test_every_chart_kind_is_drawn():
    page = build_report(every_kind().run(until=10, replications=3).trace)
    section = page[page.index('<section id="charts">'):page.index('<section id="data">')]
    for name in ("lines", "bands", "scatter", "spread", "now_bar", "now_stack", "now_pie"):
        assert f'data-chart="{name}"' in section
    assert section.count("plotly-graph-div") == 7


def test_a_model_with_no_charts_or_data_has_neither_section():
    from vz import Model
    m = Model()
    m.var("n", 0)
    page = build_report(m.run(until=1).trace)
    assert 'id="charts"' not in page and 'id="data"' not in page
