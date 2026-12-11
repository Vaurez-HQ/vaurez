"""Trace: one row per event. The only record of what happened in a run."""
import json
import warnings
from importlib.metadata import version

import pyarrow as pa
import pyarrow.parquet as pq

KINDS = frozenset({
    "create", "enter", "exit", "block", "unblock", "seize", "release", "preempt",
    "fail", "repair", "capacity", "batch", "unbatch", "gate", "drop", "destroy", "attr", "custom", "var", "move",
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
    # Callables and classes become "module.qualname" so headers stay identical across runs;
    # one a model file made from Python text shows that text.
    if callable(o):
        if isinstance(source := getattr(o, "vz_source", None), str):
            return source
        return f"{getattr(o, '__module__', '?')}.{getattr(o, '__qualname__', type(o).__name__)}"
    return repr(o)


def dumps(obj) -> str:
    """Stable JSON: sorted keys; non-JSON values become a name or repr."""
    return json.dumps(obj, sort_keys=True, default=_jsonable)


def _strict(data, kind, where) -> str:
    """Row data is strict JSON (numbers, strings, bools, None, lists, dicts; no NaN or inf), so a trace
    reads the same in any language and two runs of a seed are byte-identical."""
    try:
        return json.dumps(data, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as e:
        from vz.core.errors import SimError
        raise SimError(f"{where or 'model'}: {kind} row data {data!r} is not strict JSON ({e}); use numbers, "
                       f"strings, bools, None, lists, and dicts, with no NaN or infinity") from None


class Recorder:
    def __init__(self):
        self.rows = []

    def add(self, rep, seq, t, kind, entity, block, port, resource, unit, data):
        if kind not in KINDS:
            raise ValueError(f"unknown trace kind {kind!r}")
        self.rows.append((rep, seq, t, kind, entity, block, port, resource, unit,
                          None if data is None else _strict(data, kind, block or resource)))

    def table(self, meta: dict) -> pa.Table:
        cols = list(zip(*self.rows)) if self.rows else [()] * len(SCHEMA)
        arrays = [pa.array(list(c), type=f.type) for c, f in zip(cols, SCHEMA)]
        return pa.Table.from_arrays(arrays, schema=SCHEMA.with_metadata({"vz": dumps(meta)}))


def meta(table: pa.Table) -> dict:
    return json.loads(table.schema.metadata[b"vz"])


def _format(path) -> str:
    suffix = str(path).rsplit(".", 1)[-1].lower() if "." in str(path) else ""
    if suffix not in ("parquet", "jsonl"):
        raise ValueError(f"{path}: trace files end in .parquet or .jsonl")
    return suffix


def _write_jsonl(table: pa.Table, path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps({"vz_meta": meta(table)}) + "\n")
        for r in rows(table):
            f.write(dumps(dict(zip(SCHEMA.names, r))) + "\n")


def _read_jsonl(path) -> pa.Table:
    with open(path, encoding="utf-8") as f:
        head = json.loads(f.readline())["vz_meta"]
        recs = [json.loads(line) for line in f if line.strip()]
    arrays = [pa.array([r[n] for r in recs], type=fld.type) for n, fld in zip(SCHEMA.names, SCHEMA)]
    return pa.Table.from_arrays(arrays, schema=SCHEMA.with_metadata({"vz": dumps(head)}))


def write(table: pa.Table, path) -> None:
    """Write by suffix: .parquet (default format) or .jsonl (debug; line 1 is {"vz_meta": ...})."""
    if _format(path) == "jsonl":
        _write_jsonl(table, path)
    else:
        pq.write_table(table, path)


class TraceError(ValueError):
    """A file that is not a readable vz trace. The message starts with the path."""


def read(path) -> pa.Table:
    """Read a trace. Raises TraceError for a file that is missing, damaged, or not a vz trace of this
    schema; warns when it was written by another vz version."""
    try:
        t = _read_jsonl(path) if _format(path) == "jsonl" else pq.read_table(path)
        head = json.loads((t.schema.metadata or {})[b"vz"])
    except (OSError, ValueError, KeyError, TypeError, pa.ArrowException) as e:  # JSON and Arrow errors are ValueErrors
        reason = "no vz header (not written by vz)" if isinstance(e, KeyError) and e.args == (b"vz",) else (
            f"{type(e).__name__}: {e}")
        raise TraceError(f"{path}: not a readable vz trace: {reason}") from None
    if not t.schema.remove_metadata().equals(SCHEMA):
        raise TraceError(f"{path}: its columns differ from this vz's trace schema "
                         f"({', '.join(t.schema.names)} vs {', '.join(SCHEMA.names)})")
    if not isinstance(head, dict):
        raise TraceError(f"{path}: its vz header is not a JSON object")
    if head.get("version") != version("vz"):
        warnings.warn(f"{path}: written by vz {head.get('version')}, this is vz {version('vz')}", stacklevel=2)
    return t


def rows(table: pa.Table):
    """Rows as tuples in schema order."""
    return zip(*(table.column(n).to_pylist() for n in SCHEMA.names))
