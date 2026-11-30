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


BY_MODEL = """
from vz import Entity, Model, traced
from vz.blocks import Service, Sink, Source
from vz.resources import ResourcePool


class Job(Entity):
    kind = traced("a")


model = Model(seed=1)
p = model.add(ResourcePool("crew", 2, unit_attrs=lambda i: {"team": "red" if i else "blue"}))
src = model.add(Source("src", 1.0, entity=lambda rng: Job(kind=rng.choice("ab"))))
svc = model.add(Service("svc", p, 1.5))
model.connect(src.out, svc.inp)
model.connect(svc.out, model.add(Sink("k")).inp)
"""


def test_run_by_prints_grouped_tables(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text(BY_MODEL)
    main(["run", str(path), "--until", "50", "--reps", "2", "--by", "kind", "--by", "team"])
    text = capsys.readouterr().out
    for word in ("by kind", "mean_wait svc", "pool by team", "crew red", "crew blue"):
        assert word in text


def test_run_time_of_day_bins(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text(BY_MODEL)
    main(["run", str(path), "--until", "40", "--period", "20", "--bin", "10", "--sl", "0.5"])
    text = capsys.readouterr().out
    for word in ("time of day", "service_level", "arrivals", "bin start"):
        assert word in text
    with pytest.raises(SystemExit, match="go together"):
        main(["run", str(path), "--until", "40", "--period", "20"])


def test_run_prints_vars_and_custom_fields(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text("""
from vz import Model
from vz.blocks import Custom
model = Model()
stock = model.var("stock", 3)
def tick(block):
    yield block.env.timeout(1.0)
    stock.add(2)
    model.emit({"n": 7}, block=block)
model.add(Custom("c", None, inputs=0, outputs=0, start=tick))
""")
    main(["run", str(path), "--until", "5"])
    text = capsys.readouterr().out
    assert "vars" in text and "stock" in text and "custom row fields" in text and "c n" in text


def test_run_prints_the_stations_table(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text(BY_MODEL)
    main(["run", str(path), "--until", "20"])
    text = capsys.readouterr().out
    for word in ("stations", "preemptions", "starved", "blocked"):
        assert word in text


def test_counts_are_integers_with_separators_and_zero_visit_reps_are_skipped(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text("""
from vz import Model
from vz.blocks import Custom, SelectOutput, Sink, Source
model = Model()
src = model.add(Source("src", 0.001))
sel = model.add(SelectOutput("sel", choose=lambda e, b: 1 if b.model.rep == 1 and e.id == 0 else 0, n=2))
model.connect(src.out, sel.inp)
model.connect(sel.outs[0], model.add(Sink("k")).inp)
model.connect(sel.outs[1], model.add(Sink("rare")).inp)
model.add(Custom("clock", None, inputs=0, outputs=0))
""")
    main(["run", str(path), "--until", "12.3456", "--reps", "2"])
    text = capsys.readouterr().out
    assert "12,345" in text and "e+04" not in text
    assert "(1/2)" in text  # rare: visited in one replication of two
    assert "clock" not in text.split("resource pools")[0].split("system")[0]


def test_report_accepts_out(tmp_path, monkeypatch):
    from vz import Model
    from vz.blocks import Sink, Source
    m = Model()
    m.connect(m.add(Source("src", 1.0, limit=2)).out, m.add(Sink("k")).inp)
    t = tmp_path / "t.parquet"
    m.run(until=5).write(t)
    monkeypatch.setattr("webbrowser.open", lambda *a: None)
    main(["report", str(t), "--out", str(tmp_path / "r.html"), "--no-open"])
    assert (tmp_path / "r.html").exists()
