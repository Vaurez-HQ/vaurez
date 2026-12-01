import copy

import pytest
from fastapi.testclient import TestClient

from vz.serve.app import create_app
from vz.serve.state import Index, apply, new_state


H = {"host": "127.0.0.1:8765"}  # the websocket TestClient ignores base_url and sends Host: testserver


@pytest.fixture(scope="module")
def client(clinic):
    return TestClient(create_app(clinic, None), base_url="http://127.0.0.1:8765")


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
    with client.websocket_connect("/ws/rows", headers=H) as ws:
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
    with client.websocket_connect("/ws/rows", headers=H) as ws:
        ws.send_json({"rep": "x"})
        assert "error" in ws.receive_json()
        ws.send_json({"rep": 0, "after_seq": -1, "count": 5})
        assert len(ws.receive_json()["rows"]) == 5


def test_series_points_bounds(client):
    r = client.get("/api/series", params={"rep": 0, "t0": 0, "t1": 10, "points": 0})
    assert r.status_code == 422


def test_ws_non_json_keeps_connection(client):
    with client.websocket_connect("/ws/rows", headers=H) as ws:
        ws.send_text("not json {")
        assert "error" in ws.receive_json()
        ws.send_json({"rep": 0, "after_seq": -1, "count": 5})
        assert len(ws.receive_json()["rows"]) == 5


def test_meta_non_finite_header(tmp_path):
    import math
    from vz import Model, dist
    from vz.blocks import Delay, Sink, Source
    m = Model(seed=1)
    src, d, k = m.add(Source("s", dist.expo(1.0))), m.add(Delay("d", math.inf)), m.add(Sink("k"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    tbl = m.run(until=20).trace
    c = TestClient(create_app(tbl, None), base_url="http://127.0.0.1")
    r = c.get("/api/meta")
    assert r.status_code == 200
    assert "inf" in str(r.json()["meta"]["graph"]["blocks"])


def test_finite_helper():
    from vz.serve.app import finite
    assert finite({"a": [float("inf"), -float("inf"), float("nan"), 1.5]}) == {"a": ["inf", "-inf", "nan", 1.5]}


def test_one_index_for_concurrent_first_requests(clinic, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    import vz.serve.app as appmod
    builds = []
    real = appmod.Index

    def counting(t, rep):
        builds.append(rep)
        return real(t, rep)

    monkeypatch.setattr(appmod, "Index", counting)
    c = TestClient(create_app(clinic, None), base_url="http://127.0.0.1")
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda _: c.get("/api/state", params={"rep": 0, "t": 5}), range(4)))
    assert all(r.status_code == 200 for r in rs) and builds == [0]


def test_foreign_origin_refused(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/rows", headers={**H, "origin": "http://evil.example"}) as ws:
            ws.send_json({"rep": 0, "after_seq": -1, "count": 5})
            ws.receive_json()


def test_same_origin_and_no_origin_work(client):
    for headers in ({**H, "origin": "http://127.0.0.1:8765"}, H):
        with client.websocket_connect("/ws/rows", headers=headers) as ws:
            ws.send_json({"rep": 0, "after_seq": -1, "count": 5})
            assert len(ws.receive_json()["rows"]) == 5


def test_foreign_host_header_400(client):
    assert client.get("/api/meta", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/api/meta", headers={"host": "localhost:8765"}).status_code == 200
