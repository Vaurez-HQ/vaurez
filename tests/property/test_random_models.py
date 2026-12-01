"""Hypothesis over random model recipes. The conftest hook checks every invariant on every run."""
import os

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from recipes import build, recipes
from vz.stats import per_rep

# Part D overnight run: VZ_HYP_EXAMPLES=5000 VZ_HYP_UNTIL=200 VZ_HYP_DEPTH=3 VZ_HYP_WIDTH=4
RUN = dict(until=float(os.environ.get("VZ_HYP_UNTIL", 60)), replications=2)


@settings(max_examples=int(os.environ.get("VZ_HYP_EXAMPLES", 200)), deadline=None,
          suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])
@given(recipe=recipes, seed=st.integers(0, 2**16))
def test_random_models(recipe, seed):
    m = build(recipe, seed)
    r = m.run(**RUN)  # no exception from a valid recipe; invariants via conftest
    assert r.trace.equals(build(recipe, seed).run(**RUN).trace, check_metadata=True)
    last = per_rep(r.trace)[-1]  # live block state is the last replication's
    for b in m.blocks.values():
        assert last[("block", b.id, "entries")] - last[("block", b.id, "exits")] == len(b.contents), b.id
