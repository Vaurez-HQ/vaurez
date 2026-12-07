"""The editor server: open, check, save. It never runs the document's code."""
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vz.cli import main
from vz.serve.edit import check, create_app

ROOT = Path(__file__).parents[2]
MM1 = json.loads((ROOT / "examples/mm1.vz.json").read_text())
URL = "http://127.0.0.1:8766"


def client(root):
    return TestClient(create_app(Path(root), None), base_url=URL)


F = {"file": "m.vz.json"}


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
    j = client(mm1.parent).get("/api/model", params=F).json()
    assert j["doc"] == MM1 and j["problems"] == [] and j["name"] == "m.vz.json" and j["file"] == "m.vz.json"
    assert j["ports"]["queue"] == {"inputs": ["inp"], "outputs": ["out"]}
    assert "Source" in j["catalog"]["types"] and j["stamp"]


def test_open_a_missing_path_is_an_empty_model(tmp_path):
    path = tmp_path / "new.vz.json"
    j = client(tmp_path).get("/api/model", params={"file": "new.vz.json"}).json()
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
    assert client(tmp_path).post("/api/check", json=bad).json() == out


def test_save_round_trip(mm1):
    c = client(mm1.parent)
    j = c.get("/api/model", params=F).json()
    j["doc"]["name"] = "renamed é"
    r = c.put("/api/model", params=F, json={"doc": j["doc"], "stamp": j["stamp"]})
    assert r.status_code == 200
    again = c.get("/api/model", params=F).json()
    assert again["doc"] == j["doc"] and again["stamp"] == r.json()["stamp"]
    assert "é" in mm1.read_text(encoding="utf-8") and mm1.read_text().endswith("}\n")
    assert [p.name for p in mm1.parent.iterdir()] == ["m.vz.json"]  # no temporary file left
    main(["run", str(mm1), "--until", "50"])


def test_save_a_new_file_and_one_with_problems(tmp_path):
    path = tmp_path / "new.vz.json"
    c = client(tmp_path)
    broken = {"vz_model": 1, "blocks": [{"id": "a", "type": "Nope"}]}
    assert c.put("/api/model", params={"file": "new.vz.json"}, json={"doc": broken, "stamp": None}).status_code == 200
    assert json.loads(path.read_text()) == broken


def test_a_stale_stamp_writes_nothing(mm1):
    c = client(mm1.parent)
    j = c.get("/api/model", params=F).json()
    mm1.write_text(json.dumps({**MM1, "name": "theirs"}))
    r = c.put("/api/model", params=F, json={"doc": j["doc"], "stamp": "1"})
    assert r.status_code == 409
    assert json.loads(mm1.read_text())["name"] == "theirs"
    assert c.put("/api/model", params=F, json={"doc": j["doc"], "stamp": None}).status_code == 409  # it appeared
    assert c.put("/api/model", params=F, json={"doc": j["doc"], "stamp": "1", "force": True}).status_code == 200
    assert json.loads(mm1.read_text())["name"] == "mm1"


@pytest.mark.parametrize("body", [{"doc": [], "stamp": None}, {"stamp": None}, [], {"doc": {"a": float("nan")}}])
def test_save_refuses_what_is_not_a_document(tmp_path, body):
    path = tmp_path / "x.vz.json"
    r = client(tmp_path).put("/api/model", params={"file": "x.vz.json"}, content=json.dumps(body),
                             headers={"content-type": "application/json"})
    assert r.status_code == 422 and not path.exists()


def test_another_origin_is_refused(mm1):
    c = client(mm1.parent)
    j = c.get("/api/model", params=F).json()
    for origin in ("http://evil.example", "null"):
        r = c.put("/api/model", params=F, json={"doc": {}, "stamp": j["stamp"]}, headers={"origin": origin})
        assert r.status_code == 403
        assert c.get("/api/model", params=F, headers={"origin": origin}).status_code == 403
        assert c.get("/api/files", headers={"origin": origin}).status_code == 403
        assert c.post("/api/rename", json={"from": "m.vz.json", "to": "n.vz.json"}, headers={"origin": origin}).status_code == 403
    assert json.loads(mm1.read_text()) == MM1
    assert c.get("/api/model", params=F, headers={"origin": URL}).status_code == 200
    assert c.get("/api/model", params=F, headers={"host": "evil.example"}).status_code == 400


