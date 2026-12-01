"""Part D2: what the overnight hypothesis run found. Ledger: docs/adversarial/findings.md."""
import pytest

from vz import Model
from vz.blocks import Combine, Sink, Source, Split


@pytest.mark.xfail(strict=True, reason="D21: a Split on a clone's branch confuses the inner Combine with the outer one")
def test_nested_split_on_a_clone_branch_combines():
    """a splits; the clone splits again at b; y combines b's pair, then x combines a's pair."""
    m = Model()
    s, a, x, b, y, k = (m.add(z) for z in (Source("s", 1, limit=2), Split("a", 1), Combine("x"), Split("b", 1),
                                            Combine("y"), Sink("k")))
    for o, i in ((s.out, a.inp), (a.out, x.inp), (a.clones_out, b.inp), (b.out, y.inp), (b.clones_out, y.inp),
                 (y.out, x.inp), (x.out, k.inp)):
        m.connect(o, i)
    assert m.run(20).stats[("block", "k", "entries")].mean == 2
