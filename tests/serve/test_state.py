import copy
from collections import Counter

import pytest

from vz import stats
from vz.core import trace
from vz.serve.state import Index, apply, new_state


def linear(index, t):
    s = new_state(index.meta)
    for r in index.rows:
        if r[1] > t:
            break
        apply(s, r)
    return s


def at(idx, t):
    snap, rest = idx.state_at(t)
    s = copy.deepcopy(snap)
    for r in rest:
        apply(s, r)
    return s


@pytest.mark.parametrize("name", ["clinic", "assembly", "hospital"])
def test_snapshot_plus_rows_equals_linear_replay(name, request):
    idx = Index(request.getfixturevalue(name), rep=1, every=997)
    assert len(idx.snapshots) > 1
    for t in [0.0, idx.rows[1500][1], idx.end / 3, idx.end / 2, idx.end]:
        assert at(idx, t) == linear(idx, t)


def test_state_at_includes_all_rows_at_t(assembly):
    idx = Index(assembly, rep=0, every=997)
    last_t = idx.rows[-1][1]
    t = next(t for t, n in Counter(r[1] for r in idx.rows).items() if n >= 3 and t < last_t)
    snap, rest = idx.state_at(t)
    last = rest[-1][0] if rest else snap["seq"]
    assert all(r[1] <= t for r in rest)
    assert idx.rows[last][1] == t and idx.rows[last + 1][1] > t


def test_counts_match_stats(hospital):
    idx = Index(hospital, rep=0)
    t = idx.end / 2
    s = at(idx, t)
    for b in idx.meta["graph"]["blocks"]:
        expect = [lvl for tt, lvl in stats.levels(hospital, b["id"], 0) if tt <= t][-1]
        assert sum(1 for w in s["where"].values() if w == b["id"]) == expect
    for p in idx.meta["graph"]["pools"]:
        busy = [v for tt, v in stats.pool_levels(hospital, p["id"], 0)["busy"] if tt <= t][-1]
        assert len(s["pools"][p["id"]]["busy"]) == busy


def test_batch_members_have_no_dot(assembly):
    idx = Index(assembly, rep=0)
    found = False
    for i in range(1, 51):
        s = at(idx, idx.end * i / 50)
        for w in s["where"].values():
            if isinstance(w, list):
                found = True
                assert w[0] == "batch" and isinstance(s["where"][str(w[1])], str)
    assert found


def test_index_end_is_until(clinic):
    assert Index(clinic, rep=0).end == trace.meta(clinic)["until"]


def test_empty_rep_raises(clinic):
    with pytest.raises(KeyError, match="rep 7 has no rows"):
        Index(clinic, rep=7)


def test_state_out_matches_series_out(hospital):
    from vz.serve.series import series
    from vz.serve.state import Index, apply, new_state
    idx = Index(hospital, 0)
    s = new_state(idx.meta)
    for r in idx.rows:
        apply(s, r)
    last = series(hospital, 0, 0, idx.end, 2)["out"]
    assert s["out"] == {b: v[-1] for b, v in last.items()} and s["out"]