def test_a_file_that_breaks_after_start_is_reported(mm1):
    c = client(mm1.parent)
    mm1.write_text("{not json")
    r = c.get("/api/model", params=F)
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
    r = client(tmp_path).post("/api/preview", json={"dist": "expo", "args": [3]})
    assert r.status_code == 200 and 2.7 < r.json()["mean"] < 3.3


def test_check_reads_code_as_lines():
    assert wheres(doc(code=["a = 1", "def f(:", "b = 2"])) == {"code: line 2"}
    assert wheres(doc(code=["a = 1", 2])) == {"code"}
    assert wheres(doc(code=["a = 1", "b = 2"], notes="hello")) == set()


# The folder: every request names its file, and nothing outside the folder is reachable.

def tree(path):
    return {p: (p.read_bytes() if p.is_file() else None) for p in sorted(path.rglob("*"))}


@pytest.fixture
def folder(tmp_path):
    """A root with mm1 in it, and beside the root a model it must never reach."""
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "m.vz.json").write_text(json.dumps(MM1))
    (outside / "x.vz.json").write_text(json.dumps(MM1))
    (root / "link.vz.json").symlink_to(outside / "x.vz.json")
    (root / "linkdir").symlink_to(outside)
    (root / ".git").mkdir()
    (root / ".git" / "x.vz.json").write_text(json.dumps(MM1))
    (root / "notes.txt").write_text("{}")
    return root


BAD = ["../outside/x.vz.json", "OUTSIDE", "link.vz.json", "linkdir/x.vz.json", ".git/x.vz.json",
       "sub/../../outside/x.vz.json", "notes.txt", "m.json", "", ".x.vz.json", "sub/.d/x.vz.json", "a\x00.vz.json"]


@pytest.mark.parametrize("route", ["get", "put", "create", "stamp", "rename_from", "rename_to"])
@pytest.mark.parametrize("bad", BAD)
def test_a_name_outside_the_folder_is_refused(folder, route, bad):
    if bad == "OUTSIDE":
        bad = str(folder.parent / "outside" / "x.vz.json")  # an absolute path
    c = client(folder)
    before = tree(folder.parent)
    body = {"doc": {"vz_model": 1}, "stamp": None, "force": True}
    r = {"get": lambda: c.get("/api/model", params={"file": bad}),
         "put": lambda: c.put("/api/model", params={"file": bad}, json=body),
         "create": lambda: c.put("/api/model", params={"file": bad}, json={**body, "create": True}),
         "stamp": lambda: c.get("/api/stamp", params={"file": bad}),
         "rename_from": lambda: c.post("/api/rename", json={"from": bad, "to": "new.vz.json"}),
         "rename_to": lambda: c.post("/api/rename", json={"from": "m.vz.json", "to": bad})}[route]()
    assert r.status_code == 400, r.text
    assert tree(folder.parent) == before


def test_the_file_list(folder):
    sub = folder / "sub" / "deep"
    sub.mkdir(parents=True)
    (sub / "a.vz.json").write_text(json.dumps({**MM1, "name": "Shop"}))
    (folder / "broken.vz.json").write_text("{not json")
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "n.vz.json").write_text("{}")
    for i, name in enumerate(["broken.vz.json", "m.vz.json", "sub/deep/a.vz.json"]):
        os.utime(folder / name, (1_000_000 + i, 1_000_000 + i))
    j = client(folder).get("/api/files").json()
    assert j["root"] == str(folder.resolve())
    assert [(f["file"], f["name"]) for f in j["files"]] == [
        ("sub/deep/a.vz.json", "Shop"), ("m.vz.json", "mm1"), ("broken.vz.json", "broken")]
    assert j["files"][0]["modified"] == 1_000_002


def test_create_refuses_a_file_that_exists_and_makes_folders(mm1):
    c = client(mm1.parent)
    new = {"vz_model": 1, "name": "new", "blocks": [], "connections": []}
    r = c.put("/api/model", params=F, json={"doc": new, "stamp": None, "create": True})
    assert r.status_code == 409 and json.loads(mm1.read_text()) == MM1
    r = c.put("/api/model", params={"file": "a/b/new.vz.json"}, json={"doc": new, "stamp": None, "create": True})
    assert r.status_code == 200 and r.json()["stamp"]
    assert json.loads((mm1.parent / "a/b/new.vz.json").read_text()) == new


