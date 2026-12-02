import json

import pytest

from vz.cli import main

MM1 = json.load(open("examples/mm1.vz.json"))


def write(tmp_path, doc):
    path = tmp_path / "m.vz.json"
    path.write_text(json.dumps(doc))
    return str(path)


def test_run_a_model_file(capsys):
    main(["run", "examples/mm1.vz.json", "--until", "200"])
    text = capsys.readouterr().out
    for word in ("arrivals", "queue", "server", "done", "throughput"):
        assert word in text


def test_run_defaults_from_the_file(tmp_path, capsys):
    path = write(tmp_path, {**MM1, "run": {"until": 77, "replications": 2}})
    main(["run", path])
    assert "until=77.0 reps=2 warmup=0.0" in capsys.readouterr().out


def test_flags_win_over_the_file(tmp_path, capsys):
    path = write(tmp_path, {**MM1, "run": {"until": 77, "replications": 2}})
    main(["run", path, "--until", "55"])
    assert "until=55.0 reps=2 warmup=0.0" in capsys.readouterr().out


def test_python_models_keep_their_defaults(capsys):
    main(["run", "examples/mm1.py"])
    assert "until=1000.0 reps=1 warmup=0.0" in capsys.readouterr().out


def test_a_bad_file_lists_every_problem(tmp_path, capsys):
    doc = {**MM1, "blocks": [*MM1["blocks"], {"id": "x", "type": "Nope"}, {"id": "y", "type": "Nada"}]}
    path = write(tmp_path, doc)
    with pytest.raises(SystemExit) as e:
        main(["run", path])
    msg = str(e.value.code)
    lines = msg.splitlines()
    assert lines[0] == f"{path}:"
    assert any(l.startswith("  ") and "Nope" in l for l in lines[1:])
    assert any(l.startswith("  ") and "Nada" in l for l in lines[1:])
    assert "Traceback" not in msg + capsys.readouterr().err
