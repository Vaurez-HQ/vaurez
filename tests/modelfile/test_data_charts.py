"""Data elements and charts in model files (charts and data, stage 1): problems, build, and the
same rows as the Python API."""
import copy
import json

import pytest

from vz import Agent, Model, dataset, output, param, statistics
from vz.core.trace import meta, rows
from vz.modelfile import build, describe, errors, problems

DOC = {
    "vz_model": 1, "seed": 5,
    "vars": [{"name": "n", "initial": 0}],
    "events": [{"name": "tick", "trigger": "cyclic", "every": 1.0, "action": ["self.n += 1", "self.s.add(self.n)",
                                                                             "self.h.add(self.rng.random())"]}],
    "data": [{"name": "s", "kind": "statistics"}, {"name": "level", "kind": "statistics", "continuous": True},
             {"name": "h", "kind": "histogram", "bins": 4, "low": 0, "high": 1},
             {"name": "trend", "kind": "dataset", "value": {"code": "self.n * 2"}, "every": 2.0, "first": 0.5, "keep": 5},
             {"name": "final", "kind": "output", "value": {"code": "self.n + len(self.shops)"}, "x": 10, "y": 20}],
    "agents": [{"name": "Shop", "params": [{"name": "size", "default": 1.0}],
                "on_startup": "self.spend.add(self.size)",
                "data": [{"name": "spend", "kind": "statistics"}, {"name": "worth", "kind": "output", "value": 3}]}],
    "populations": [{"name": "shops", "agent": "Shop", "size": 2, "init": {"size": {"code": "lambda i: i + 1.0"}}}],
    "charts": [{"name": "counts", "kind": "time_plot", "title": "Count", "x": 0, "y": 0, "w": 300, "h": 200,
                "series": [{"title": "n", "source": ["var", "n"], "color": "#1f77b4"},
                           {"source": ["population", "shops", "size"]}, {"source": ["data", "trend"]}],
                "window": 10, "y_min": 0, "y_max": 100, "legend": True},
               {"name": "spread", "kind": "histogram", "series": [{"source": ["data", "h"]}, {"source": ["data", "spend"]}]},
               {"name": "now", "kind": "pie", "series": [{"source": ["data", "final"]}, {"source": ["var", "n"]}]}],
}


class Shop(Agent):
    size = param(1.0)
    spend = statistics()
    worth = output(value=lambda self: 3)

    def on_startup(self):
        self.spend.add(self.size)


def python_model():
    m = Model(seed=5)
    m.var("n", 0)
    m.event("tick", lambda main: (setattr(main, "n", main.n + 1), main.s.add(main.n), main.h.add(main.rng.random())),
            every=1.0, first=0.0)
    m.statistics("s")
    m.statistics("level", continuous=True)
    m.histogram_data("h", bins=4, low=0, high=1)
    m.dataset("trend", value=lambda main: main.n * 2, every=2.0, first=0.5, keep=5)
    m.output("final", value=lambda main: main.n + len(main.shops))
    m.population("shops", Shop, size=2, init={"size": lambda i: i + 1.0})
    return m


def test_a_file_with_data_elements_gives_the_python_models_rows():
    assert problems(DOC) == []
    a, b = build(copy.deepcopy(DOC)).run(until=8, replications=2).trace, python_model().run(until=8, replications=2).trace
    assert list(rows(a)) == list(rows(b))
    assert meta(a)["graph"]["data"] == meta(b)["graph"]["data"]
    assert len([r for r in rows(a) if r[3] == "custom"]) > 20


def where(doc):
    return {p["where"]: p["message"] for p in problems(doc)}


def changed(path, value=None, drop=False):
    doc = copy.deepcopy(DOC)
    *head, last = path
    node = doc
    for k in head:
        node = node[k]
    if drop:
        del node[last]
    else:
        node[last] = value
    return doc


