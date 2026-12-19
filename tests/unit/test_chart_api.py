"""Charts in the Python API and the trace header (charts and data, stage 2). A chart is
presentation: it reads the trace and records nothing."""
import runpy

import pytest

from vz import Model
from vz.core.trace import meta, rows
from vz.modelfile import load

SERIES = [{"title": "n", "source": ["var", "n"], "color": "#123456"}]


def model():
    m = Model(seed=1)
    m.var("n", 0)
    m.event("tick", lambda main: setattr(main, "n", main.n + 1), every=1.0)
    m.statistics("s")
    return m


def test_the_header_holds_the_charts_as_declared():
    assert "charts" not in meta(model().run(until=2).trace)["graph"]
    m = model()
    m.chart("counts", "time_plot", SERIES, title="Count", x=0, y=0, w=300, h=200, window=5, legend=True)
    m.chart("now", "bar", [{"source": ("var", "n")}, {"source": ["data", "s"]}])
    with_charts = m.run(until=3).trace
    assert meta(with_charts)["graph"]["charts"] == [
        {"name": "counts", "kind": "time_plot", "series": SERIES, "title": "Count", "x": 0, "y": 0, "w": 300, "h": 200,
         "window": 5, "legend": True},
        {"name": "now", "kind": "bar", "series": [{"source": ["var", "n"]}, {"source": ["data", "s"]}]}]
    assert list(rows(with_charts)) == list(rows(model().run(until=3).trace))


@pytest.mark.parametrize("args, kw, error, message", [
    (("c", "radar", SERIES), {}, ValueError, "chart c: kind must be one of time_plot, time_stack, plot, bar, stack, pie, histogram"),
    (("c", "bar", []), {}, ValueError, "chart c: a chart needs at least one series"),
    (("c", "bar", [{"title": "x"}]), {}, ValueError, "chart c: series 0 needs a source"),
    (("c", "bar", SERIES), {"colour": "red"}, ValueError, "chart c: unknown option 'colour'"),
    (("2c", "bar", SERIES), {}, ValueError, "chart name must be a Python identifier"),
])
def test_bad_charts_are_refused(args, kw, error, message):
    with pytest.raises(error, match=message):
        model().chart(*args, **kw)


def test_chart_names_are_unique_and_sources_are_checked_at_run():
    m = model()
    m.chart("c", "bar", SERIES)
    with pytest.raises(ValueError, match="duplicate chart name 'c'"):
        m.chart("c", "pie", SERIES)
    m = model()
    m.chart("c", "time_plot", [{"source": ["var", "missing"]}])
    with pytest.raises(ValueError, match="chart c, series 0: no traced var 'missing' of main"):
        m.run(until=1)
    m = model()
    m.chart("c", "plot", [{"source": ["var", "n"]}])
    with pytest.raises(ValueError, match="chart c, series 0: a plot cannot draw var 'n'; it takes Data Sets"):
        m.run(until=1)


@pytest.mark.parametrize("stem", ["kanjurmarg", "bass"])
def test_both_twins_give_the_same_charts(stem):
    py = runpy.run_path(f"examples/dogfood/{stem}.py")["model"]
    fl = load(f"examples/dogfood/{stem}.vz.json")
    a, b = meta(py.run(until=1).trace)["graph"]["charts"], meta(fl.run(until=1).trace)["graph"]["charts"]
    assert a == b and len(a) == (2 if stem == "kanjurmarg" else 1)


@pytest.mark.parametrize("kind, kw, message", [
    ("time_plot", {"window": "5"}, "chart c: window: must be a number above 0"),
    ("time_plot", {"w": -1}, "chart c: w: must be a number above 0"),
    ("time_plot", {"y_min": "0"}, "chart c: y_min: must be a number"),
    ("time_plot", {"y_min": 5, "y_max": 5}, "chart c: y_max: must be above y_min"),
    ("bar", {"window": 5}, "chart c: window: only a time_plot or time_stack takes a window"),
    ("bar", {"legend": "yes"}, "chart c: legend: must be true or false"),
    ("bar", {"title": 3}, "chart c: title: must be a string"),
    ("bar", {"x": float("nan")}, "chart c: x: must be a number"),
])
def test_option_values_are_checked_as_the_model_file_checks_them(kind, kw, message):
    with pytest.raises(ValueError, match=message):
        model().chart("c", kind, SERIES, **kw)


def test_a_series_title_or_color_must_be_a_string():
    with pytest.raises(ValueError, match="chart c: series 0: color: must be a string"):
        model().chart("c", "bar", [{"source": ["var", "n"], "color": 3}])
