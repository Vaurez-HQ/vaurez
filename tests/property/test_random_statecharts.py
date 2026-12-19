"""Hypothesis over random statecharts: composite states, branches, finals, every trigger but
arrival, messages, conditions, removals and additions in entry actions. The conftest hook checks
every invariant (each state row names a leaf of its chart); a seed gives the same trace twice;
the state counts at the end add up to the population (statecharts, stage 1)."""
import os

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vz import Agent, Model, branch, final, state, statechart, transition, var
from vz.stats import per_rep

# condition and message transitions only go forward in ORDER, and times are above 0, so no model
# here loops at one time (a zero-time loop is the user's error, caught by the row limit; unit tested)
ORDER = ["S0", "C0", "C1", "S1", "S2", "Y", "F"]
TRIGGERS = ["timeout", "rate", "message", "condition"]
EFFECTS = ["none", "send", "send_all", "remove", "add", "count"]

recipes = st.fixed_dictionaries({
    "composite": st.booleans(), "branch": st.booleans(), "final": st.booleans(),
    "transitions": st.lists(st.tuples(st.sampled_from(ORDER), st.sampled_from(ORDER), st.sampled_from(TRIGGERS),
                                      st.floats(0.1, 3.0), st.booleans()), min_size=1, max_size=8),
    "effects": st.dictionaries(st.sampled_from(ORDER), st.sampled_from(EFFECTS), max_size=4),
    "size": st.integers(0, 5), "rate": st.floats(0.1, 2.0),
})


def build(r, seed):
    have = {"S0", "S1", "S2"} | ({"C0", "C1"} if r["composite"] else set()) | ({"Y"} if r["branch"] else set()) \
        | ({"F"} if r["final"] else set())

    def effect(name):
        kind = r["effects"].get(name, "none")

        def act(self):
            if kind == "send":
                self.send("m", self.population.random())
            elif kind == "send_all":
                self.send("m", self.population)
            elif kind == "remove":
                self.population.remove(self)
            elif kind == "add" and len(self.population) < 20:
                self.population.add()
            elif kind == "count":
                self.n += 1
        return act

    states = [state("S0", initial="C0", on_enter=effect("S0")) if r["composite"] else state("S0", on_enter=effect("S0"))]
    if r["composite"]:
        states += [state("C0", parent="S0", on_enter=effect("C0")), state("C1", parent="S0", on_enter=effect("C1"))]
    states += [state("S1", on_enter=effect("S1"), on_exit=effect("S1")), state("S2", on_enter=effect("S2"))]
    if r["branch"]:
        states.append(branch("Y"))
    if r["final"]:
        states.append(final("F", on_enter=effect("F")))
    ts = []
    for src, dst, trig, x, guarded in r["transitions"]:
        if src not in have or dst not in have or src in ("Y", "F"):
            continue
        if trig in ("condition", "message") and (ORDER.index(dst) <= ORDER.index(src) or src == "S0" and dst[0] == "C"):
            continue  # S0 to its own child leaves and enters S0 again, where the same trigger holds
        guard = (lambda self: self.n % 2 == 0) if guarded and trig != "condition" else None
        value = {"timeout": x, "rate": x, "message": "m", "condition": lambda self, x=x: self.n >= x}[trig]
        internal = src == dst and trig in ("timeout", "rate")
        if src == dst and not internal:
            continue
        ts.append(transition(src, dst, guard=guard, internal=internal, **{trig: value}))
    if r["branch"]:
        ts += [transition("Y", "S1", condition=lambda self: self.n % 3 == 0), transition("Y", "S2", default=True)]

    class Bot(Agent):
        n = var(0)
        sc = statechart(initial="S0", states=states, transitions=ts)

    m = Model(seed=seed)
    m.population("bots", Bot, size=r["size"])
    m.event("poke", lambda main: main.send("m", main.bots.random()) if len(main.bots) else None, rate=r["rate"])
    m.event("grow", lambda main: len(main.bots) < 20 and main.bots.add(), rate=r["rate"] / 2)
    return m


RUN = dict(until=float(os.environ.get("VZ_HYP_UNTIL", 30)), replications=2)


@settings(max_examples=int(os.environ.get("VZ_HYP_EXAMPLES", 100)), deadline=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(recipe=recipes, seed=st.integers(0, 2**16))
def test_random_statecharts(recipe, seed):
    m = build(recipe, seed)
    r = m.run(**RUN)
    assert r.trace.equals(build(recipe, seed).run(**RUN).trace, check_metadata=True)
    last = per_rep(r.trace)[-1]
    leaves = r.meta["graph"]["statecharts"]["Bot"]["sc"]
    assert sum(last[("population", "bots", f"sc.{s}.final")] for s in leaves) == last[("population", "bots", "final_size")]
