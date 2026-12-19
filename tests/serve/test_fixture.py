"""ui/src/__fixtures__/*.json pin Python `apply` for the TypeScript port.

Regenerate with: VZ_WRITE_FIXTURE=1 uv run pytest tests/serve/test_fixture.py
"""
import copy
import json
import os
from pathlib import Path

from vz import Model, dist
from vz.blocks import Delay, Sink, Source
from vz.cli import load_model
from vz.serve.state import Index, apply, new_state

DIR = Path(__file__).parents[2] / "ui/src/__fixtures__"
KINDS = {"create", "enter", "exit", "batch", "unbatch", "destroy", "drop", "block", "unblock",
         "seize", "release", "fail", "repair", "capacity", "var", "gate", "move"}


def _drops():
    m = Model(seed=1)
    s = m.add(Source("a", dist.expo(1.0)))
    d = m.add(Delay("d", dist.expo(3.0), capacity=1, on_full="drop"))
    k = m.add(Sink("k"))
    m.connect(s.out, d.inp)
    m.connect(d.out, k.inp)
    return m.run(until=200).trace


def _agents():
    """Agents that stand at places and points, walk straight and over paths, jump, stop, and leave."""
    from vz import Agent, var
    from vz.space import Space

    class Bot(Agent):
        step = var(0)

        def on_startup(self):
            self.to_c()

        def halt(self):  # stop part way, then go on to c
            self.stop()
            self.to_c()

        def to_c(self):  # over the paths from a place; straight from a point off them
            self.move_to("c", via="paths" if isinstance(self.at, str) else "straight")

        def on_arrival(self):
            self.step += 1
            kind = self.step % 4
            if kind == 1:
                self.move_to((self.rng.uniform(0, 10), self.rng.uniform(0, 10)))
                if self.rng.random() < 0.5:
                    self.after(0.5, self.halt)
            elif kind == 2:
                self.jump_to("a")
                self.move_to("b")
            elif kind == 3:
                self.to_c()
            else:
                self.main.bots.remove(self)

    m = Model(seed=4)
    sp = m.space = Space(speed=2.0)
    for id, x, y in (("a", 0, 0), ("b", 10, 0), ("c", 10, 10)):
        sp.point(id, x, y)
    sp.path("a", "b")
    sp.path("b", "c")
    m.population("bots", Bot, size=2, init={"at": "a"})
    m.event("arrive", lambda main: main.bots.add(at=(main.rng.uniform(0, 10), 5.0)), rate=0.3)
    m.event("nudge", lambda main: next((b.stop() for b in main.bots if b.moving), None), every=7.0)  # stops one
    return m.run(until=800).trace


def _charts():
    """Statecharts: a small Bass, and cells that pass a composite state to a final one that removes them."""
    import runpy
    from vz import Agent, final, state, statechart, transition

    class Cell(Agent):
        sc = statechart(initial="A", states=[
            state("A"), state("B", initial="B1"), state("B1", parent="B"), state("B2", parent="B"),
            final("Gone", on_enter=lambda self: self.population.remove(self))], transitions=[
            transition("A", "B", rate=0.5), transition("B1", "B2", timeout=1.0), transition("B", "Gone", rate=0.2)])

    m = runpy.run_path("examples/dogfood/bass.py")["make"](n=40, seed=3)
    m.population("cells", Cell, size=5)
    m.event("more", lambda main: main.cells.add(), rate=0.5)
    return m.run(until=30).trace


def _data():
    """Data elements of every kind, on Main and on agents that come and go; an Output of None."""
    from vz import Agent, output, statistics

    class Bot(Agent):
        s = statistics(continuous=True)
        o = output(value=lambda self: None if self.id % 2 else self.now - self.created_at)

        def on_startup(self):
            self.s.add(self.rng.random())
            self.after(self.rng.expovariate(0.5), lambda: self in self.main.bots and self.main.bots.remove(self))

    m = Model(seed=4)
    m.dataset("d", value=lambda main: len(main.bots), every=0.5)
    m.dataset("pts", keep=3)
    m.histogram_data("h", bins=4)
    m.output("left", value=lambda main: len(main.bots))
    m.population("bots", Bot, size=2)
    m.event("arrive", lambda main: (main.bots.add(), main.h.add(main.rng.random()), main.pts.add(main.now, 1.0)), rate=1.5)
    return m.run(until=12).trace


