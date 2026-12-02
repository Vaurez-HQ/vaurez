import inspect
import pytest
import vz.blocks as blocks
from vz import dist
from vz.core.block import Block
from vz.modelfile import CATALOG, DISTS
from vz.resources import ResourcePool

CLASSES = [c for c in vars(blocks).values() if inspect.isclass(c) and issubclass(c, Block) and c is not Block
           and not c.__name__.startswith("_")] + [ResourcePool]

def ctor_params(cls):
    names = set()
    for c in cls.__mro__:
        if "__init__" in vars(c):
            names |= {n for n, p in inspect.signature(c.__init__).parameters.items()
                      if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}
    return names - {"self", "id", "kw"}

@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_catalog_covers_every_constructor_parameter(cls):
    assert set(CATALOG[cls.__name__]) == ctor_params(cls)

def test_catalog_has_no_unknown_types():
    assert set(CATALOG) == {c.__name__ for c in CLASSES}

def test_every_dist_name_is_a_distribution():
    assert len(DISTS) == 10 and all(callable(getattr(dist, name)) for name in DISTS)
