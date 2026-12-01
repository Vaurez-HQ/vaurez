import copy

from vz.core import trace
from vz.serve.series import entity_journey, sample, series
from vz.serve.state import Index, apply


def test_sample_step_hold():
    assert sample([(0, 0), (1, 3), (2, 1)], 0, 2, 5) == [0, 0, 3, 3, 1]


def test_series_contents_end_matches_state(hospital):
    idx = Index(hospital, rep=0)
    t1 = idx.end
    s = series(hospital, 0, 0, t1, 50)
    snap, rest = idx.state_at(t1)
    st = copy.deepcopy(snap)
    for r in rest:
        apply(st, r)
    assert s["contents"]
    for b, vals in s["contents"].items():
        assert vals[-1] == sum(1 for w in st["where"].values() if w == b)


def test_series_points_length(hospital):
    s = series(hospital, 0, 0, 100, 37)
    lists = [s["t"], *[v for k in ("contents", "busy", "capacity", "vars", "out") for v in s[k].values()]]
    assert s["busy"] and s["out"] and all(len(v) == 37 for v in lists)


def test_journey_one_rep(clinic):
    eid = next(r[4] for r in trace.rows(clinic) if r[0] == 1 and r[3] == "create")
    j = entity_journey(clinic, 1, eid)
    assert j and all(v["rep"] == 1 for v in j)
    blocks = {b["id"]: b["type"] for b in trace.meta(clinic)["graph"]["blocks"]}
    assert blocks[j[0]["block"]] == "Source"
