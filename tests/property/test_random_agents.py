"""Hypothesis over random agent models: populations, moves, removals, events, scheduled calls.
The conftest hook checks every invariant on every run; a seed gives the same trace twice."""
import os

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vz import Agent, Model, event, param, var
from vz.space import Space
from vz.stats import per_rep

PLACES = ["a", "b", "c", "d"]
actions = st.lists(st.sampled_from(["walk", "walk_paths", "walk_point", "jump", "stop", "remove", "add", "tick"]),
                   min_size=1, max_size=6)
recipes = st.fixed_dictionaries({
    "size": st.integers(0, 4),
    "rate": st.floats(0.05, 3.0),
    "speed": st.floats(0.5, 20.0),
    "every": st.floats(0.1, 5.0),
    "actions": actions,
    "life": st.floats(0.0, 10.0),
})


def build(r, seed):
    acts = r["actions"]

    class Bot(Agent):
        speed = param(r["speed"])
        steps = var(0)
        tick = event("act", every=r["every"], first=r["every"] / 2)

        def act(self):
            kind = acts[self.steps % len(acts)]
            self.steps += 1
            if kind == "walk":
                self.move_to(self.rng.choice(PLACES))
            elif kind == "walk_paths":  # over the paths only from on them: off them is refused
                on = self.at if not self.moving else None
                self.move_to(self.rng.choice(PLACES), via="paths" if on is not None and len(on) != 3 else "straight")
            elif kind == "walk_point":
                self.move_to((self.rng.uniform(0, 10), self.rng.uniform(0, 10)))
            elif kind == "jump":
                self.jump_to(self.rng.choice(PLACES))
            elif kind == "stop":
                self.stop()
            elif kind == "remove":
                self.main.bots.remove(self)
            elif kind == "add" and len(self.main.bots) < 30:
                self.main.bots.add(at=self.rng.choice(PLACES))
            elif kind == "tick":
                self.tick.restart(self.rng.uniform(0, 2))

        def on_arrival(self):
            self.main.arrivals += 1

    m = Model(seed=seed)
    sp = m.space = Space()
    for p, (x, y) in zip(PLACES, [(0, 0), (10, 0), (10, 10), (0, 10)]):
        sp.point(p, x, y)
    for a, b in zip(PLACES, PLACES[1:] + PLACES[:1]):
        sp.path(a, b)
    m.var("arrivals", 0)
    m.population("bots", Bot, size=r["size"], init={"at": "a"})

    def arrive(main):
        b = main.bots.add(at=main.rng.choice(PLACES))
        if r["life"]:
            b.after(r["life"], lambda: b in main.bots and main.bots.remove(b))

    m.event("arrive", arrive, rate=r["rate"])
    return m


RUN = dict(until=float(os.environ.get("VZ_HYP_UNTIL", 40)), replications=2)


@settings(max_examples=int(os.environ.get("VZ_HYP_EXAMPLES", 100)), deadline=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(recipe=recipes, seed=st.integers(0, 2**16))
def test_random_agent_models(recipe, seed):
    m = build(recipe, seed)
    r = m.run(**RUN)
    assert r.trace.equals(build(recipe, seed).run(**RUN).trace, check_metadata=True)
    last = per_rep(r.trace)[-1]
    if ("population", "bots", "final_size") in last:
        assert last[("population", "bots", "final_size")] == len(m.populations["bots"])
