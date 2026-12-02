import pytest
from mf import mm1, rows
from vz.modelfile import ModelFileError, build, problems


def test_code_block_names_are_seen_by_fields():
    doc = mm1(code="MEAN = 2.0\ndef gap(e, t, rng):\n    return rng.expovariate(1 / MEAN)\n")
    doc["blocks"][0]["interarrival"] = {"code": "gap"}
    assert any(r["kind"] == "create" for r in rows(build(doc), 50, reps=1))

def test_a_constant_is_code_in_a_number_field():
    doc = mm1(code="CAP = 1\n"); doc["blocks"][2]["capacity"] = {"code": "CAP"}
    assert build(doc).blocks["server"].capacity == 1

def test_syntax_error_in_code_block_is_located():
    with pytest.raises(ModelFileError) as e:
        build(mm1(code="X = 1\ndef broken(:\n"))
    assert e.value.problems[0]["where"] == "code: line 2"

def test_runtime_error_in_code_block_is_located_and_stops_the_build():
    doc = mm1(code="X = 1\n\nY = X / 0\n")
    doc["blocks"][1]["accept"] = {"code": "no_such_name"}   # not reached: the build stops at the code block
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [p["where"] for p in e.value.problems] == ["code: line 3"]
    assert "ZeroDivisionError" in e.value.problems[0]["message"]

def test_code_block_that_cannot_compile_without_a_line_is_still_reported():
    with pytest.raises(ModelFileError) as e:
        build(mm1(code="X = 1\0"))
    assert [p["where"] for p in e.value.problems] == ["code"]

def test_field_errors_are_located_and_all_reported():
    doc = mm1()
    doc["blocks"][1]["accept"] = {"code": "no_such_name"}
    doc["blocks"][2]["delay"] = {"code": "1 +"}
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert {p["where"] for p in e.value.problems} == {"queue.accept", "server.delay"}
    assert "NameError" in e.value.problems[0]["message"]

def test_on_full_port_reroutes():
    doc = mm1()
    doc["blocks"][1].update(capacity=1, on_full={"port": "done.inp"})
    m = build(doc)
    assert m.blocks["queue"].on_full is m.blocks["done"].inp

@pytest.mark.parametrize("port", ["nowhere.inp", "done.nope"])
def test_on_full_port_to_a_missing_block_or_port_is_a_problem(port):
    doc = mm1(); doc["blocks"][1]["on_full"] = {"port": port}
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [p["where"] for p in e.value.problems] == ["queue.on_full"]

def test_two_builds_share_nothing():
    doc = mm1(code="SEEN = []\n", entities=[{"name": "Job", "attrs": {"size": 1}}])
    doc["blocks"][1]["on_enter"] = {"code": "lambda e, b: SEEN.append(e.id)"}
    a, b = build(doc), build(doc)
    ra = rows(a, 50, reps=1)
    assert rows(b, 50, reps=1) == ra and rows(a, 50, reps=1) == ra
    seen_a, seen_b = a.blocks["queue"].on_enter.__globals__["SEEN"], b.blocks["queue"].on_enter.__globals__["SEEN"]
    assert seen_a is not seen_b and len(seen_a) == 2 * len(seen_b)
    assert a.blocks["arrivals"] is not b.blocks["arrivals"]

def test_header_shows_the_code_text():
    doc = mm1(); doc["blocks"][1]["accept"] = {"code": "lambda e, b: True"}
    graph = build(doc).run(until=5).meta["graph"]
    assert next(b for b in graph["blocks"] if b["id"] == "queue")["accept"] == "lambda e, b: True"

def test_an_entity_class_from_the_code_block():
    doc = mm1(code="class Job(Entity):\n    size = traced(3)\n")
    doc["blocks"][0]["entity"] = {"code": "Job"}
    created = [r for r in rows(build(doc), 20, reps=1) if r["kind"] == "create"]
    assert created and all('"size": 3' in r["data"] for r in created)

@pytest.mark.parametrize("name", ["class", "model", "dist", "Entity", "Queue", "ResourcePool", "__builtins__"])
def test_an_entity_type_may_not_shadow_a_code_name(name):
    assert [p["where"] for p in problems(mm1(entities=[{"name": name}]))] == [f"entities.{name}.name"]

def test_code_may_not_redefine_a_declared_entity_type():
    doc = mm1(code="class Job(Entity):\n    pass\n", entities=[{"name": "Job"}])
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [p["where"] for p in e.value.problems] == ["entities.Job"]

@pytest.mark.parametrize("where, change", [
    ("code: line 2", lambda d: d.update(code="X = 1\nexit()\n")),
    ("queue.accept", lambda d: d["blocks"][1].update(accept={"code": "exit(3)"}))])
def test_system_exit_from_document_code_is_a_problem(where, change):
    doc = mm1(); change(doc)
    with pytest.raises(ModelFileError) as e:
        build(doc)
    assert [p["where"] for p in e.value.problems] == [where] and "SystemExit" in e.value.problems[0]["message"]

def test_a_document_named_after_a_module_does_not_tag_its_functions():
    import json
    doc = mm1(name="json", code="import json\n")
    doc["blocks"][1]["accept"] = {"code": "json.dumps"}
    try:
        build(doc)
        assert not hasattr(json.dumps, "vz_source")
    finally:
        vars(json.dumps).pop("vz_source", None)