@pytest.mark.parametrize("path, value, at, message", [
    (["data", 0, "kind"], "median", "data.s.kind", "must be one of dataset, statistics, histogram, output"),
    (["data", 0, "bins"], 3, "data.s.bins", "unknown key for a statistics; allowed: name, kind, x, y, continuous"),
    (["data", 1, "continuous"], "yes", "data.level.continuous", "must be true or false"),
    (["data", 2, "bins"], 0, "data.h.bins", "must be an int >= 1"),
    (["data", 2, "low"], 1, "data.h.low", "must be below high"),
    (["data", 2, "high"], "x", "data.h.high", "must be a number or null"),
    (["data", 3, "every"], 0, "data.trend.every", "must be a number above 0"),
    (["data", 3, "first"], -1, "data.trend.first", "must be a number >= 0"),
    (["data", 3, "keep"], 1.5, "data.trend.keep", "must be an int >= 1"),
    (["data", 3, "value"], {"code": 3}, "data.trend.value", "code must be a string of Python"),
    (["data", 0, "name"], "n", "data.n", "duplicate name 'n'; names are unique across main's elements, blocks, and pools"),
    (["data", 0, "name"], "now", "data.now.name", "'now' is a name main already has"),
    (["data", 0, "name"], "spend", "data.spend",
     "a data element's name is unique in the model: agent type Shop has one named 'spend'"),
    (["agents", 0, "data", 0, "name"], "size", "agents.Shop.data.size", "duplicate name 'size' in agent type Shop"),
    (["agents", 0, "data", 0, "name"], "id", "agents.Shop.data.id.name", "the engine uses the name 'id' on an agent"),
    (["data", 0, "x"], "left", "data.s.x", "must be a number"),
    (["populations", 0, "agent"], ["Shop"], "populations.shops.agent", "must be the name of an agent type, got [\"Shop\"]"),
])
def test_data_problems(path, value, at, message):
    assert where(changed(path, value)).get(at) == message


def test_data_needs_what_its_kind_needs():
    assert where(changed(["data", 4, "value"], drop=True))["data.final.value"] == "an output needs a value"
    assert where(changed(["data", 3, "every"], drop=True))["data.trend.value"] == "value and every go together"
    assert where(changed(["data", 0, "kind"], drop=True))["data.s.kind"] == \
        "must be one of dataset, statistics, histogram, output"


@pytest.mark.parametrize("path, value, at, message", [
    (["charts", 0, "kind"], "radar", "charts.counts.kind", "must be one of time_plot, time_stack, plot, bar, stack, pie, histogram"),
    (["charts", 0, "series"], [], "charts.counts.series", "a chart needs at least one series"),
    (["charts", 0, "series"], "n", "charts.counts.series", "must be a list of series"),
    (["charts", 0, "series", 0, "source"], ["var", "m"], "charts.counts.series[0].source", "no traced var 'm' of main"),
    (["charts", 0, "series", 0, "source"], ["pool", "p", "in_use"], "charts.counts.series[0].source", "no pool 'p'"),
    (["charts", 0, "series", 0, "source"], ["block", "q", "contents"], "charts.counts.series[0].source", "no block 'q'"),
    (["charts", 0, "series", 0, "source"], ["population", "shops", "mood.Happy"], "charts.counts.series[0].source",
     "Shop has no statechart 'mood'"),
    (["charts", 0, "series", 0, "source"], ["population", "people", "size"], "charts.counts.series[0].source",
     "no population 'people'"),
    (["charts", 0, "series", 0, "source"], ["data", "nope"], "charts.counts.series[0].source", "no data element 'nope'"),
    (["charts", 0, "series", 0, "source"], ["data", "h"], "charts.counts.series[0].source",
     "a time_plot cannot draw histogram data 'h'; it takes a var, a population, a pool, a block, or a Data Set"),
    (["charts", 1, "series", 0, "source"], ["var", "n"], "charts.spread.series[0].source",
     "a histogram cannot draw var 'n'; it takes Histogram Data or Statistics"),
    (["charts", 0, "series", 0, "source"], ["var"], "charts.counts.series[0].source",
     'must be ["var", name], ["population", name, "size" or "<statechart>.<state>"], ["pool", id, "in_use" or '
     '"utilization"], ["block", id, "contents"], or ["data", name]'),
    (["charts", 0, "series", 0, "source"], ["pool", "x", "busy"], "charts.counts.series[0].source",
     'must be ["var", name], ["population", name, "size" or "<statechart>.<state>"], ["pool", id, "in_use" or '
     '"utilization"], ["block", id, "contents"], or ["data", name]'),
    (["charts", 0, "series", 0, "colour"], "red", "charts.counts.series[0].colour", "unknown key for a series; allowed: title, source, color"),
    (["charts", 0, "window"], 0, "charts.counts.window", "must be a number above 0"),
    (["charts", 2, "window"], 5, "charts.now.window", "only a time_plot or time_stack takes a window"),
    (["charts", 0, "y_max"], -1, "charts.counts.y_max", "must be above y_min"),
    (["charts", 0, "legend"], "top", "charts.counts.legend", "must be true or false"),
    (["charts", 0, "w"], 0, "charts.counts.w", "must be a number above 0"),
    (["charts", 0, "title"], 3, "charts.counts.title", "must be a string"),
    (["charts", 1, "name"], "counts", "charts.counts", "duplicate chart name 'counts'"),
])
def test_chart_problems(path, value, at, message):
    assert where(changed(path, value)).get(at) == message


