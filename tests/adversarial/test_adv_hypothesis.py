"""Part D2: what the overnight hypothesis run found. Ledger: docs/adversarial/findings.md."""
from vz import Model
from vz.blocks import Combine, Delay, Sink, Source, Split


def test_nested_split_on_a_clone_branch_combines():
    """a splits; the clone splits again at b; y combines b's pair, then x combines a's pair."""
    m = Model()
    s, a, x, b, y, k = (m.add(z) for z in (Source("s", 1, limit=2), Split("a", 1), Combine("x"), Split("b", 1),
                                            Combine("y"), Sink("k")))
    for o, i in ((s.out, a.inp), (a.out, x.inp), (a.clones_out, b.inp), (b.out, y.inp), (b.clones_out, y.inp),
                 (y.out, x.inp), (x.out, k.inp)):
        m.connect(o, i)
    assert m.run(20).stats[("block", "k", "entries")].mean == 2


def test_shrunk_overnight_recipe():
    """The overnight run's shrunk example: nested Split inside a Seize on a clone branch, with the remover."""
    from property.recipes import QueueS, Recipe, SeizeS, SplitS, build
    inner = SeizeS(size=1, inner=(SplitS(copies=1, inner=(), clone_inner=()),))
    recipe = Recipe(0.3, (SplitS(copies=1, inner=(), clone_inner=(QueueS(1, "fifo", "block"), inner)),), 0.0, True)
    build(recipe, 1).run(200, replications=2)  # invariants via conftest


def test_shrunk_overnight_recipe_2():
    """Second overnight run: the inner clones are removed, so the clone reaches its inner Combine with
    no live clones; it must pass there as an original, not be orphaned as the outer clone."""
    from property.recipes import HoldS, Recipe, SeizeS, SplitS, build
    inner = SeizeS(size=1, inner=(SplitS(copies=1, inner=(HoldS(period=1.0),), clone_inner=()),))
    build(Recipe(0.3, (SplitS(copies=1, inner=(), clone_inner=(inner,)),), 0.0, True), 0).run(200, replications=2)


def test_fire_and_forget_split_on_a_clone_branch():
    """b's clone leaves for good (a long Delay, then a Sink); x still combines a's pair at once."""
    m = Model()
    s, a, x, b, d, k = (m.add(z) for z in (Source("s", 1, limit=2), Split("a", 1), Combine("x"), Split("b", 1),
                                            Delay("d", 100), Sink("k")))
    for o, i in ((s.out, a.inp), (a.out, x.inp), (a.clones_out, b.inp), (b.out, x.inp), (b.clones_out, d.inp),
                 (d.out, m.add(Sink("k2")).inp), (x.out, k.inp)):
        m.connect(o, i)
    r = m.run(20)
    assert r.stats[("block", "k", "entries")].mean == 2
