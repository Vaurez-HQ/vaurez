import pyarrow.compute as pc

from vz import Model
from vz.blocks import Delay, Sink, Source

COLS = ("seq", "t", "kind", "entity", "block", "port")


def events(result, cols=COLS, rep=0):
    tbl = result.trace
    rows = tbl.filter(pc.equal(tbl["rep"], rep)).select(list(cols)).to_pylist()
    return [tuple(r[c] for c in cols) for r in rows]


def kinds(result, rep=0):
    return [k for (k,) in events(result, ("kind",), rep)]


def golden_model(**delay_kw):
    """Source every 1.0 (3 entities) -> Delay 2.5, capacity 1 -> Sink."""
    m = Model(seed=0)
    src = m.add(Source("src", 1.0, limit=3))
    d = m.add(Delay("d", 2.5, capacity=1, **delay_kw))
    k = m.add(Sink("sink"))
    m.connect(src.out, d.inp)
    m.connect(d.out, k.inp)
    return m
