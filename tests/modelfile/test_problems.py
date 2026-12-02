import copy

import pytest

from vz.modelfile import ModelFileError, problems
from vz.core.errors import SimError

MM1 = {"vz_model": 1, "seed": 1,
       "blocks": [{"id": "arrivals", "type": "Source", "interarrival": {"dist": "expo", "args": [2.0]}},
                  {"id": "queue", "type": "Queue"},
                  {"id": "server", "type": "Delay", "delay": {"dist": "expo", "args": [1.0]}, "capacity": 1},
                  {"id": "done", "type": "Sink"}],
       "connections": [{"from": "arrivals", "out": "out", "to": "queue", "in": "inp"},
                       {"from": "queue", "out": "out", "to": "server", "in": "inp"},
                       {"from": "server", "out": "out", "to": "done", "in": "inp"}]}

# Every value shape the file allows, in one document that must pass clean.
RICH = {
    "vz_model": 1, "name": "rich", "seed": 7, "run": {"until": 1000, "warmup": 0.5, "replications": 2},
    "entities": [{"name": "Patient", "attrs": {"acuity": 3, "labs": False}}, {"name": "Box"}],
    "vars": [{"name": "on_hand", "initial": 50}, {"name": "open_orders"}],
    "code": "DAY = 1440\n",
    "pools": [{"id": "doctors", "schedule": [[0, 3], [480, 5]], "period": 1440},
              {"id": "nurses", "capacity": 2, "failures": [{"dist": "expo", "args": [100]}, 5], "clock": "busy"},
              {"id": "bays", "capacity": {"code": "2"}, "unit_attrs": {"code": "lambda i: {'n': i}"},
               "schedule": None}],
    "blocks": [
        {"id": "arrivals", "type": "Source", "x": 0, "y": 1.5, "entity": "Patient", "limit": None,
         "interarrival": {"rate_schedule": [[0, 0.5], [480, 0]], "period": 1440}},
        {"id": "walkins", "type": "Source", "interarrival": {"rate_schedule": [[0, 1]]},
         "entity": {"code": "new_patient"}, "limit": 10},
        {"id": "line", "type": "Queue", "discipline": "priority", "priority": "acuity", "timeout": {"code": "DAY"},
         "capacity": 5, "on_full": {"port": "lost.inp"}, "accept": None},
        {"id": "door", "type": "SelectOutput", "probs": [0.5, 0.5]},
        {"id": "pick", "type": "SelectOutput", "choose": {"code": "lambda p, b: 0"}, "n": 2},
        {"id": "grab", "type": "Seize", "resources": {"doctors": 1, "nurses": 2}, "priority": 1.5, "preempt": True},
        {"id": "either", "type": "Seize", "alternatives": ["doctors", {"nurses": 1}], "on_full": "drop"},
        {"id": "free", "type": "Release", "resources": ["doctors", "nurses"]},
        {"id": "free_one", "type": "Release", "resources": "doctors"},
        {"id": "treat", "type": "Service", "resources": "bays", "delay": 3, "on_preempted": None,
         "release": ["bays"]},
        {"id": "treat2", "type": "Service", "resources": "bays", "on_preempted": "resume", "release": "after_send"},
        {"id": "pack", "type": "Batch", "size": 4, "entity": "Box", "permanent": False},
        {"id": "wait", "type": "Wait", "condition": {"code": "ready"}, "signal_on": ["doctors"]},
        {"id": "gate", "type": "Hold", "open": False},
        {"id": "fork", "type": "Split", "copies": 2},
        {"id": "own", "type": "Custom", "process": {"code": "my_process"}, "inputs": 2, "outputs": 0},
        {"id": "lost", "type": "Sink", "lost": True}],
    "connections": [{"from": "arrivals", "out": "out", "to": "line", "in": "inp"}],
}


def bad(change, base=MM1):
    doc = copy.deepcopy(base); change(doc)
    return {p["where"] for p in problems(doc)}

