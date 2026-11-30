import pyarrow.compute as pc

from vz import Model, dist
from vz.blocks import Delay, Queue, SelectOutput, Sink, Source


def stochastic(seed=1):
    m = Model(seed=seed)
    src = m.add(Source("src", dist.expo(1.0)))
    q = m.add(Queue("q", discipline="random"))
    s = m.add(Delay("s", dist.expo(0.8), capacity=2))
    sel = m.add(SelectOutput("sel", probs=[0.1, 0.9]))
    k = m.add(Sink("sink"))
    m.connect(src.out, q.inp)
    m.connect(q.out, s.inp)
    m.connect(s.out, sel.inp)
    m.connect(sel.outs[0], q.inp)
    m.connect(sel.outs[1], k.inp)
    return m


def test_same_seed_byte_identical(tmp_path):
    a, b = stochastic().run(until=300, replications=2), stochastic().run(until=300, replications=2)
    assert a.trace.equals(b.trace, check_metadata=True)
    a.write(tmp_path / "a.parquet")
    b.write(tmp_path / "b.parquet")
    assert (tmp_path / "a.parquet").read_bytes() == (tmp_path / "b.parquet").read_bytes()


def test_rerunning_one_model_resets_state():
    m = stochastic()
    assert m.run(until=300).trace.equals(m.run(until=300).trace)


def test_seed_and_replication_change_the_trace():
    base = stochastic(1).run(until=300, replications=2).trace
    other = stochastic(2).run(until=300, replications=2).trace
    assert not base.equals(other)
    rep0 = base.filter(pc.equal(base["rep"], 0))
    rep1 = base.filter(pc.equal(base["rep"], 1))
    assert rep0.column("t").to_pylist() != rep1.column("t").to_pylist()
