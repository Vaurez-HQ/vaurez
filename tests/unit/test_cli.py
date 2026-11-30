import pytest

from vz.cli import main, sparkline
from vz.core import trace

MODEL = """
from vz import Model, dist
from vz.blocks import Delay, Queue, Sink, Source

model = Model(seed=1)
src = model.add(Source("src", dist.expo(2.0)))
q = model.add(Queue("q"))
s = model.add(Delay("s", dist.expo(1.0), capacity=1))
k = model.add(Sink("sink"))
model.connect(src.out, q.inp)
model.connect(q.out, s.inp)
model.connect(s.out, k.inp)
"""


def test_sparkline():
    assert sparkline([(0.0, 0), (5.0, 4)], until=10, width=4) == "▁▁██"
    assert sparkline([(0.0, 0)], until=10, width=3) == "▁▁▁"


def test_run_prints_summary_and_writes_trace(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text(MODEL)
    out = tmp_path / "t.parquet"
    main(["run", str(path), "--until", "200", "--reps", "3", "--out", str(out)])
    text = capsys.readouterr().out
    for word in ("src", "q", "sink", "throughput", "±"):
        assert word in text
    assert trace.meta(trace.read(out))["replications"] == 3


def test_run_requires_model_variable(tmp_path):
    path = tmp_path / "bad.py"
    path.write_text("x = 1\n")
    with pytest.raises(SystemExit):
        main(["run", str(path)])


POOL_MODEL = """
from vz import Model, dist
from vz.blocks import Service, Sink, Source
from vz.resources import ResourcePool

model = Model(seed=1)
docs = model.add(ResourcePool("doctors", 2))
src = model.add(Source("src", dist.expo(1.0)))
svc = model.add(Service("treat", docs, dist.expo(1.5)))
k = model.add(Sink("sink"))
model.connect(src.out, svc.inp)
model.connect(svc.out, k.inp)
"""


def test_run_prints_pool_table(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text(POOL_MODEL)
    main(["run", str(path), "--until", "200", "--reps", "2"])
    text = capsys.readouterr().out
    assert "resource pools" in text and "doctors" in text and "utilization" in text


def test_assembly_example_runs_with_open_column(capsys):
    main(["run", "examples/assembly.py", "--until", "1500", "--reps", "2"])
    text = capsys.readouterr().out
    for word in ("open", "qa_gate", "mean_in_batches", "cancelled"):
        assert word in text