def test_a_good_document_has_no_problems():
    assert problems(MM1) == []

def test_every_value_shape_is_accepted():
    assert problems(RICH) == []

def test_a_problem_is_a_where_and_a_message():
    doc = copy.deepcopy(MM1); doc["blocks"][1]["discipline"] = "sideways"
    (p,) = problems(doc)
    assert set(p) == {"where", "message"} and p["where"] == "queue.discipline"
    assert "sideways" in p["message"] and "lifo" in p["message"]

def test_unknown_block_key():
    assert bad(lambda d: d["blocks"][1].update(disipline="lifo")) == {"queue.disipline"}

def test_every_problem_is_reported():
    def change(d):
        d["blocks"][1]["discipline"] = "sideways"
        d["blocks"][2]["delay"] = "soon"
        d["blocks"][3]["type"] = "Drain"
    assert bad(change) == {"queue.discipline", "server.delay", "done.type"}

@pytest.mark.parametrize("version", [2, "1", True, 1.5, None])
def test_wrong_vz_model(version):
    assert bad(lambda d: d.update(vz_model=version)) == {"vz_model"}

def test_missing_vz_model():
    assert bad(lambda d: d.pop("vz_model")) == {"vz_model"}

def test_unknown_top_level_key():
    assert bad(lambda d: d.update(colour="red")) == {"colour"}

@pytest.mark.parametrize("key, value", [("name", 5), ("seed", "one"), ("seed", True), ("code", ["x = 1"]),
                                        ("run", [1000]), ("pools", "doctors"),
                                        ("connections", 3), ("entities", "Patient"), ("vars", {"on_hand": 1})])
def test_top_level_value_of_the_wrong_type(key, value):
    assert bad(lambda d: d.update({key: value})) == {key}

def test_blocks_must_be_a_list():
    assert bad(lambda d: d.update(blocks={}, connections=[])) == {"blocks"}

def test_unknown_run_key():
    assert bad(lambda d: d.update(run={"until": 100, "reps": 5})) == {"run.reps"}

def test_run_values_must_be_numbers():
    assert bad(lambda d: d.update(run={"until": "late", "replications": 2.5})) == {"run.until", "run.replications"}

def test_missing_required_parameter():
    assert bad(lambda d: d["blocks"][0].pop("interarrival")) == {"arrivals.interarrival"}

def test_dist_without_args():
    assert bad(lambda d: d["blocks"][0].update(interarrival={"dist": "expo"})) == {"arrivals.interarrival"}

def test_unknown_dist_name():
    assert bad(lambda d: d["blocks"][0].update(interarrival={"dist": "poisson", "args": [1]})) \
        == {"arrivals.interarrival"}

def test_negative_time():
    assert bad(lambda d: d["blocks"][2].update(delay=-1)) == {"server.delay"}

@pytest.mark.parametrize("value", [
    True, [1], {"dist": "expo", "args": 2.0}, {"dist": "expo", "args": [1], "extra": 1},
    {"rate_schedule": [[0, 1]], "every": 5}, {"rate_schedule": [[0]]}, {"rate_schedule": [[0, "fast"]]},
    {"rate_schedule": [[0, 1]], "period": "day"}, {"mean": 2}])
def test_bad_time_shapes(value):
    assert bad(lambda d: d["blocks"][2].update(delay=value)) == {"server.delay"}

def test_code_must_be_a_string():
    assert bad(lambda d: d["blocks"][1].update(capacity={"code": 5})) == {"queue.capacity"}

def test_code_is_accepted_in_a_field_of_any_kind():
    def change(d):
        d["blocks"][1].update(capacity={"code": "CAP"}, discipline={"code": "by_age"}, on_full={"code": "f"},
                              timeout={"code": "DAY"}, priority={"code": "lambda e: e.age"})
        d["blocks"][3].update(lost={"code": "LOST"})
    assert bad(change) == set()