def test_rename(mm1):
    c = client(mm1.parent)
    r = c.post("/api/rename", json={"from": "m.vz.json", "to": "sub/n.vz.json"})
    assert r.status_code == 200 and r.json()["file"] == "sub/n.vz.json"
    moved = mm1.parent / "sub/n.vz.json"
    assert not mm1.exists() and json.loads(moved.read_text()) == MM1
    assert r.json()["stamp"] == c.get("/api/stamp", params={"file": "sub/n.vz.json"}).json()["stamp"]
    assert c.post("/api/rename", json={"from": "m.vz.json", "to": "x.vz.json"}).status_code == 404
    mm1.write_text("{}")
    assert c.post("/api/rename", json={"from": "m.vz.json", "to": "sub/n.vz.json"}).status_code == 409
    assert mm1.read_text() == "{}" and json.loads(moved.read_text()) == MM1
    assert c.post("/api/rename", json={"from": "m.vz.json"}).status_code == 422


def test_stamp_follows_the_disk(mm1):
    c = client(mm1.parent)
    assert c.get("/api/stamp", params={"file": "new.vz.json"}).json() == {"stamp": None}
    first = c.get("/api/stamp", params=F).json()["stamp"]
    assert first == c.get("/api/model", params=F).json()["stamp"]
    mm1.write_text(json.dumps({**MM1, "name": "theirs"}))
    os.utime(mm1, ns=(1, 1))
    assert c.get("/api/stamp", params=F).json()["stamp"] not in (None, first)


def test_two_files_saved_in_turn_do_not_cross(mm1):
    c = client(mm1.parent)
    a = c.get("/api/model", params=F).json()
    b = c.get("/api/model", params={"file": "b.vz.json"}).json()
    assert b["stamp"] is None and b["file"] == "b.vz.json"
    r1 = c.put("/api/model", params=F, json={"doc": {**a["doc"], "name": "A"}, "stamp": a["stamp"]})
    r2 = c.put("/api/model", params={"file": "b.vz.json"}, json={"doc": {**b["doc"], "name": "B"}, "stamp": None})
    assert r1.status_code == r2.status_code == 200
    assert json.loads(mm1.read_text())["name"] == "A"
    assert json.loads((mm1.parent / "b.vz.json").read_text())["name"] == "B"


@pytest.fixture
def served(tmp_path, monkeypatch):
    """`vz edit` up to uvicorn: what it would serve, and what it would open."""
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html></html>")
    monkeypatch.setattr("vz.serve.edit.STATIC", static)
    seen = {}
    monkeypatch.setattr("uvicorn.run", lambda app, host, port: seen.update(app=app))
    monkeypatch.setattr("vz.cli.threading.Timer", lambda delay, f, args: type("T", (), {"start": lambda self: seen.update(url=args[0])})())
    return seen


def test_edit_a_folder_or_no_path(mm1, served, monkeypatch):
    main(["edit", str(mm1.parent), "--open", "--port", "9002"])
    files = TestClient(served["app"], base_url=URL).get("/api/files").json()
    assert files["root"] == str(mm1.parent.resolve()) and [f["file"] for f in files["files"]] == ["m.vz.json"]
    assert served["url"] == "http://127.0.0.1:9002/"
    monkeypatch.chdir(mm1.parent)
    main(["edit"])
    assert TestClient(served["app"], base_url=URL).get("/api/files").json()["root"] == str(mm1.parent.resolve())


def test_edit_a_file_opens_it(mm1, served):
    main(["edit", str(mm1), "--open"])
    assert served["url"] == "http://127.0.0.1:8766/?file=m.vz.json"
    assert TestClient(served["app"], base_url=URL).get("/api/files").json()["root"] == str(mm1.parent.resolve())
    with pytest.raises(SystemExit) as e:
        main(["edit", str(mm1.parent / "m.json")])
    assert ".vz.json" in str(e.value)


def test_a_folder_named_like_a_model_is_not_a_model(tmp_path):
    (tmp_path / "d.vz.json").mkdir()
    (tmp_path / "d.vz.json" / "keep.txt").write_text("x")
    c = client(tmp_path)
    assert c.get("/api/model", params={"file": "d.vz.json"}).status_code == 400
    assert c.post("/api/rename", json={"from": "d.vz.json", "to": "e.vz.json"}).status_code == 400
    assert (tmp_path / "d.vz.json" / "keep.txt").exists() and not (tmp_path / "e.vz.json").exists()


