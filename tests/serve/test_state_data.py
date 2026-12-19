"""The replay state's `data` (charts and data, stage 2): per data element, the values added up to
now, pooled over owners: count, sum, and the last x and v. Only when the header lists data."""
from vz import Agent, Model, output, statistics
from vz.serve.state import Index, apply, new_state


class Bot(Agent):
    s = statistics()
    o = output(value=lambda self: None)

    def on_startup(self):
        self.s.add(self.id + 1)


def test_the_state_counts_and_sums_each_elements_values():
    m = Model(seed=1)
    m.dataset("d", value=lambda main: main.now * 10, every=1.0)
    m.histogram_data("h")
    m.output("total", value=lambda main: 7.5)
    m.population("bots", Bot, size=3)
    m.event("e", lambda main: main.h.add(2.5), at=1.5)
    idx = Index(m.run(until=3).trace, 0)
    s = new_state(idx.meta)
    assert s["data"] == {n: {"n": 0, "sum": 0, "x": None, "v": None} for n in ("d", "h", "total", "s", "o")}
    seen = {}
    for r in idx.rows:
        apply(s, r)
        if r[1] == 1.5 and r[2] == "custom":
            seen = {k: dict(v) for k, v in s["data"].items()}
    assert seen["d"] == {"n": 2, "sum": 10.0, "x": 1.0, "v": 10.0} and seen["s"] == {"n": 3, "sum": 6, "x": None, "v": 3}
    assert seen["h"] == {"n": 1, "sum": 2.5, "x": None, "v": 2.5}
    assert s["data"]["total"] == {"n": 1, "sum": 7.5, "x": None, "v": 7.5}
    assert s["data"]["o"] == {"n": 0, "sum": 0, "x": None, "v": None}  # an Output of None counts nothing


def test_a_trace_with_no_data_has_no_data_part():
    m = Model()
    m.var("n", 0)
    assert "data" not in new_state(Index(m.run(until=1).trace, 0).meta)