def test_code_kind_takes_only_code():
    assert bad(lambda d: d["blocks"][1].update(accept="is_urgent")) == {"queue.accept"}

def test_null_only_where_the_python_default_is_none():
    def change(d):
        d["blocks"][1].update(timeout=None, accept=None, priority=None)  # all default to None
        d["blocks"][3].update(lost=None)  # defaults to False
        d["blocks"][2].update(capacity=None)  # defaults to inf
    assert bad(change) == {"done.lost", "server.capacity"}

@pytest.mark.parametrize("field, value", [
    ("capacity", "many"), ("capacity", True), ("discipline", 3), ("priority", 5), ("on_full", "bounce"),
    ("on_full", {"port": "lost"}), ("on_full", {"port": ".inp"}), ("on_full", {"port": 5}),
    ("timeout", {"port": "lost.inp"})])
def test_queue_value_of_the_wrong_kind(field, value):
    assert bad(lambda d: d["blocks"][1].update({field: value})) == {f"queue.{field}"}

@pytest.mark.parametrize("block, field, value", [
    ("arrivals", "limit", 2.5), ("arrivals", "limit", True), ("lost", "lost", 1), ("door", "probs", 0.5),
    ("door", "probs", [0.5, "half"]), ("grab", "resources", {"doctors": 1.5}), ("grab", "resources", ["doctors"]),
    ("either", "alternatives", "doctors"), ("either", "alternatives", [{"doctors": "two"}]),
    ("free", "resources", ["doctors", 3]), ("treat", "release", "never"), ("treat", "release", ["cleaners"]),
    ("doctors", "schedule", [[0, 3.5]]), ("doctors", "schedule", [0, 3]), ("doctors", "period", "day"),
    ("nurses", "failures", [100]), ("nurses", "failures", [100, -5]), ("nurses", "clock", "wall"),
    ("nurses", "capacity", "two"), ("arrivals", "x", "left"), ("arrivals", "y", True)])
def test_value_of_the_wrong_kind(block, field, value):
    def change(d):
        next(b for b in d["blocks"] + d["pools"] if b["id"] == block)[field] = value
    assert bad(change, RICH) == {f"{block}.{field}"}

def test_duplicate_block_id():
    assert bad(lambda d: d["blocks"][1].update(id="arrivals")) == {"blocks[1].id", "connections[0].to",
                                                                  "connections[1].from"}

def test_block_and_pool_share_an_id():
    assert bad(lambda d: d.update(pools=[{"id": "queue"}])) == {"blocks[1].id"}

@pytest.mark.parametrize("change", [lambda b: b.pop("id"), lambda b: b.update(id=""), lambda b: b.update(id=4)])
def test_block_id_must_be_a_non_empty_string(change):
    assert bad(lambda d: change(d["blocks"][3])) == {"blocks[3].id", "connections[2].to"}

def test_block_that_is_not_an_object():
    assert bad(lambda d: d["blocks"].append("Sink")) == {"blocks[4]"}

def test_missing_block_type():
    assert bad(lambda d: d["blocks"][1].pop("type")) == {"queue.type"}

def test_a_pool_is_not_a_block_type():
    assert bad(lambda d: d["blocks"][1].update(type="ResourcePool")) == {"queue.type"}

def test_unknown_pool_key():
    assert bad(lambda d: d.update(pools=[{"id": "doctors", "x": 3, "size": 2}])) == {"doctors.x", "doctors.size"}

def test_resources_names_a_missing_pool():
    def change(d):
        d["blocks"][2] = {"id": "server", "type": "Service", "resources": "nurses"}
    assert bad(change) == {"server.resources"}

def test_undeclared_entity_type():
    assert bad(lambda d: d["blocks"][0].update(entity="Patient")) == {"arrivals.entity"}

