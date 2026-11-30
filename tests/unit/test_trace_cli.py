import json
from collections import Counter

from helpers import golden_model, kinds
from test_batching import line
from vz.blocks import Batch, Delay, Unbatch
from vz.cli import main


def saved(tmp_path, result, name="t.parquet"):
    path = tmp_path / name
    result.write(path)
    return str(path)


def jsonl(capsys, *argv):
    main(["trace", *argv, "--format", "jsonl"])
    return [json.loads(x) for x in capsys.readouterr().out.splitlines()]


def test_kind_filter_on_golden(tmp_path, capsys):
    path = saved(tmp_path, golden_model().run(until=10))
    rows = jsonl(capsys, path, "--kind", "block", "--kind", "unblock")
    assert [r["seq"] for r in rows] == [4, 8, 12, 16]


def test_block_and_time_filters_compose(tmp_path, capsys):
    path = saved(tmp_path, golden_model().run(until=10))
    rows = jsonl(capsys, path, "--block", "d", "--from", "3", "--to", "6")
    assert [(r["seq"], r["kind"]) for r in rows] == [(5, "exit"), (10, "enter"), (13, "exit"), (18, "enter")]


def test_entity_and_rep_filters(tmp_path, capsys):
    path = saved(tmp_path, golden_model().run(until=10, replications=2), "t.jsonl")
    rows = jsonl(capsys, path, "--entity", "1", "--rep", "1")
    assert {r["rep"] for r in rows} == {1}
    assert [r["seq"] for r in rows] == [3, 4, 8, 9, 10, 13, 14, 15]


def test_entity_follows_through_batches(tmp_path, capsys):
    path = saved(tmp_path, line(Batch("b", 3), Delay("d", 1.0), Unbatch("u")).run(until=10))
    member = jsonl(capsys, path, "--entity", "0")
    assert {r["entity"] for r in member} == {0, 3}  # its own rows plus the batch create naming it
    assert [r["kind"] for r in member if r["entity"] == 3] == ["create"]
    assert any(r["kind"] == "batch" and r["entity"] == 0 for r in member)
    batch = jsonl(capsys, path, "--entity", "3")
    named = [(r["kind"], r["entity"]) for r in batch if r["entity"] != 3]
    assert named == [("batch", 0), ("batch", 1), ("batch", 2), ("unbatch", 0), ("unbatch", 1), ("unbatch", 2)]


def test_entity_does_not_match_other_numbers(tmp_path, capsys):
    path = saved(tmp_path, line(Batch("b", 3), Unbatch("u"), n=12).run(until=20))
    # entities 10 and 11 have "1" in their text; only exact ids may match
    assert {r["entity"] for r in jsonl(capsys, path, "--entity", "1")} == {1, 3}


def test_summary_counts_match_kinds(tmp_path, capsys):
    r = golden_model().run(until=10)
    main(["trace", saved(tmp_path, r), "--summary"])
    out = capsys.readouterr().out
    for kind, n in Counter(kinds(r)).items():
        assert any(line.split()[:2] == [kind, str(n)] for line in out.replace("│", " ").splitlines()), kind


def test_limit(tmp_path, capsys):
    path = saved(tmp_path, golden_model().run(until=10))
    assert len(jsonl(capsys, path, "--limit", "5")) == 5
    main(["trace", path, "--limit", "3"])
    assert "rows 3 of 22" in capsys.readouterr().out
