import json

import pytest

from helpers import events, golden_model, kinds
from vz import Entity, Model, SimError, traced
from vz.blocks import Delay, Sink, Source


def source_sink(**src_kw):
    m = Model()
    src = m.add(Source("src", 1.0, limit=2, **src_kw))
    k = m.add(Sink("sink"))
    m.connect(src.out, k.inp)
    return m


def test_source_to_sink():
    assert events(source_sink().run(until=10)) == [
        (0, 1.0, "create", 0, "src", None),
        (1, 1.0, "exit", 0, "src", "out"),
        (2, 1.0, "enter", 0, "sink", "inp"),
        (3, 1.0, "destroy", 0, "sink", None),
        (4, 2.0, "create", 1, "src", None),
        (5, 2.0, "exit", 1, "src", "out"),
        (6, 2.0, "enter", 1, "sink", "inp"),
        (7, 2.0, "destroy", 1, "sink", None),
    ]


class Part(Entity):
    color = traced("red")


def test_traced_attr_and_hooks():
    m = Model()
    src = m.add(Source("src", 1.0, limit=1, entity=Part))
    paint = m.add(Delay("paint", 1.0, on_enter=lambda e, b: setattr(e, "color", "blue")))
    k = m.add(Sink("sink"))
    m.connect(src.out, paint.inp)
    m.connect(paint.out, k.inp)
    rows = events(m.run(until=10), ("kind", "block", "data"))
    assert rows[0] == ("create", "src", json.dumps({"attrs": {"color": "red"}, "type": "Part"}, sort_keys=True))
    assert ("attr", "paint", '{"color": "blue"}') in rows


def test_drop_when_full():
    r = golden_model(on_full="drop").run(until=10)
    ks = kinds(r)
    assert ks.count("drop") == 2 and ks.count("destroy") == 1 and "block" not in ks


def test_on_full_callable_decides_per_entity():
    r = golden_model(on_full=lambda e, b: "drop" if e.id % 2 else "block").run(until=10)
    ks = kinds(r)
    assert (ks.count("drop"), ks.count("block"), ks.count("destroy")) == (1, 1, 2)


def test_unconnected_port_is_an_error():
    m = Model()
    m.add(Source("src", 1.0))
    with pytest.raises(SimError, match="src.out is not connected"):
        m.run(until=1)


def test_connect_errors():
    m = Model()
    src = m.add(Source("src", 1.0))
    k = m.add(Sink("sink"))
    stray = Sink("stray")
    with pytest.raises(TypeError):
        m.connect(k.inp, src.out)
    with pytest.raises(ValueError):
        m.connect(src.out, stray.inp)
    m.connect(src.out, k.inp)
    with pytest.raises(ValueError):
        m.connect(src.out, k.inp)
    with pytest.raises(ValueError):
        m.add(Sink("sink"))


def test_factory_must_return_entity():
    m = source_sink(entity=lambda: "not an entity")
    with pytest.raises(SimError, match="not an Entity"):
        m.run(until=5)


def test_bad_block_arguments():
    with pytest.raises(ValueError):
        Sink("")
    with pytest.raises(ValueError):
        Delay("d", 1.0, capacity=0)
    with pytest.raises(ValueError):
        Delay("d", 1.0, on_full="explode")