def test_duplicate_entity_type():
    assert bad(lambda d: d.update(entities=[{"name": "Box"}, {"name": "Box"}])) == {"entities.Box"}

@pytest.mark.parametrize("entity, where", [
    ({"name": "sick patient"}, "entities[0].name"), ({}, "entities[0].name"), ("Patient", "entities[0]"),
    ({"name": "Box", "attrs": {"is heavy": True}}, "entities.Box.attrs"),
    ({"name": "Box", "attrs": ["heavy"]}, "entities.Box.attrs"),
    ({"name": "Box", "colour": "red"}, "entities.Box.colour")])
def test_bad_entity_type(entity, where):
    assert bad(lambda d: d.update(entities=[entity])) == {where}

# Names the engine sets or reads on an entity; a traced attr with one of them corrupts the trace.
@pytest.mark.parametrize("attr", ["id", "block", "created_at", "held", "members", "clone_of", "clones",
                                  "traced_values", "_model", "_combine"])
def test_entity_attr_may_not_shadow_an_engine_name(attr):
    assert bad(lambda d: d.update(entities=[{"name": "Box", "attrs": {attr: 0}}])) == {"entities.Box.attrs"}

def test_duplicate_var_name():
    assert bad(lambda d: d.update(vars=[{"name": "on_hand", "initial": 5}, {"name": "on_hand"}])) \
        == {"vars.on_hand"}

@pytest.mark.parametrize("var, where", [
    ({"name": ""}, "vars[0].name"), ({"initial": 5}, "vars[0].name"), (7, "vars[0]"),
    ({"name": "on_hand", "initial": "lots"}, "vars.on_hand.initial"),
    ({"name": "on_hand", "start": 5}, "vars.on_hand.start")])
def test_bad_var(var, where):
    assert bad(lambda d: d.update(vars=[var])) == {where}

def test_connection_to_a_missing_block():
    assert bad(lambda d: d["connections"][0].update(to="nowhere")) == {"connections[0].to"}

def test_connection_with_a_missing_key():
    assert bad(lambda d: d["connections"][0].pop("in")) == {"connections[0].in"}

def test_connection_with_an_unknown_key_or_a_bad_port():
    assert bad(lambda d: d["connections"][1].update(via="belt", out=0)) == {"connections[1].via",
                                                                            "connections[1].out"}

def test_connection_that_is_not_an_object():
    assert bad(lambda d: d["connections"].append(["server", "done"])) == {"connections[3]"}

@pytest.mark.parametrize("doc", [[], None, "model", 1])
def test_a_document_that_is_not_an_object(doc):
    assert [p["where"] for p in problems(doc)] == [""]

JUNK = [None, True, 1, -1.5, float("nan"), "x", "", [], {}, [[]], [None], {"a": []}, {"code": []}, {"dist": []},
        {"rate_schedule": 3}, {"port": []}, {1: 2}]

@pytest.mark.parametrize("junk", JUNK, ids=repr)
def test_problems_never_raises(junk):
    for key in list(RICH) + ["other", 7]:
        doc = copy.deepcopy(RICH); doc[key] = junk
        assert all(type(p[k]) is str for p in problems(doc) for k in ("where", "message"))
        if isinstance(RICH.get(key), list):
            doc[key] = [junk, {"id": junk, "name": junk, "attrs": junk, "from": junk, "type": junk}]
            assert all(type(p[k]) is str for p in problems(doc) for k in ("where", "message"))
    for kind in ("blocks", "pools"):
        for i, item in enumerate(RICH[kind]):
            for field in list(item) + ["other"]:
                doc = copy.deepcopy(RICH); doc[kind][i][field] = junk
                assert all(type(p[k]) is str for p in problems(doc) for k in ("where", "message"))

def test_problems_does_not_change_the_document():
    doc = copy.deepcopy(RICH); problems(doc)
    assert doc == RICH

