import copy

import pytest
from fastapi.testclient import TestClient

from vz.serve.app import create_app
from vz.serve.state import Index, apply, new_state


@pytest.fixture(scope="module")
def client(clinic):
    return TestClient(create_app(clinic, None))


def test_meta(client, clinic):
    j = client.get("/api/meta").json()
    assert j["reps"] == [0, 1]
    assert j["end"] == j["meta"]["until"]


def test_state_roundtrip(client, clinic):
    idx = Index(clinic, rep=1)
    t = idx.end / 2
    j = client.get("/api/state", params={"rep": 1, "t": t}).json()
    s = j["state"]
    for r in j["rows"]:
        apply(s, tuple(r))
    want = new_state(idx.meta)
    for r in idx.rows:
        if r[1] > t:
            break
        apply(want, r)
    assert s == want


def test_state_clamps_t(client, clinic):
    j = client.get("/api/state", params={"rep": 0, "t": -5}).json()
    # t<0 clamps to 0; the t=0 setup rows (capacity etc.) still apply on top of the empty snapshot
    assert j["state"]["seq"] == -1 and all(r[1] == 0 for r in j["rows"])
    idx = Index(clinic, rep=0)
    j = client.get("/api/state", params={"rep": 0, "t": 1e12}).json()
    assert j["rows"][-1] == list(idx.rows[-1])


def test_missing_rep_404(client):
    for url in ["/api/state?rep=7&t=1", "/api/series?rep=7&t0=0&t1=1", "/api/entity/1?rep=7"]:
        r = client.get(url)
        assert r.status_code == 404 and "rep 7 has no rows" in r.json()["detail"]


def test_ws_pulls_in_order(client, clinic):
    n = Index(clinic, rep=0).rows[-1][0]
    with client.websocket_connect("/ws/rows") as ws:
        ws.send_json({"rep": 0, "after_seq": -1, "count": 1000})
        a = ws.receive_json()
        ws.send_json({"rep": 0, "after_seq": a["rows"][-1][0], "count": 1000})
        b = ws.receive_json()
        assert b["rows"][0][0] == a["rows"][-1][0] + 1
        assert len(a["rows"]) == 1000 and not a["done"]
        ws.send_json({"rep": 0, "after_seq": n, "count": 1000})
        c = ws.receive_json()
        assert c == {"rows": [], "done": True}


def test_ws_bad_message_keeps_connection(client):
    with client.websocket_connect("/ws/rows") as ws:
        ws.send_json({"rep": "x"})
        assert "error" in ws.receive_json()
        ws.send_json({"rep": 0, "after_seq": -1, "count": 5})
        assert len(ws.receive_json()["rows"]) == 5


def test_series_points_bounds(client):
    r = client.get("/api/series", params={"rep": 0, "t0": 0, "t1": 10, "points": 0})
    assert r.status_code == 422


def test_ws_non_json_keeps_connection(client):
    with client.websocket_connect("/ws/rows") as ws:
        ws.send_text("not json {")
        assert "error" in ws.receive_json()
        ws.send_json({"rep": 0, "after_seq": -1, "count": 5})
        assert len(ws.receive_json()["rows"]) == 5
