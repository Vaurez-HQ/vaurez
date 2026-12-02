import copy, json
import pytest
from mf import mm1, rows
from vz.modelfile import ModelFileError, build, load

def test_run_defaults_come_from_the_file():
    doc = mm1()
    doc["run"] = {"until": 50, "replications": 3}
    assert build(doc).run_defaults == {"until": 50, "replications": 3}

def test_entity_types_are_traced_classes():
    doc = mm1()
    doc["entities"] = [{"name": "Job", "attrs": {"size": 2}}]
    doc["blocks"][0]["entity"] = "Job"
    created = [r for r in rows(build(doc), 20, reps=1) if r["kind"] == "create"]
    assert created and all('"size": 2' in r["data"] for r in created)

def test_constructor_and_connection_errors_are_all_reported():
    doc = mm1()
    doc["blocks"][2]["capacity"] = 0                  # Delay refuses capacity < 1
    doc["connections"][0]["out"] = "exit"              # no such port
    doc["connections"].append(dict(doc["connections"][1]))  # queue.out connected twice
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert {p["where"] for p in e.value.problems} == {"server", "connections[0].out", "connections[3]"}

@pytest.mark.parametrize("text", ["", "not json", "[1, 2]"])
def test_a_file_that_is_not_a_model_names_the_path(tmp_path, text):
    p = tmp_path / "m.vz.json"; p.write_text(text)
    with pytest.raises(ModelFileError) as e:
        load(p)
    assert e.value.problems[0]["where"] == str(p)

def test_a_missing_file_names_the_path(tmp_path):
    with pytest.raises(ModelFileError) as e:
        load(tmp_path / "nope.vz.json")
    assert e.value.problems[0]["where"] == str(tmp_path / "nope.vz.json")


# Beyond the brief: the decisions on pools, quantities, vars, and values Task 3 will handle.

def test_static_problems_stop_the_build_before_any_constructor():
    doc = mm1()
    doc["blocks"][2]["capacity"] = "one"               # static: must be a number
    doc["blocks"][1]["capacity"] = 0                   # would be a constructor problem
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [p["where"] for p in e.value.problems] == ["server.capacity"]

def test_pools_quantities_and_vars_reach_the_model():
    doc = mm1()
    doc["vars"] = [{"name": "on_hand", "initial": 5}, {"name": "open"}]
    doc["pools"] = [{"id": "a", "capacity": 2}, {"id": "b"}]
    doc["blocks"][2] = {"id": "server", "type": "Service", "resources": {"a": 2, "b": 1},
                        "delay": {"dist": "expo", "args": [1.0]}, "capacity": 1}
    doc["blocks"].insert(3, {"id": "gate", "type": "Wait", "signal_on": "a", "condition": None})
    doc["blocks"].insert(4, {"id": "free", "type": "Release", "resources": "b"})
    doc["connections"][2]["to"] = "gate"
    doc["connections"] += [{"from": "gate", "out": "out", "to": "free", "in": "inp"},
                           {"from": "free", "out": "out", "to": "done", "in": "inp"}]
    m = build(doc)
    a, b = m.pools["a"], m.pools["b"]
    assert m.blocks["server"].options == [{a: 2, b: 1}]
    assert m.blocks["gate"].signal_on == [a] and m.blocks["free"].pools == [b]
    assert {n: v.initial for n, v in m.vars.items()} == {"on_hand": 5, "open": 0}
    assert m.run_defaults == {}

def test_a_pool_constructor_refusal_is_reported_at_the_pool():
    doc = mm1()
    doc["pools"] = [{"id": "a", "capacity": 0}]
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [p["where"] for p in e.value.problems] == ["a"]

def test_an_empty_pools_list_is_the_constructors_call():
    doc = mm1()
    doc["pools"] = [{"id": "a"}]
    doc["blocks"][2] = {"id": "server", "type": "Service", "resources": "a", "release": []}
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [p["where"] for p in e.value.problems] == ["server"]


def test_a_run_does_not_change_the_document():
    doc = mm1(entities=[{"name": "Job", "attrs": {"tags": []}}])
    doc["blocks"][0]["entity"] = "Job"
    doc["blocks"][1]["on_enter"] = {"code": "lambda e, b: e.tags.append(1)"}
    before = copy.deepcopy(doc)
    first = rows(build(doc), 20, reps=1)
    assert doc == before
    assert rows(build(doc), 20, reps=1) == first

def test_a_deeply_nested_file_is_a_problem_at_the_path(tmp_path):
    p = tmp_path / "m.vz.json"; p.write_text("[" * 100000 + "]" * 100000)
    with pytest.raises(ModelFileError) as e:
        load(p)
    assert [q["where"] for q in e.value.problems] == [str(p)]

def test_a_duplicate_key_is_refused(tmp_path):
    p = tmp_path / "m.vz.json"; p.write_text('{"vz_model": 1, "seed": 1, "seed": 2}')
    with pytest.raises(ModelFileError) as e:
        load(p)
    assert [q["where"] for q in e.value.problems] == [str(p)] and "seed" in e.value.problems[0]["message"]

@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_standard_numbers_are_refused(tmp_path, constant):
    p = tmp_path / "m.vz.json"; p.write_text(json.dumps(mm1()).replace('"seed": 1', f'"seed": 1, "x": {constant}'))
    with pytest.raises(ModelFileError) as e:
        load(p)
    assert [q["where"] for q in e.value.problems] == [str(p)] and constant in e.value.problems[0]["message"]

def test_a_file_with_a_bom_loads(tmp_path):
    p = tmp_path / "m.vz.json"; p.write_bytes(b"\xef\xbb\xbf" + json.dumps(mm1()).encode())
    assert rows(load(p), 20, reps=1) == rows(build(mm1()), 20, reps=1)

def test_any_constructor_exception_is_reported_with_its_type():
    doc = mm1(code="class Odd:\n    def __ge__(self, other):\n        raise LookupError('odd')\n")
    doc["blocks"][2]["capacity"] = {"code": "Odd()"}
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [q["where"] for q in e.value.problems] == ["server"]
    assert "LookupError" in e.value.problems[0]["message"]
