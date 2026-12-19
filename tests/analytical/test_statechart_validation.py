"""Statecharts against exact theory, at 99% on three fixed seeds each (never tuned): the Bass
acceptance items 1 and 2 (docs/dogfood/bass.md). In the test suite, so `vz validate` is unchanged."""
import json
import math
import statistics

import pytest

from vz import Agent, Model, param, state, statechart, transition
from vz.stats import per_rep, t_quantile


def covers(values, expect):
    n = len(values)
    half = t_quantile(0.995, n - 1) * statistics.stdev(values) / math.sqrt(n)
    return abs(statistics.fmean(values) - expect) <= half, (statistics.fmean(values), half, expect)


class Person(Agent):
    """Advertising only: Potential to Adopter at rate p."""
    p = param(0.1)
    adoption = statechart(initial="Potential", states=[state("Potential"), state("Adopter")],
                          transitions=[transition("Potential", "Adopter", rate=lambda self: self.p)])


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_advertising_only_adopters_are_binomial_in_mean(seed):
    n, p, reps, times = 100, 0.1, 400, (2.0, 5.0, 10.0)
    m = Model(seed=seed)
    m.population("people", Person, size=n)
    table = m.run(until=times[-1], replications=reps).trace
    adopted = [[0.0] * len(times) for _ in range(reps)]  # per replication, adopters at each time
    for r in table.select(["rep", "t", "kind", "data"]).to_pylist():
        if r["kind"] == "attr" and json.loads(r["data"]).get("adoption") == "Adopter":
            for k, t in enumerate(times):
                adopted[r["rep"]][k] += r["t"] <= t
    for k, t in enumerate(times):
        ok, got = covers([a[k] for a in adopted], n * (1 - math.exp(-p * t)))
        assert ok, (t, got)
    finals = [s[("population", "people", "adoption.Adopter.final")] for s in per_rep(table)]
    assert finals == [a[-1] for a in adopted]


class Flip(Agent):
    """A to B at rate a, back at rate b: a share b / (a + b) of the time in A."""
    sc = statechart(initial="A", states=[state("A"), state("B")],
                    transitions=[transition("A", "B", rate=1.0), transition("B", "A", rate=2.0)])


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_two_state_chain_time_share(seed):
    n, a, b = 20, 1.0, 2.0
    m = Model(seed=seed)
    m.population("flips", Flip, size=n)
    stats = per_rep(m.run(until=105.0, warmup=5.0, replications=50).trace)  # warmup: exp(-15) of the start left
    ok, got = covers([s[("population", "flips", "sc.A.mean")] for s in stats], n * b / (a + b))
    assert ok, got