def test_a_chart_source_may_be_a_pool_a_block_or_a_state():
    doc = {"vz_model": 1, "pools": [{"id": "staff", "capacity": 2}],
           "blocks": [{"id": "src", "type": "Source", "interarrival": 1.0}, {"id": "out", "type": "Sink"}],
           "connections": [{"from": "src", "out": "out", "to": "out", "in": "in"}],
           "agents": [{"name": "P", "statecharts": [{"name": "mood", "initial": "Calm", "states": [
               {"name": "Calm"}, {"name": "Upset"}], "transitions": [{"from": "Calm", "to": "Upset", "trigger": "timeout",
                                                                      "timeout": 1}]}]}],
           "populations": [{"name": "ps", "agent": "P"}],
           "charts": [{"name": "c", "kind": "time_stack", "series": [
               {"source": ["pool", "staff", "utilization"]}, {"source": ["block", "src", "contents"]},
               {"source": ["population", "ps", "mood.Upset"]}]}]}
    assert problems(doc) == []
    doc["charts"][0]["series"].append({"source": ["population", "ps", "mood.Gone"]})
    assert where(doc) == {"charts.c.series[3].source": "P's statechart mood has no leaf state 'Gone'"}


@pytest.mark.parametrize("junk", [None, 3, "x", [], {}, [None], [3, "a"], {"name": 3}, [{"name": "a", "kind": 3}],
                                  [{"name": "a", "kind": "pie", "series": [None, {"source": None}, {"source": [1, 2, 3]},
                                                                           {"source": ["var", ["x"]]}]}],
                                  [{"name": "a", "kind": "histogram", "series": [{"source": ["data", {}]}]}]])
def test_problems_never_raise_on_junk(junk):
    for key in ("data", "charts"):
        for doc in ({"vz_model": 1, key: junk}, {"vz_model": 1, "agents": [{"name": "A", "data": junk}],
                                                  "populations": [{"name": "p", "agent": "A"}], "charts": junk}):
            assert isinstance(problems(doc), list)
    assert errors(problems({"vz_model": 1, "data": [{"name": "a", "kind": "histogram", "low": 1, "high": "z"}]}))


def test_describe_lists_data_and_chart_kinds():
    d = describe()
    assert d["data"]["kinds"] == {"dataset": ["value", "every", "first", "keep"], "statistics": ["continuous"],
                                  "histogram": ["bins", "low", "high"], "output": ["value"]}
    assert d["charts"]["kinds"] == ["time_plot", "time_stack", "plot", "bar", "stack", "pie", "histogram"]
    assert d["charts"]["series"] == ["title", "source", "color"]
    assert "series" in d["charts"]["keys"] and "window" in d["charts"]["keys"]
    json.dumps(d)


def test_a_bad_state_parent_with_a_state_source_is_a_problem_not_a_crash():
    for parent in (["a"], {"x": 1}):
        doc = {"vz_model": 1, "agents": [{"name": "P", "statecharts": [{"name": "mood", "initial": "Calm", "states": [
            {"name": "Calm"}, {"name": "Upset", "parent": parent}]}]}], "populations": [{"name": "ps", "agent": "P"}],
            "charts": [{"name": "c", "kind": "time_stack", "series": [{"source": ["population", "ps", "mood.Calm"]}]}]}
        assert any(p["where"].startswith("agents.P.statecharts.mood") for p in problems(doc))


def _spots(node, path):
    """Every path under `node`, the node itself included."""
    yield path
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _spots(v, [*path, k])
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _spots(v, [*path, i])


def test_problems_never_raise_when_one_value_of_data_or_charts_is_replaced():
    starts = [["data"], ["charts"], ["agents", 0, "data"]]
    n = 0
    for start in starts:
        node = DOC
        for k in start:
            node = node[k]
        for path in _spots(node, start):
            for junk in ([], {}, 3, None):
                doc = changed(path, junk)
                assert isinstance(problems(doc), list), path
                n += 1
    assert n > 300


def test_two_agent_types_with_one_data_name_is_a_problem_before_run():
    doc = copy.deepcopy(DOC)
    doc["agents"].append({"name": "Stall", "data": [{"name": "spend", "kind": "statistics"}]})
    doc["populations"].append({"name": "stalls", "agent": "Stall"})
    assert where(doc) == {"agents.Stall.data.spend":
                          "a data element's name is unique in the model: agent type Shop has one named 'spend'"}
    doc["populations"].pop()  # a type no population holds has no rows, so no clash, as at run time
    assert problems(doc) == []