@pytest.mark.parametrize("file", ["a" * 300 + ".vz.json", "m.vz.json/under.vz.json"])
def test_a_name_the_disk_refuses_is_a_400(tmp_path, file):
    (tmp_path / "m.vz.json").write_text(json.dumps(doc()))
    c = client(tmp_path)
    assert c.get("/api/model", params={"file": file}).status_code == 400
    assert c.get("/api/stamp", params={"file": file}).status_code == 400
    assert c.put("/api/model", params={"file": file}, json={"doc": doc(), "stamp": None, "force": True}).status_code == 400
    assert json.loads((tmp_path / "m.vz.json").read_text()) == doc()


def test_open_names_the_folder(mm1):
    assert client(mm1.parent).get("/api/model", params={"file": mm1.name}).json()["root"] == str(mm1.parent.resolve())


# A model's pictures: uploaded into, and served from, the model's own folder and nowhere else.
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def test_a_picture_is_uploaded_beside_the_model_and_served_back(mm1):
    c = client(mm1.parent)
    r = c.post("/api/picture", params={**F, "name": "plan.png"}, content=PNG)
    assert r.status_code == 200 and r.json() == {"name": "plan.png", "bytes": len(PNG)}
    assert (mm1.parent / "plan.png").read_bytes() == PNG
    got = c.get("/api/picture", params={**F, "name": "plan.png"})
    assert got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"
    assert c.get("/api/picture", params={**F, "name": "other.png"}).status_code == 404
    assert not [p.name for p in mm1.parent.iterdir() if p.name.startswith(".vz-")]  # no temp file left


def test_a_picture_in_a_sub_folder_goes_beside_its_model(tmp_path):
    (tmp_path / "ward").mkdir()
    (tmp_path / "ward" / "m.vz.json").write_text(json.dumps(MM1))
    c = client(tmp_path)
    assert c.post("/api/picture", params={"file": "ward/m.vz.json", "name": "a.webp"}, content=PNG).status_code == 200
    assert (tmp_path / "ward" / "a.webp").exists() and not (tmp_path / "a.webp").exists()


@pytest.mark.parametrize("name", ["plan.exe", "plan", "plan.png.html", "../plan.png", "sub/plan.png", "sub\\plan.png", ".plan.png", "",
                                  "/etc/plan.png", "plan.png\x00.txt", "m.vz.json"])
def test_a_picture_name_that_is_not_one_is_refused_and_nothing_is_written(mm1, name):
    c = client(mm1.parent)
    before = sorted(p.name for p in mm1.parent.iterdir())
    assert c.post("/api/picture", params={**F, "name": name}, content=PNG).status_code == 400
    assert c.get("/api/picture", params={**F, "name": name}).status_code == 400
    assert sorted(p.name for p in mm1.parent.iterdir()) == before and not (mm1.parent.parent / "plan.png").exists()


def test_a_picture_needs_a_model_file_in_the_folder(mm1):
    c = client(mm1.parent)
    assert c.post("/api/picture", params={"file": "../m.vz.json", "name": "a.png"}, content=PNG).status_code == 400
    assert c.post("/api/picture", params={"file": "notes.txt", "name": "a.png"}, content=PNG).status_code == 400


def test_a_picture_that_is_a_link_out_of_the_folder_is_refused(mm1, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.png"
    outside.write_bytes(b"secret")
    (mm1.parent / "plan.png").symlink_to(outside)
    c = client(mm1.parent)
    assert c.get("/api/picture", params={**F, "name": "plan.png"}).status_code == 400
    assert c.post("/api/picture", params={**F, "name": "plan.png"}, content=PNG).status_code == 400
    assert outside.read_bytes() == b"secret"


def test_a_picture_too_big_or_empty_is_refused(mm1, monkeypatch):
    import vz.serve.edit as edit
    monkeypatch.setattr(edit, "MAX_PICTURE", 32)
    c = client(mm1.parent)
    assert c.post("/api/picture", params={**F, "name": "big.png"}, content=PNG).status_code == 413
    assert c.post("/api/picture", params={**F, "name": "none.png"}, content=b"").status_code == 422
    assert not (mm1.parent / "big.png").exists() and not (mm1.parent / "none.png").exists()


def test_an_svg_is_served_inert(mm1):
    c = client(mm1.parent)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert c.post("/api/picture", params={**F, "name": "plan.svg"}, content=svg).status_code == 200
    got = c.get("/api/picture", params={**F, "name": "plan.svg"})
    assert got.headers["content-type"].startswith("image/svg+xml")
    assert "sandbox" in got.headers["content-security-policy"] and "default-src 'none'" in got.headers["content-security-policy"]
    assert got.headers["x-content-type-options"] == "nosniff"
