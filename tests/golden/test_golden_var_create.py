from helpers import events
from vz import Entity, Model
from vz.blocks import Custom, Sink, Source

# Hand-computed: stock starts at 2 (var row at t=0). Each customer takes 1. The second one
# empties it, so the store creates a purchase order (a root entity, out1) and restocks 5
# before the customer leaves.
EXPECTED = [
    (0, 0.0, "var", None, None, None, '{"name": "stock", "value": 2}'),
    (1, 1.0, "create", 0, "src", None, '{"attrs": {}, "type": "Entity"}'),
    (2, 1.0, "exit", 0, "src", "out", None),
    (3, 1.0, "enter", 0, "store", "inp", None),
    (4, 1.0, "var", None, None, None, '{"name": "stock", "value": 1}'),
    (5, 1.0, "exit", 0, "store", "out0", None),
    (6, 1.0, "enter", 0, "sold", "inp", None),
    (7, 1.0, "destroy", 0, "sold", None, None),
    (8, 2.0, "create", 1, "src", None, '{"attrs": {}, "type": "Entity"}'),
    (9, 2.0, "exit", 1, "src", "out", None),
    (10, 2.0, "enter", 1, "store", "inp", None),
    (11, 2.0, "var", None, None, None, '{"name": "stock", "value": 0}'),
    (12, 2.0, "create", 2, "store", None, '{"attrs": {}, "type": "Entity"}'),
    (13, 2.0, "exit", 2, "store", "out1", None),
    (14, 2.0, "enter", 2, "po", "inp", None),
    (15, 2.0, "destroy", 2, "po", None, None),
    (16, 2.0, "var", None, None, None, '{"name": "stock", "value": 5}'),
    (17, 2.0, "exit", 1, "store", "out0", None),
    (18, 2.0, "enter", 1, "sold", "inp", None),
    (19, 2.0, "destroy", 1, "sold", None, None),
]


def test_var_and_create_golden_trace():
    m = Model()
    stock = m.var("stock", 2)

    def take(block, e, port):
        stock.add(-1)
        if stock.value < 1:
            yield block.create(Entity, 1)
            stock.add(5)
        yield block.send(e)

    src = m.add(Source("src", 1.0, limit=2))
    c = m.add(Custom("store", take, outputs=2))
    m.connect(src.out, c.inp)
    m.connect(c.out0, m.add(Sink("sold")).inp)
    m.connect(c.out1, m.add(Sink("po")).inp)
    assert events(m.run(until=5), ("seq", "t", "kind", "entity", "block", "port", "data")) == EXPECTED
