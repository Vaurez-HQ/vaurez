"""Part D: bad trace files, odd ids, and what goes into the trace. Ledger: docs/adversarial/findings.md."""
import json
import math

import pyarrow.parquet as pq
import pytest

from helpers import chain
from vz import Entity, Model, SimError, traced
from vz.blocks import Delay, Queue, Sink, Source
from vz.cli import main

ODD = ["src", "<script>alert(1)</script>", "[bold red]x[/]", "ünï cödé 名前", "a b\nc", "Sink \"k\" & 'q'"]


def odd_model():
    m = Model()
    chain(m, Source(ODD[0], 1, limit=20), Delay(ODD[1], 2), Queue(ODD[2]), Delay(ODD[3], 1, capacity=1),
          Delay(ODD[4], 0.5), Sink(ODD[5]))
    return m


@pytest.fixture
def traces(tmp_path):
    r = odd_model().run(100)
    r.write(tmp_path / "odd.parquet")
    r.write(tmp_path / "odd.jsonl")
    good = (tmp_path / "odd.parquet").read_bytes()
    (tmp_path / "trunc.parquet").write_bytes(good[: len(good) // 2])
    (tmp_path / "garbage.parquet").write_bytes(b"not parquet" * 10)
    (tmp_path / "empty.parquet").write_bytes(b"")
    lines = (tmp_path / "odd.jsonl").read_text().splitlines()
    (tmp_path / "badmeta.jsonl").write_text("{not json\n" + "\n".join(lines[1:]) + "\n")
    (tmp_path / "nometa.jsonl").write_text("\n".join(lines[1:]) + "\n")
    (tmp_path / "badrow.jsonl").write_text("\n".join(lines[:5] + ['{"rep": 0}'] + lines[5:]) + "\n")
    t = pq.read_table(tmp_path / "odd.parquet")
    pq.write_table(t.replace_schema_metadata(None), tmp_path / "plain.parquet")
    meta = json.loads(t.schema.metadata[b"vz"])
    pq.write_table(t.replace_schema_metadata({"vz": json.dumps({**meta, "version": "0.0.1"})}), tmp_path / "old.parquet")
    pq.write_table(t.drop_columns(["unit"]), tmp_path / "oldschema.parquet")
    return tmp_path


def test_odd_ids_round_trip(traces):
    from vz.core import trace
    a, b = trace.read(traces / "odd.parquet"), trace.read(traces / "odd.jsonl")
    assert a.equals(b)
    assert set(ODD) <= set(a.column("block").to_pylist())


def test_report_escapes_odd_ids(traces):
    main(["report", str(traces / "odd.parquet"), "--no-open", "-o", str(traces / "r.html")])
    html = (traces / "r.html").read_text()
    assert "<script>alert(1)</script>" not in html


@pytest.mark.xfail(strict=True, reason="D14: block ids are read as rich markup ('[/]' crashes, '[red]' restyles)")
@pytest.mark.parametrize("cmd", [["trace", "--summary"], ["trace"]])
def test_cli_prints_markup_like_ids_verbatim(traces, cmd, tmp_path, capsys):
    m = Model()
    chain(m, Source("s", 1, limit=3), Delay("[/]", 1), Sink("[red]k"))
    m.run(10).write(tmp_path / "mk.parquet")
    main([cmd[0], str(tmp_path / "mk.parquet"), *cmd[1:]])
    out = capsys.readouterr().out
    assert "[/]" in out and "[red]k" in out


@pytest.mark.xfail(strict=True, reason="D15: a bad or missing trace file gives a Python traceback")
@pytest.mark.parametrize("name", ["trunc.parquet", "garbage.parquet", "empty.parquet", "badmeta.jsonl",
                                  "nometa.jsonl", "badrow.jsonl", "plain.parquet", "missing.parquet", "x.txt"])
@pytest.mark.parametrize("cmd", [["trace", "--summary"], ["report", "--no-open"]])
def test_bad_trace_file_is_a_one_line_error(traces, name, cmd):
    with pytest.raises(SystemExit) as ei:
        main([cmd[0], str(traces / name), *cmd[1:]])
    assert name in str(ei.value)


@pytest.mark.xfail(strict=True, reason="D16: a trace from another vz version or schema is not checked")
@pytest.mark.parametrize("name", ["old.parquet", "oldschema.parquet"])
def test_trace_from_another_version_is_flagged(traces, name):
    with pytest.raises(SystemExit, match="version|schema"):
        main(["report", str(traces / name), "--no-open", "-o", str(traces / "o.html")])


class Tagged(Entity):
    tag = traced(0)


def run_with_tag(value):
    m = Model()
    chain(m, Source("s", 1, limit=1, entity=Tagged), Delay("d", 1, on_enter=lambda e, b: setattr(e, "tag", value)),
          Sink("k"))
    return m.run(5)


@pytest.mark.xfail(strict=True, reason="D12: non-JSON values are stored by repr, with memory addresses")
def test_non_json_attr_value_is_refused():
    with pytest.raises(SimError, match="tag"):
        run_with_tag(object())


@pytest.mark.xfail(strict=True, reason="D13: NaN and Infinity are written as bare tokens, which is not JSON")
@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_trace_data_is_strict_json(value):
    def strict(s):
        raise ValueError(f"non-JSON constant {s}")
    for d in run_with_tag(value).trace.column("data").to_pylist():
        if d is not None:
            json.loads(d, parse_constant=strict)


@pytest.mark.xfail(strict=True, reason="D13: a var accepts NaN")
def test_var_refuses_nan():
    m = Model()
    v = m.var("x")
    chain(m, Source("s", 1, limit=1), Delay("d", 1, on_enter=lambda e, b: setattr(v, "value", math.nan)), Sink("k"))
    with pytest.raises((TypeError, ValueError, SimError)):
        m.run(5)