def test_model_file_error_lists_every_problem():
    e = ModelFileError([{"where": "queue.discipline", "message": "bad"}, {"where": "", "message": "worse"}])
    assert isinstance(e, SimError) and len(e.problems) == 2
    assert str(e) == "queue.discipline: bad\n: worse"


@pytest.mark.parametrize("value", [
    {"dist": "expo", "args": ["10"]}, {"dist": "expo", "args": [True]}, {"dist": "expo", "args": []},
    {"dist": "uniform", "args": [1]}, {"dist": "tri", "args": [1, 2, 3, 4]}, {"dist": "expo", "args": [[1]]},
    {"dist": "empirical", "args": [1, 2]}, {"dist": "empirical", "args": [[]]},
    {"dist": "empirical", "args": [[1, "2"]]}, {"dist": "empirical", "args": [[1], [2]]}])
def test_dist_args_are_checked(value):
    assert bad(lambda d: d["blocks"][2].update(delay=value)) == {"server.delay"}

def test_good_dist_args():
    def change(d):
        d["blocks"][2]["delay"] = {"dist": "tri", "args": [1, 2.5, 4]}
        d["blocks"][0]["interarrival"] = {"dist": "empirical", "args": [[1, 2, 2.5]]}
    assert bad(change) == set()

@pytest.mark.parametrize("run, where", [
    ({"until": 0}, "run.until"), ({"until": -5}, "run.until"), ({"until": float("inf")}, "run.until"),
    ({"warmup": -1}, "run.warmup"), ({"warmup": float("nan")}, "run.warmup"),
    ({"until": 100, "warmup": 100}, "run.warmup"), ({"until": 100, "warmup": 150}, "run.warmup"),
    ({"replications": 0}, "run.replications"), ({"replications": -2}, "run.replications")])
def test_run_values_are_range_checked(run, where):
    assert bad(lambda d: d.update(run=run)) == {where}

def test_run_values_in_range():
    assert bad(lambda d: d.update(run={"until": 100, "warmup": 99.5, "replications": 1})) == set()
    assert bad(lambda d: d.update(run={"warmup": 5000})) == set()  # only checked against an until in the file

@pytest.mark.parametrize("x", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_numbers_are_refused(x):
    def change(d):
        d["blocks"][2].update(delay=x, capacity=x, x=x, y=x)
        d["vars"] = [{"name": "v", "initial": x}]
    assert bad(change) == {"server.delay", "server.capacity", "server.x", "server.y", "vars.v.initial"}

def test_a_huge_int_is_not_a_crash():
    assert bad(lambda d: d["blocks"][2].update(capacity=10 ** 400)) == set()

@pytest.mark.parametrize("id", ["my block", "a.b", "1st", "class", "None", "x-ray"])
def test_ids_must_be_identifiers(id):
    def change(d):
        d["blocks"][3]["id"] = id
        d["connections"][2]["to"] = id
        d["pools"] = [{"id": id + "_pool" if id.isidentifier() else id}]
    found = bad(change)
    assert "blocks[3].id" in found
    if not id.isidentifier():
        assert "pools[0].id" in found

def test_a_port_has_exactly_one_dot():
    assert bad(lambda d: d["blocks"][1].update(on_full={"port": "a.b.c"})) == {"queue.on_full"}

@pytest.mark.parametrize("default", [{"code": "0"}, {"dist": "expo", "args": [1]}, {}, [1, {"a": 1}], [[1]],
                                     float("nan")])
def test_attr_defaults_are_plain_values(default):
    assert bad(lambda d: d.update(entities=[{"name": "Box", "attrs": {"tag": default}}])) == {"entities.Box.attrs"}

def test_attr_defaults_may_be_scalars_or_lists_of_them():
    attrs = {"a": 1, "b": 2.5, "c": "x", "d": True, "e": None, "f": [], "g": [1, "x", None, False]}
    assert bad(lambda d: d.update(entities=[{"name": "Box", "attrs": attrs}])) == set()
