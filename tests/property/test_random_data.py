"""Hypothesis over random models with data elements (charts and data, stage 1): the conftest hook
checks every invariant on every run; a seed gives the same rows twice; per_rep counts each
element's rows after the warmup."""
import json
import os

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vz import Agent, Model, dataset, output, statistics
from vz.core.trace import rows
from vz.stats import per_rep

recipes = st.fixed_dictionaries({
    "size": st.integers(0, 4), "rate": st.floats(0.1, 3.0), "life": st.floats(0.1, 8.0),
    "every": st.floats(0.2, 4.0), "first": st.floats(0.0, 3.0), "keep": st.one_of(st.none(), st.integers(1, 5)),
    "continuous": st.booleans(), "bins": st.integers(1, 6), "warmup": st.floats(0.0, 10.0),
})


def build(r, seed):
    class Bot(Agent):
        level = statistics(continuous=r["continuous"])
        track = dataset(value=lambda self: self.rng.random(), every=r["every"], first=r["first"], keep=r["keep"])
        age = output(value=lambda self: self.now - self.created_at)

        def on_startup(self):
            self.level.add(self.rng.uniform(0, 5))
            self.after(r["life"], lambda: self in self.main.bots and self.main.bots.remove(self))

    m = Model(seed=seed)
    m.histogram_data("h", bins=r["bins"])
    m.dataset("count", value=lambda main: len(main.bots), every=r["every"])
    m.output("left", value=lambda main: len(main.bots))
    m.population("bots", Bot, size=r["size"])
    m.event("arrive", lambda main: (main.bots.add(), main.h.add(main.rng.random())), rate=r["rate"])
    return m


@settings(max_examples=int(os.environ.get("VZ_HYP_EXAMPLES", 60)), deadline=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(recipe=recipes, seed=st.integers(0, 2**16))
def test_random_data_models(recipe, seed):
    run = dict(until=20.0, warmup=recipe["warmup"], replications=2)
    a, b = build(recipe, seed).run(**run).trace, build(recipe, seed).run(**run).trace
    assert list(rows(a)) == list(rows(b))
    reps = per_rep(a)
    for rep, got in enumerate(reps):
        n = {}
        for r in rows(a):
            if r[0] == rep and r[3] == "custom" and r[2] >= recipe["warmup"]:
                d = json.loads(r[9])
                n[d["data"]] = n.get(d["data"], 0) + 1
        for name in ("h", "count", "track"):
            assert got[("data", name, "count")] == n.get(name, 0)
        assert got[("data", "left", "value")] == len([1 for r in rows(a) if r[0] == rep and r[3] == "create"]) - \
            len([1 for r in rows(a) if r[0] == rep and r[3] == "destroy"])
