"""Agent types, populations, lifecycle, and Main (agent layer, stage 1)."""
import json

import pytest

from helpers import rows
from vz import Agent, Model, SimError, param, var


class Walker(Agent):
    route = param("PF1")
    speed = param(1.3)
    crossed = var(False)
    notes = var([], traced=False)

    def on_startup(self):
        self.main.log.append(("start", self.id, self.now))

    def on_destroy(self):
        self.main.log.append(("destroy", self.id, self.now))


def walker_model(**pop):
    m = Model(seed=3)
    m.var("log", [], traced=False)
    m.population("walkers", Walker, **pop)
    return m


def at_start(m, fn):
    """Run fn(main) at t=0 through a one-time event."""
    m.event("go", fn, at=0.0)


def data(r, kind):
    return [(t, e, b, json.loads(d) if d else d) for t, k, e, b, p, d in rows(r, (kind,))]


def test_add_records_create_with_type_attrs_and_population_then_runs_on_startup():
    m = walker_model()
    seen = {}

    def go(main):
        a = main.walkers.add(route="FOB2")
        seen["a"] = a
        seen["log"] = list(main.log)

    at_start(m, go)
    r = m.run(until=1)
    assert data(r, "create") == [(0.0, 0, None, {"type": "Walker", "population": "walkers",
                                                 "attrs": {"crossed": False, "route": "FOB2", "speed": 1.3}})]
    assert seen["log"] == [("start", 0, 0.0)]
    assert seen["a"].route == "FOB2" and seen["a"].speed == 1.3


def test_param_is_read_only_and_unknown_names_are_refused():
    with pytest.raises(SimError, match="Walker: no param or var 'colour'"):
        Walker(colour="red")
    w = Walker(route="FOB3")
    with pytest.raises(SimError, match="Walker.route: a param is read-only"):
        w.route = "PF1"


def test_traced_var_records_attr_rows_with_no_block_and_untraced_records_nothing():
    m = walker_model()

    def go(main):
        a = main.walkers.add()
        a.crossed = True
        a.notes.append(1)

    at_start(m, go)
    r = m.run(until=1)
    assert data(r, "attr") == [(0.0, 0, None, {"crossed": True})]


def test_untraced_var_initial_is_a_fresh_copy_per_agent():
    m = walker_model()
    got = []

    def go(main):
        a, b = main.walkers.add(), main.walkers.add()
        a.notes.append("x")
        got.append((a.notes, b.notes))

    at_start(m, go)
    m.run(until=1)
    assert got == [(["x"], [])]


def test_remove_runs_on_destroy_then_records_destroy_and_drops_the_agent():
    m = walker_model()
    out = {}

    def go(main):
        a = main.walkers.add()
        b = main.walkers.add()
        main.walkers.remove(a)
        out["left"] = [x.id for x in main.walkers]
        out["len"] = len(main.walkers)
        out["log"] = list(main.log)

    at_start(m, go)
    r = m.run(until=1)
    assert out == {"left": [1], "len": 1, "log": [("start", 0, 0.0), ("start", 1, 0.0), ("destroy", 0, 0.0)]}
    assert data(r, "destroy") == [(0.0, 0, None, None)]


def test_remove_of_an_agent_not_in_the_population_is_an_error():
    m = walker_model()

    def go(main):
        a = main.walkers.add()
        main.walkers.remove(a)
        main.walkers.remove(a)

    at_start(m, go)
    with pytest.raises(SimError, match="walkers: Walker#0 is not in it"):
        m.run(until=1)


def test_iteration_is_creation_order_and_random_uses_the_replication_rng():
    m = walker_model()
    picks = []

    def go(main):
        for _ in range(5):
            main.walkers.add()
        main.walkers.remove(next(x for x in main.walkers if x.id == 2))
        picks.append([a.id for a in main.walkers])
        picks.append([main.walkers.random().id for _ in range(20)])

    at_start(m, go)
    m.run(until=1)
    first = list(picks)
    picks.clear()
    m.run(until=1)
    assert picks == first
    assert first[0] == [0, 1, 3, 4]
    assert set(first[1]) <= {0, 1, 3, 4} and len(set(first[1])) > 1


