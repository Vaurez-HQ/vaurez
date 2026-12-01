import pytest

from vz.cli import load_model, main
from vz.core import trace


def test_serve_bad_trace():
    with pytest.raises(SystemExit) as e:
        main(["serve", "nope.parquet"])
    assert str(e.value).startswith("vz: nope.parquet")


@pytest.fixture
def small_trace(tmp_path):
    path = tmp_path / "t.parquet"
    trace.write(load_model("examples/mm1.py").run(until=50).trace, path)
    return path


def test_serve_no_ui_build(small_trace, tmp_path, monkeypatch):
    monkeypatch.setattr("vz.serve.app.STATIC", tmp_path / "empty")
    with pytest.raises(SystemExit) as e:
        main(["serve", str(small_trace)])
    assert "npm --prefix ui" in str(e.value)


def test_serve_runs_uvicorn(small_trace, tmp_path, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html></html>")
    monkeypatch.setattr("vz.serve.app.STATIC", static)
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, *, host, port: calls.append((host, port)))
    main(["serve", str(small_trace)])
    assert calls == [("127.0.0.1", 8765)]


def test_serve_refuses_infinite_until(tmp_path):
    import math
    from vz import Model, dist
    from vz.blocks import Sink, Source
    from vz.core import trace
    m = Model(seed=1)
    m.connect(m.add(Source("s", dist.expo(1.0))).out, m.add(Sink("k")).inp)
    tbl = m.run(until=5).trace
    md = trace.meta(tbl)
    md["until"] = math.inf
    path = tmp_path / "inf.jsonl"
    trace.write(tbl.replace_schema_metadata({"vz": trace.dumps(md)}), path)
    with pytest.raises(SystemExit) as e:
        main(["serve", str(path)])
    assert str(e.value).startswith("vz: ")