def _build(table, n, every):
    idx = Index(table, 0)
    rows, s, states = idx.rows[:n], new_state(idx.meta), []
    for i, r in enumerate(rows):
        apply(s, r)
        if i % every == every - 1:
            states.append(copy.deepcopy(s))
    assert len(rows) == n
    text = json.dumps({"meta": idx.meta, "rows": rows, "states": states, "every": every},
                      sort_keys=True, allow_nan=False)
    return text, {r[2] for r in rows}


def test_fixtures_match_apply(assembly, clinic):
    inventory = load_model("examples/dogfood/inventory_sS.py").run(until=500, replications=1).trace
    cases = {
        "assembly": (assembly, 5000, 1000),
        "clinic": (clinic, 1200, 400),
        "inventory": (inventory, 1000, 500),
        "drops": (_drops(), 800, 400),
        "floor": (load_model("examples/dogfood/hospital_floor.py").run(until=600, replications=1).trace, 1500, 500),
        "kanjurmarg": (load_model("examples/dogfood/kanjurmarg.py").run(until=2, replications=1).trace, 1200, 400),
        "agents": (_agents(), 600, 200),
        "charts": (_charts(), 180, 60),
        "data": (_data(), 136, 34),  # every row, the Outputs at the end included
    }
    seen = set()
    for name, (table, n, every) in cases.items():
        text, kinds = _build(table, n, every)
        seen |= kinds
        path = DIR / f"{name}.json"
        if os.environ.get("VZ_WRITE_FIXTURE"):
            DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        assert path.exists() and path.read_text() == text, f"{name} fixture stale: rerun with VZ_WRITE_FIXTURE=1"
    assert KINDS <= seen, f"fixtures miss kinds {KINDS - seen}"


def test_space_fixture_matches_the_engine():
    """ui/src/__fixtures__/space.json pins the geometry the page shares with Python: every place's
    anchor, and points along the walks of real move rows."""
    from vz.space import Space
    result = load_model("examples/dogfood/hospital_floor.py").run(until=400, replications=1)
    doc = result.meta["graph"]["space"]
    sp = Space.from_json(doc)
    walks, seen = [], set()
    for r in result.trace.to_pylist():
        if r["kind"] != "move":
            continue
        d = json.loads(r["data"])
        key = (json.dumps(d["from"]), d["to"])
        if key in seen:
            continue
        seen.add(key)
        start = d["from"] if isinstance(d["from"], str) else (d["from"]["path"], d["from"]["at"])
        at = [list(sp.xy(sp.reached(start, d["paths"], d["to"], d["length"] * f))) for f in (0.0, 0.25, 0.5, 0.9, 1.0)]
        walks.append({"from": d["from"], "to": d["to"], "paths": d["paths"], "length": d["length"], "at": at})
    # a walk begun part way along a path, both ways, which the hospital never does
    for start, to in ((("p4", 7.0), "lab"), (("p4", 7.0), "door"), (("p10", 5.0), "exit")):
        paths, length = sp.route(start, to)
        at = [list(sp.xy(sp.reached(start, paths, to, length * f))) for f in (0.0, 0.25, 0.5, 0.9, 1.0)]
        walks.append({"from": {"path": start[0], "at": start[1]}, "to": to, "paths": paths, "length": length, "at": at})
    text = json.dumps({"space": doc, "anchors": {id: list(p.anchor) for id, p in sp.places.items()}, "walks": walks},
                      sort_keys=True, allow_nan=False)
    path = DIR / "space.json"
    if os.environ.get("VZ_WRITE_FIXTURE"):
        path.write_text(text)
    assert path.exists() and path.read_text() == text, "space fixture stale: rerun with VZ_WRITE_FIXTURE=1"
    assert len(walks) >= 8
