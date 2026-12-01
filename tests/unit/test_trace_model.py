import pytest

from vz import Model
from vz.core import trace


def stable_fn():
    pass


def test_recorder_rejects_unknown_kind():
    rec = trace.Recorder()
    with pytest.raises(ValueError):
        rec.add(0, 0, 0.0, "teleport", 1, "a", None, None, None, None)


def test_table_and_parquet_roundtrip_keep_metadata(tmp_path):
    rec = trace.Recorder()
    rec.add(0, 0, 1.5, "create", 7, "src", None, None, None, {"x": 1})
    table = rec.table({"until": 10, "hello": "world"})
    assert table.schema.names == ["rep", "seq", "t", "kind", "entity", "block", "port", "resource", "unit", "data"]
    path = tmp_path / "t.parquet"
    trace.write(table, path)
    back = trace.read(path)
    assert trace.meta(back) == {"until": 10, "hello": "world"}
    assert list(trace.rows(back)) == [(0, 0, 1.5, "create", 7, "src", None, None, None, '{"x": 1}')]


def test_dumps_names_callables_stably():
    assert trace.dumps({"f": stable_fn}) == '{"f": "test_trace_model.stable_fn"}'


def test_empty_model_runs():
    r = Model(seed=3).run(until=10, replications=2)
    assert r.trace.num_rows == 0
    m = r.meta
    assert (m["seed"], m["until"], m["replications"], m["warmup"]) == (3, 10, 2, 0.0)
    assert m["graph"] == {"blocks": [], "connections": [], "pools": [], "vars": []}


def test_run_validates_arguments():
    with pytest.raises(ValueError):
        Model().run(until=10, warmup=10)
    with pytest.raises(ValueError):
        Model().run(until=10, replications=0)
