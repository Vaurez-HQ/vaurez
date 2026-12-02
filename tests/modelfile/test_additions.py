"""Format additions made for the editor: code as lines, notes, null for a Custom process, sampler."""
import random

import pytest
from mf import mm1, rows

from vz.modelfile import ModelFileError, build, problems, sampler


def test_code_as_lines_is_the_same_model():
    text = "RATE = 2.0\n\ndef gap():\n    return dist.expo(RATE)\n"
    a, b = mm1(code=text), mm1(code=text.split("\n"))
    for doc in (a, b):
        doc["blocks"][0]["interarrival"] = {"code": "gap()"}
    assert problems(b) == []
    assert rows(build(a), 200) == rows(build(b), 200)


@pytest.mark.parametrize("code", [["a = 1", 3], [["a = 1"]], [None], 5, {"code": "x"}])
def test_code_must_be_text_or_lines(code):
    assert [p["where"] for p in problems(mm1(code=code))] == ["code"]


def test_an_error_in_code_lines_names_the_line():
    with pytest.raises(ModelFileError) as e:
        build(mm1(code=["a = 1", "b = ", "c = 3"]))
    assert e.value.problems[0]["where"] == "code: line 2"
    with pytest.raises(ModelFileError) as e:
        build(mm1(code=["a = 1", "", "b = a / 0"]))
    assert e.value.problems[0]["where"] == "code: line 3"


def test_notes():
    doc = mm1(notes="Expected: utilisation 0.5.\nSecond line.")
    assert problems(doc) == []
    assert rows(build(doc), 100) == rows(build(mm1()), 100)
    assert [p["where"] for p in problems(mm1(notes=["x"]))] == ["notes"]


def test_null_process_for_a_custom_block_with_only_start():
    doc = mm1(code="def tick(block):\n    yield block.env.timeout(1)\n")
    doc["blocks"].append({"id": "clock", "type": "Custom", "process": None, "start": {"code": "tick"},
                          "inputs": 0, "outputs": 0})
    assert problems(doc) == []
    build(doc).run(until=10)
    del doc["blocks"][-1]["process"]
    assert [p["where"] for p in problems(doc)] == ["clock.process"]
    doc = mm1()
    doc["blocks"][0]["interarrival"] = None  # null is still not a value for other required fields
    assert [p["where"] for p in problems(doc)] == ["arrivals.interarrival"]


def test_sampler():
    d = sampler({"dist": "tri", "args": [1, 2, 3]})
    assert 1 <= d.sample(random.Random(0)) <= 3
    for bad in (5, None, {"dist": "nope", "args": []}, {"dist": "tri", "args": [1]}, {"rate_schedule": [[0, 1]]}, "x"):
        with pytest.raises(ValueError):
            sampler(bad)
