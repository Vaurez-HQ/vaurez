import pytest

from vz.cli import main
from vz.core import trace

from test_cli import MODEL


def example_traces():
    import runpy
    return [runpy.run_path(f"examples/{name}.py")["model"].run(until=until, replications=2).trace
            for name, until in (("assembly", 600), ("clinic", 2000))]


def test_parquet_jsonl_roundtrip_keeps_table_and_metadata(tmp_path):
    for i, tbl in enumerate(example_traces()):
        pq_path, jl_path = tmp_path / f"t{i}.parquet", tmp_path / f"t{i}.jsonl"
        trace.write(tbl, pq_path)
        trace.write(trace.read(pq_path), jl_path)
        back = trace.read(jl_path)
        assert back.equals(tbl, check_metadata=True)


def test_jsonl_roundtrip_covers_every_kind(tmp_path):
    rec = trace.Recorder()
    for i, k in enumerate(sorted(trace.KINDS)):
        rec.add(0, i, float(i), k, i if i % 2 else None, "b", None, "p" if i % 3 else None,
                2**40 if k == "seize" else None, {"x": i} if i % 2 else None)
    tbl = rec.table({"until": 1.0, "note": "ü"})
    trace.write(tbl, tmp_path / "k.jsonl")
    assert trace.read(tmp_path / "k.jsonl").equals(tbl, check_metadata=True)


def test_unknown_suffix_raises(tmp_path):
    tbl = trace.Recorder().table({})
    with pytest.raises(ValueError):
        trace.write(tbl, tmp_path / "t.csv")
    with pytest.raises(ValueError):
        trace.read(tmp_path / "t.csv")


def test_run_out_jsonl(tmp_path):
    path = tmp_path / "m.py"
    path.write_text(MODEL)
    out = tmp_path / "t.jsonl"
    main(["run", str(path), "--until", "50", "--reps", "2", "--out", str(out)])
    assert out.read_text().startswith('{"vz_meta"')
    assert trace.meta(trace.read(out))["replications"] == 2
