"""Trace: one row per event. The only record of what happened in a run."""
import json

import pyarrow as pa
import pyarrow.parquet as pq

KINDS = frozenset({
    "create", "enter", "exit", "block", "unblock", "seize", "release", "preempt",
    "fail", "repair", "capacity", "batch", "unbatch", "gate", "drop", "destroy", "attr", "custom",
})

SCHEMA = pa.schema([
    ("rep", pa.int32()),
    ("seq", pa.int64()),
    ("t", pa.float64()),
    ("kind", pa.string()),
    ("entity", pa.int64()),
    ("block", pa.string()),
    ("port", pa.string()),
    ("resource", pa.string()),
    ("unit", pa.int64()),
    ("data", pa.string()),
])


def _jsonable(o):
    # Callables and classes become "module.qualname" so headers stay identical across runs.
    if callable(o):
        return f"{getattr(o, '__module__', '?')}.{getattr(o, '__qualname__', type(o).__name__)}"
    return repr(o)


def dumps(obj) -> str:
    """Stable JSON: sorted keys; non-JSON values become a name or repr."""
    return json.dumps(obj, sort_keys=True, default=_jsonable)


class Recorder:
    def __init__(self):
        self.rows = []

    def add(self, rep, seq, t, kind, entity, block, port, resource, unit, data):
        if kind not in KINDS:
            raise ValueError(f"unknown trace kind {kind!r}")
        self.rows.append((rep, seq, t, kind, entity, block, port, resource, unit,
                          None if data is None else dumps(data)))

    def table(self, meta: dict) -> pa.Table:
        cols = list(zip(*self.rows)) if self.rows else [()] * len(SCHEMA)
        arrays = [pa.array(list(c), type=f.type) for c, f in zip(cols, SCHEMA)]
        return pa.Table.from_arrays(arrays, schema=SCHEMA.with_metadata({"vz": dumps(meta)}))


def meta(table: pa.Table) -> dict:
    return json.loads(table.schema.metadata[b"vz"])


def write(table: pa.Table, path) -> None:
    pq.write_table(table, path)


def read(path) -> pa.Table:
    return pq.read_table(path)


def rows(table: pa.Table):
    """Rows as tuples in schema order."""
    return zip(*(table.column(n).to_pylist() for n in SCHEMA.names))
