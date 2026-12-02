"""The editor server: open, check, save. It never runs the document's code."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vz.cli import main
from vz.serve.edit import check, create_app

ROOT = Path(__file__).parents[2]
MM1 = json.loads((ROOT / "examples/mm1.vz.json").read_text())
URL = "http://127.0.0.1:8766"


def client(path):
    return TestClient(create_app(Path(path), None), base_url=URL)


@pytest.fixture
def mm1(tmp_path):
    path = tmp_path / "m.vz.json"
    path.write_text(json.dumps(MM1))
    return path


def doc(**top):
    return {**json.loads(json.dumps(MM1)), **top}


def wheres(d):
    return {p["where"] for p in check(d)["problems"]}


def test_open(mm1):
    j = client(mm1).get("/api/model").json()
    assert j["doc"] == MM1 and j["problems"] == [] and j["name"] == "m.vz.json"
    assert j["ports"]["queue"] == {"inputs": ["inp"], "outputs": ["out"]}
    assert "Source" in j["catalog"]["types"] and j["stamp"]


def test_open_a_missing_path_is_an_empty_model(tmp_path):
    path = tmp_path / "new.vz.json"
    j = client(path).get("/api/model").json()
    assert j["doc"] == {"vz_model": 1, "name": "new", "blocks": [], "connections": []}
    assert j["stamp"] is None and j["problems"] == [] and not path.exists()


def test_every_example_checks_clean():
    for path in ROOT.glob("examples/**/*.vz.json"):
        assert check(json.loads(path.read_text()))["problems"] == [], path.name


def test_check_finds_syntax_errors_without_running_code(tmp_path):
    flag = tmp_path / "ran"
    d = doc(code=f"open({str(flag)!r}, 'w')\ndef f(:\n")
    d["blocks"][2]["accept"] = {"code": "lambda e: ("}
    d["blocks"][1]["on_enter"] = {"code": f"open({str(flag)!r}, 'w')"}
    found = {p["where"]: p["message"] for p in check(d)["problems"]}
    assert set(found) == {"code: line 2", "server.accept"}
    assert all(m.startswith("SyntaxError") for m in found.values())
    assert not flag.exists()


def test_check_finds_connection_problems():
    d = doc()
    del d["connections"][2]
    assert wheres(d) == {"server.out"}
    d = doc()
    d["connections"][0]["out"] = "timeout_out"
    d["connections"][1]["in"] = "in7"
    d["connections"].append({"from": "server", "out": "out", "to": "queue", "in": "inp"})
    assert wheres(d) == {"connections[0].out", "arrivals.out", "connections[1].in", "connections[3]"}


def test_ports_follow_an_edit():
    d = doc()
    d["blocks"][1]["timeout"] = 5
    out = check(d)
    assert out["ports"]["queue"]["outputs"] == ["out", "timeout_out"]
    assert {p["where"]: p["message"] for p in out["problems"]} == {"queue.timeout_out": "not connected"}


@pytest.mark.parametrize("bad", [
    None, [], "x", 3, {}, {"blocks": 3}, {"blocks": [3, None, {"id": 5}, {"id": "a", "type": 9}]},
    {"vz_model": 1, "blocks": [{"id": "a", "type": "Queue", "accept": {"code": 5}}], "connections": [3, {"from": []}]},
    {"vz_model": 1, "pools": "x", "connections": {"a": 1}, "code": 7},
    {"vz_model": 1, "blocks": [{"id": "a", "type": "Queue"}], "connections": [{"from": "a", "out": ["x"], "to": "a", "in": {}}]},
    {"vz_model": 1, "code": "\x00"},
])
def test_check_never_raises(bad, tmp_path):
    out = check(bad)
    assert out["problems"] and isinstance(out["ports"], dict)
    assert client(tmp_path / "x.vz.json").post("/api/check", json=bad).json() == out


def test_save_round_trip(mm1):
    c = client(mm1)
    j = c.get("/api/model").json()
    j["doc"]["name"] = "renamed é"
    r = c.put("/api/model", json={"doc": j["doc"], "stamp": j["stamp"]})
    assert r.status_code == 200
    again = c.get("/api/model").json()
    assert again["doc"] == j["doc"] and again["stamp"] == r.json()["stamp"]
    assert "é" in mm1.read_text(encoding="utf-8") and mm1.read_text().endswith("}\n")
    assert [p.name for p in mm1.parent.iterdir()] == ["m.vz.json"]  # no temporary file left
    main(["run", str(mm1), "--until", "50"])


def test_save_a_new_file_and_one_with_problems(tmp_path):
    path = tmp_path / "new.vz.json"
    c = client(path)
    broken = {"vz_model": 1, "blocks": [{"id": "a", "type": "Nope"}]}
    assert c.put("/api/model", json={"doc": broken, "stamp": None}).status_code == 200
    assert json.loads(path.read_text()) == broken


def test_a_stale_stamp_writes_nothing(mm1):
    c = client(mm1)
    j = c.get("/api/model").json()
    mm1.write_text(json.dumps({**MM1, "name": "theirs"}))
    r = c.put("/api/model", json={"doc": j["doc"], "stamp": "1"})
    assert r.status_code == 409
    assert json.loads(mm1.read_text())["name"] == "theirs"
    assert c.put("/api/model", json={"doc": j["doc"], "stamp": None}).status_code == 409  # it appeared
    assert c.put("/api/model", json={"doc": j["doc"], "stamp": "1", "force": True}).status_code == 200
    assert json.loads(mm1.read_text())["name"] == "mm1"


@pytest.mark.parametrize("body", [{"doc": [], "stamp": None}, {"stamp": None}, [], {"doc": {"a": float("nan")}}])
def test_save_refuses_what_is_not_a_document(tmp_path, body):
    path = tmp_path / "x.vz.json"
    r = client(path).put("/api/model", content=json.dumps(body), headers={"content-type": "application/json"})
    assert r.status_code == 422 and not path.exists()


def test_another_origin_is_refused(mm1):
    c = client(mm1)
    j = c.get("/api/model").json()
    for origin in ("http://evil.example", "null"):
        r = c.put("/api/model", json={"doc": {}, "stamp": j["stamp"]}, headers={"origin": origin})
        assert r.status_code == 403
        assert c.get("/api/model", headers={"origin": origin}).status_code == 403
    assert json.loads(mm1.read_text()) == MM1
    assert c.get("/api/model", headers={"origin": URL}).status_code == 200
    assert c.get("/api/model", headers={"host": "evil.example"}).status_code == 400


def test_a_file_that_breaks_after_start_is_reported(mm1):
    c = client(mm1)
    mm1.write_text("{not json")
    r = c.get("/api/model")
    assert r.status_code == 422 and "cannot read a model" in r.json()["detail"]


def test_edit_refuses_a_file_it_cannot_open(tmp_path, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html></html>")
    monkeypatch.setattr("vz.serve.edit.STATIC", static)
    bad = tmp_path / "bad.vz.json"
    bad.write_text("[1, 2]")
    with pytest.raises(SystemExit) as e:
        main(["edit", str(bad)])
    assert "must hold a JSON object" in str(e.value)
    with pytest.raises(SystemExit) as e:
        main(["edit", str(tmp_path / "no_such_dir" / "m.vz.json")])
    assert "no such folder" in str(e.value)


def test_edit_runs_uvicorn(mm1, tmp_path, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html></html>")
    monkeypatch.setattr("vz.serve.edit.STATIC", static)
    seen = {}
    monkeypatch.setattr("uvicorn.run", lambda app, host, port: seen.update(host=host, port=port))
    main(["edit", str(mm1), "--port", "9001"])
    assert seen == {"host": "127.0.0.1", "port": 9001}


def test_edit_no_ui_build(mm1, tmp_path, monkeypatch):
    monkeypatch.setattr("vz.serve.edit.STATIC", tmp_path / "empty")
    with pytest.raises(SystemExit) as e:
        main(["edit", str(mm1)])
    assert "npm --prefix ui" in str(e.value)


def test_the_file_text_is_one_object_per_line():
    from vz.serve.edit import dumps
    text = dumps(MM1)
    assert json.loads(text) == MM1 and list(json.loads(text)) == list(MM1)
    assert '\n    {"id": "queue", "type": "Queue"},\n' in text and text.startswith('{\n  "vz_model": 1,\n')
    assert '"code": [\n    "a = 1",\n    "",\n    "b = \\"x\\""\n  ]' in dumps({"code": ["a = 1", "", 'b = "x"']})
    for d in ({}, {"blocks": []}, {"blocks": [1, "é"], "code": "a\nb"}):
        assert json.loads(dumps(d)) == d
    for path in ROOT.glob("examples/**/*.vz.json"):
        d = json.loads(path.read_text())
        assert json.loads(dumps(d)) == d


def test_preview_samples_the_engines_distribution(tmp_path):
    from vz.serve.edit import preview
    p = preview({"dist": "tri", "args": [10, 20, 40]})
    assert len(p["bins"]) == 24 and 1900 <= sum(p["bins"]) <= 2000 and p["lo"] >= 10 and p["hi"] <= 40
    assert 22 < p["mean"] < 24.7  # (10 + 20 + 40) / 3
    assert p == preview({"dist": "tri", "args": [10, 20, 40]})  # a fixed seed: the picture does not flicker
    assert preview({"dist": "const", "args": [5]})["bins"][0] == 2000
    assert preview({"dist": "empirical", "args": [[1, 2, 2]]})["mean"] > 1.5
    for bad in (5, None, "x", {"dist": "expo", "args": [0]}, {"dist": "uniform", "args": [1]},
                {"rate_schedule": [[0, 1]]}, {"dist": "normal", "args": [1e308, 1e308]}):
        assert set(preview(bad)) == {"error"} and preview(bad)["error"], bad
    r = client(tmp_path / "x.vz.json").post("/api/preview", json={"dist": "expo", "args": [3]})
    assert r.status_code == 200 and 2.7 < r.json()["mean"] < 3.3


def test_check_reads_code_as_lines():
    assert wheres(doc(code=["a = 1", "def f(:", "b = 2"])) == {"code: line 2"}
    assert wheres(doc(code=["a = 1", 2])) == {"code"}
    assert wheres(doc(code=["a = 1", "b = 2"], notes="hello")) == set()
