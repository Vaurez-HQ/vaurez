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