def test_random_of_an_empty_population_is_none():
    m = walker_model()
    got = []
    at_start(m, lambda main: got.append(main.walkers.random()))
    m.run(until=1)
    assert got == [None]


def test_size_and_init_create_agents_at_the_start_of_every_replication():
    m = walker_model(size=3, init={"route": lambda i: f"R{i}", "speed": lambda i, rng: 1 + i})
    r = m.run(until=1, replications=2)
    for rep in (0, 1):
        got = [(e, d["attrs"]["route"], d["attrs"]["speed"]) for t, k, e, b, p, d in
               [(*x[:5], json.loads(x[5])) for x in rows(r, ("create",), rep=rep)]]
        assert got == [(0, "R0", 1), (1, "R1", 2), (2, "R2", 3)]


def test_main_params_vars_functions_and_populations_by_name():
    m = Model(seed=1)
    m.param("multiplier", 2.0)
    m.var("count", 0)
    m.var("seen", [], traced=False)

    def bump(main, by):
        main.count += by * main.multiplier
        main.seen.append(by)
        return main.count

    m.function(bump)
    got = []
    m.event("go", lambda main: got.append((main.bump(1), main.bump(2), list(main.seen), main.model is m)), at=1.0)
    r = m.run(until=2)
    assert got == [(2.0, 6.0, [1, 2], True)]
    assert [json.loads(d)["value"] for *_, d in rows(r, ("var",))] == [0, 2.0, 6.0]
    assert r.meta["graph"]["params"] == {"multiplier": 2.0}


def test_main_refuses_writing_a_param_or_an_undeclared_name():
    m = Model()
    m.param("k", 1)
    m.event("go", lambda main: setattr(main, "k", 2), at=0)
    with pytest.raises(SimError, match="main.k: a param is read-only"):
        m.run(until=1)
    m2 = Model()
    m2.var("count", 0)
    m2.event("go", lambda main: setattr(main, "cuont", 2), at=0)
    with pytest.raises(SimError, match="main has no variable 'cuont'"):
        m2.run(until=1)


def test_untraced_main_var_resets_every_replication():
    m = Model()
    m.var("seen", [], traced=False)
    got = []
    m.event("go", lambda main: (main.seen.append(1), got.append(len(main.seen))), at=0)
    m.run(until=1, replications=3)
    assert got == [1, 1, 1]


def test_names_are_unique_across_main_elements_blocks_and_pools():
    from vz.blocks import Sink
    m = Model()
    m.param("a", 1)
    for make in (lambda: m.var("a", 0), lambda: m.var("a", [], traced=False), lambda: m.param("a", 2),
                 lambda: m.population("a", Walker), lambda: m.event("a", lambda main: None),
                 lambda: m.function(lambda main: None, name="a"), lambda: m.add(Sink("a"))):
        with pytest.raises(ValueError, match="duplicate"):
            make()
    with pytest.raises(ValueError, match="is a name main already has"):
        m.param("now", 1)


def test_population_needs_an_agent_type():
    from vz import Entity
    with pytest.raises(TypeError, match="an Agent subclass"):
        Model().population("p", Entity)


def test_a_model_with_no_agent_elements_has_the_graph_it_had():
    from vz.blocks import Sink, Source
    m = Model()
    m.add(Source("s", 1.0, limit=1))
    m.add(Sink("k"))
    m.connect(m.blocks["s"].out, m.blocks["k"].inp)
    assert set(m.run(until=2).meta["graph"]) == {"blocks", "connections", "pools", "vars"}


def test_graph_lists_populations():
    m = walker_model()
    assert m.run(until=1).meta["graph"]["populations"] == [{"name": "walkers", "agent": "Walker"}]
