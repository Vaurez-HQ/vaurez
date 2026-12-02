"""Running a model from the editor: a child process per run, then the replay and the report on it."""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vz.core import trace
from vz.serve import runner
from vz.serve.edit import create_app

ROOT = Path(__file__).parents[2]
MM1 = json.loads((ROOT / "examples/mm1.vz.json").read_text())
URL = "http://127.0.0.1:8766"


def doc(**top):
    return {**json.loads(json.dumps(MM1)), **top}


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path, None)
    yield TestClient(app, base_url=URL)
    app.state.runs.close()


def finish(client, timeout=30):
    """Ask until the run has ended (a test may wait; the page asks the same way)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        status = client.get("/api/run").json()
        if status["state"] != "running":
            return status
        time.sleep(0.05)
    raise AssertionError("the run did not end")


def run(client, d):
    r = client.post("/api/run", json={"doc": d, "file": "sub/m.vz.json"})  # the file names the trace download
    assert r.status_code == 200 and r.json()["state"] == "running"
    return finish(client)


def lines(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def write(tmp_path, d):
    path = tmp_path / "d.vz.json"
    path.write_text(json.dumps(d))
    return str(path)


def test_on_rep_is_called_as_each_replication_starts():
    from vz.cli import load_model
    seen = []
    a = load_model(str(ROOT / "examples/mm1.py")).run(until=50, replications=3, on_rep=seen.append).trace
    assert seen == [0, 1, 2]
    assert a.to_pylist() == load_model(str(ROOT / "examples/mm1.py")).run(until=50, replications=3).trace.to_pylist()


def test_runner_writes_the_trace_and_reports(tmp_path, capsys):
    out = tmp_path / "t.parquet"
    d = doc(run={"until": 200, "replications": 2}, code="print('hello from the model')")
    assert runner.main([write(tmp_path, d), str(out)]) == 0
    said = lines(capsys)  # the model's own print is not among the lines
    assert said[:2] == [{"rep": 0, "reps": 2}, {"rep": 1, "reps": 2}] and said[2]["done"] is True
    table = trace.read(out)
    assert table.num_rows == said[2]["rows"] and trace.meta(table)["until"] == 200
    from vz import modelfile
    assert table.to_pylist() == modelfile.build(d).run(until=200, replications=2).trace.to_pylist()


def test_runner_reports_problems_and_errors(tmp_path, capsys):
    out = tmp_path / "t.parquet"
    bad = doc()
    bad["blocks"][2]["capacity"] = -1  # passes the static check, refused by the constructor
    assert runner.main([write(tmp_path, bad), str(out)]) == 1
    assert lines(capsys)[-1]["problems"][0]["where"] == "server"
    boom = doc()
    boom["blocks"][2]["delay"] = {"code": "lambda *a: 1 / 0"}
    assert runner.main([write(tmp_path, boom), str(out)]) == 1
    last = lines(capsys)[-1]
    assert last["error"].startswith("ZeroDivisionError") and last["node"] == "server"
    loose = doc()
    del loose["connections"][2]
    assert runner.main([write(tmp_path, loose), str(out)]) == 1
    assert lines(capsys)[-1] == {"error": "SimError: server.out is not connected", "node": "server"}
    assert not out.exists()


def test_a_run_then_the_replay_the_report_and_the_trace(client, tmp_path):
    assert client.get("/api/run").json() == {"state": "idle", "id": 0, "replay_of": None}
    for url in ("/api/meta", "/api/run/report", "/api/run/trace", "/api/state?rep=0&t=1"):
        assert client.get(url).status_code == 404
    status = run(client, doc(run={"until": 300, "replications": 2}))
    assert status["state"] == "done" and status["id"] == 1 and status["rows"] > 100 and status["elapsed"] > 0
    meta = client.get("/api/meta").json()
    assert meta["reps"] == [0, 1] and meta["end"] == 300
    assert client.get("/api/state", params={"rep": 1, "t": 150}).json()["state"]["t"] <= 150
    assert "queue" in client.get("/api/series", params={"rep": 0, "t0": 0, "t1": 300, "points": 10}).json()["contents"]
    report = client.get("/api/run/report")
    assert report.status_code == 200 and "<html" in report.text.lower() and "queue" in report.text
    got = client.get("/api/run/trace")
    assert got.status_code == 200 and 'filename="m.parquet"' in got.headers["content-disposition"]
    (tmp_path / "got.parquet").write_bytes(got.content)
    assert trace.read(tmp_path / "got.parquet").num_rows == status["rows"]
    # a second run replaces the first
    again = run(client, doc(run={"until": 100}))
    assert again["id"] == 2 and client.get("/api/meta").json()["end"] == 100
    assert "until=100" in client.get("/api/run/report").text.replace(" ", "") or "100" in client.get("/api/run/report").text


def test_a_failed_run_says_why_and_keeps_the_last_good_one(client):
    assert run(client, doc(run={"until": 100}))["state"] == "done"
    bad = doc()
    bad["blocks"][2]["capacity"] = -1
    status = run(client, bad)
    assert status["state"] == "failed" and status["problems"][0]["where"] == "server"
    boom = doc()
    boom["blocks"][2]["delay"] = {"code": "lambda *a: 1 / 0"}
    status = run(client, boom)
    assert status["state"] == "failed" and status["node"] == "server" and "ZeroDivisionError" in status["error"]
    crash = doc(code="import os\nos._exit(7)")
    status = run(client, crash)
    assert status["state"] == "failed" and "exit code 7" in status["error"]
    assert client.get("/api/meta").json()["end"] == 100  # the replay still shows the run that worked


def test_cancel_and_one_run_at_a_time(client):
    forever = doc(run={"until": 1e12})
    assert client.post("/api/run", json={"doc": forever}).json()["state"] == "running"
    assert client.post("/api/run", json={"doc": forever}).status_code == 409
    time.sleep(0.3)
    assert client.get("/api/run").json()["state"] == "running"
    assert client.delete("/api/run").json()["state"] == "cancelled"
    time.sleep(0.3)
    assert client.get("/api/run").json() == {"state": "cancelled", "id": 1, "replay_of": None}
    assert client.get("/api/meta").status_code == 404
    assert client.delete("/api/run").json()["state"] == "cancelled"  # nothing to cancel: no error
    assert run(client, doc(run={"until": 50}))["state"] == "done"


def test_a_model_that_never_returns_can_be_cancelled(client):
    stuck = doc(code="while True:\n    pass")
    assert client.post("/api/run", json={"doc": stuck}).json()["state"] == "running"
    time.sleep(0.5)
    assert client.get("/api/run").json()["state"] == "running"  # the server still answers
    assert client.delete("/api/run").json()["state"] == "cancelled"


@pytest.mark.parametrize("body", [None, [], {"doc": 3}, {}])
def test_run_refuses_what_is_not_a_document(client, body):
    assert client.post("/api/run", json=body).status_code == 422


def test_run_from_another_origin_is_refused(client):
    assert client.post("/api/run", json={"doc": doc()}, headers={"origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/run").json()["state"] == "idle"


def test_the_status_names_the_file_the_kept_run_came_from(client):
    assert client.get("/api/run").json()["replay_of"] is None
    client.post("/api/run", json={"doc": doc(run={"until": 20}), "file": "sub/a.vz.json"})
    assert finish(client)["replay_of"] == "sub/a.vz.json"
