"""The catalog facts the editor is built from: ports from settings alone, and the field table."""
import json

import pytest
from mf import ROOT, mm1

from vz import modelfile
from vz.modelfile import CATALOG, DISTS, build, describe, ports, problems

FILES = sorted(ROOT.glob("examples/**/*.vz.json"))


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_ports_match_the_built_blocks(path):
    doc = modelfile.read(path)
    model = build(doc)
    for item in doc.get("blocks", []):  # an agent model (kanjurmarg) may have none
        block = model.blocks[item["id"]]
        assert ports(item) == ([p.name for p in block.inputs], [p.name for p in block.outputs]), item["id"]


def test_there_are_eleven_example_files():
    assert len(FILES) == 11


@pytest.mark.parametrize("item,want", [
    ({"type": "SelectOutput", "probs": [0.5, 0.3, 0.2]}, (["inp"], ["out0", "out1", "out2"])),
    ({"type": "SelectOutput", "policy": "round_robin", "n": 2}, (["inp"], ["out0", "out1"])),
    ({"type": "SelectOutput", "choose": {"code": "f"}, "n": {"code": "N"}}, (["inp"], [])),
    ({"type": "Custom", "process": {"code": "f"}, "inputs": 2, "outputs": 0}, (["in0", "in1"], [])),
    ({"type": "Custom", "process": {"code": "f"}}, (["inp"], ["out"])),
    ({"type": "Queue", "timeout": 5}, (["inp"], ["out", "timeout_out"])),
    ({"type": "Queue", "timeout": None}, (["inp"], ["out"])),
    ({"type": "Service", "timeout": {"dist": "expo", "args": [3]}}, (["inp"], ["out", "timeout_out"])),
    ({"type": "Split"}, (["inp"], ["out", "clones_out"])),
    ({"type": "Sink"}, (["inp"], [])),
    ({"type": "Source"}, ([], ["out"])),
])
def test_ports_follow_the_settings(item, want):
    assert ports(item) == want


@pytest.mark.parametrize("item", [
    {}, {"type": 3}, {"type": "Nope"}, {"type": "ResourcePool"}, "x", None,
    {"type": "SelectOutput", "n": "two"}, {"type": "SelectOutput", "n": -1}, {"type": "SelectOutput", "probs": 5},
    {"type": "SelectOutput", "n": 10**9}, {"type": "Custom", "inputs": True, "outputs": 1.5},
])
def test_ports_never_raise(item):
    ins, outs = ports(item)
    assert len(ins) + len(outs) <= 1000


def test_describe_covers_the_catalog():
    d = json.loads(json.dumps(describe(), allow_nan=False))
    assert list(d["types"]) == list(CATALOG)
    for name, fields in d["types"].items():
        assert {f["name"] for f in fields} == set(CATALOG[name]), name
        for f in fields:
            assert f["kind"] == CATALOG[name][f["name"]].kind
    by = {f["name"]: f for f in d["types"]["Source"]}
    assert by["interarrival"]["required"] and not by["interarrival"]["shared"]
    assert by["capacity"] == {"name": "capacity", "kind": "number", "options": [], "default": "inf",
                              "required": False, "shared": True}
    assert by["entity"]["default"] == "Entity"
    assert [f["shared"] for f in d["types"]["Source"]] == sorted(f["shared"] for f in d["types"]["Source"])
    assert d["types"]["Queue"][0]["options"] == ["fifo", "lifo", "priority", "random"]
    assert list(d["dists"]) == list(DISTS)
    assert d["dists"]["tri"] == ["low", "mode", "high"] and d["dists"]["empirical"] == ["values"]


def test_about_covers_the_catalog():
    about = describe()["about"]
    assert list(about) == list(CATALOG)
    for name, a in about.items():
        assert a["group"] in {"Flow", "Space", "Resources", "Batching", "Control", "Custom"}, name
        assert a["text"] and "\n" not in a["text"], name


def test_pool_positions():
    doc = mm1(pools=[{"id": "staff", "capacity": 2, "x": 40, "y": -12.5}])
    assert problems(doc) == []
    assert "x" not in build(doc).graph()["pools"][0]
    doc["pools"][0]["x"] = "a"
    assert problems(doc) == [{"where": "staff.x", "message": "must be a number"}]
