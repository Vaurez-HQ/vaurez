"""`vz edit`: the server behind the model editor. It opens, checks, and saves one `.vz.json`
document, and runs it when asked. The document's code never runs in this process: a run is a
child process (`vz.serve.runner`)."""
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from vz import modelfile
from vz.modelfile import ModelFileError
from vz.core import trace
from vz.serve.app import STATIC, Replay, add_replay_routes, allow_local_hosts  # noqa: F401  (STATIC: the CLI and the tests reach it here)


def _syntax(text, mode):
    """The SyntaxError message for `text`, or None. Compiles only: nothing runs."""
    try:
        compile(text, "<model>", mode)
    except SyntaxError as ex:
        return ex.lineno, f"SyntaxError: {ex.msg}"
    except (ValueError, RecursionError, MemoryError) as ex:  # a NUL byte, or nesting too deep to parse
        return None, f"{type(ex).__name__}: {ex}"
    return None


def check(doc) -> dict:
    """What the editor shows for a document: `modelfile.problems`, plus Python syntax errors, ports
    that are not connected, and connections naming a port a block does not have; and each block's
    ports. Runs no code and never raises."""
    found = modelfile.problems(doc)
    if not isinstance(doc, dict):
        return {"problems": found, "ports": {}}

    def add(where, message):
        found.append({"where": where, "message": message})

    def items(key):
        value = doc.get(key)
        return [i for i in value if isinstance(i, dict)] if isinstance(value, list) else []

    code = doc.get("code")
    if (isinstance(code, str) or isinstance(code, list) and all(isinstance(line, str) for line in code)) and (
            bad := _syntax(modelfile.code_text(code), "exec")):
        add(f"code: line {bad[0]}" if bad[0] else "code", bad[1])
    ports = {}
    for is_block, item in [(False, i) for i in items("pools")] + [(True, i) for i in items("blocks")]:
        id = item.get("id")
        if not isinstance(id, str):
            continue
        for key, value in item.items():
            if isinstance(value, dict) and set(value) == {"code"} and isinstance(value["code"], str):
                if bad := _syntax(value["code"], "eval"):
                    add(f"{id}.{key}", bad[1])
        if is_block:
            ins, outs = modelfile.ports(item)
            ports[id] = {"inputs": ins, "outputs": outs}

    used = set()
    connections = doc.get("connections")
    for i, c in enumerate(connections if isinstance(connections, list) else []):
        if not isinstance(c, dict):
            continue
        for end, block_key, side in (("out", "from", "outputs"), ("in", "to", "inputs")):
            block, name = c.get(block_key), c.get(end)
            if isinstance(block, str) and block in ports and isinstance(name, str) and name not in ports[block][side]:
                add(f"connections[{i}].{end}", f"{block} has no port {name!r}; it has {ports[block][side]}")
        source = (c.get("from"), c.get("out"))
        if all(isinstance(s, str) for s in source):
            if source in used:
                add(f"connections[{i}]", f"{source[0]}.{source[1]} is already connected")
            used.add(source)
    for id, p in ports.items():
        for name in p["outputs"]:
            if (id, name) not in used:
                add(f"{id}.{name}", "not connected")
    return {"problems": found, "ports": ports}


_ROWS = ("entities", "vars", "code", "pools", "blocks", "connections")


def dumps(doc: dict) -> str:
    """The file text for a document: a top-level key per line, and under the keys that hold lists
    (of objects, or of code lines), an item per line. So a diff shows the block or the line that changed."""
    def one(v):
        return json.dumps(v, ensure_ascii=False, allow_nan=False)

    parts = []
    for key, value in doc.items():
        if key in _ROWS and isinstance(value, list) and value:
            value_text = "[\n" + ",\n".join(f"    {one(item)}" for item in value) + "\n  ]"
        else:
            value_text = one(value)
        parts.append(f"  {one(key)}: {value_text}")
    return "{\n" + ",\n".join(parts) + "\n}\n" if parts else "{}\n"


def preview(value, n=2000, bins=24) -> dict:
    """The shape of a distribution, sampled from the engine's own: `bins` counts between `lo` and
    `hi` (the 99th percentile, so a long tail does not flatten the rest), and the mean. Or
    {"error": why} when the value is not a distribution or the distribution refuses its parameters."""
    try:
        d = modelfile.sampler(value)
        rng = random.Random(0)
        xs = sorted(float(d.sample(rng)) for _ in range(n))
        if not all(map(math.isfinite, xs)):
            raise ValueError("samples are not finite")
    except Exception as ex:  # whatever the distribution raises on bad parameters (expo(0) divides by zero)
        return {"error": str(ex) if isinstance(ex, ValueError) else f"{type(ex).__name__}: {ex}"}
    lo, hi = xs[0], xs[int(0.99 * (n - 1))]
    counts = [0] * bins
    for x in xs:
        if x <= hi:
            counts[min(int((x - lo) / (hi - lo) * bins), bins - 1) if hi > lo else 0] += 1
    return {"bins": counts, "lo": lo, "hi": hi, "mean": sum(xs) / n}


def read(path: Path) -> dict:
    """The document at `path`, or a new empty model if nothing is there yet."""
    if not path.exists():
        return {"vz_model": 1, "name": path.name.removesuffix(".json").removesuffix(".vz"),
                "blocks": [], "connections": []}
    return modelfile.read(path)


class Runs:
    """The model's runs, one at a time, each a child process. Keeps the last finished run's trace
    (in a temporary folder that goes with the server) for the replay and the report."""

    def __init__(self):
        self._dir = tempfile.TemporaryDirectory(prefix="vz-runs-")
        self._lock = threading.Lock()
        self._proc = None
        self._status = {"state": "idle", "id": 0}
        self._started = 0.0
        self.replay = None  # Replay of the last run that finished
        self.trace_path = None
        self.report = None  # its HTML report, built on first ask

    def status(self) -> dict:
        with self._lock:
            out = dict(self._status)
        if out["state"] == "running":
            out["elapsed"] = time.monotonic() - self._started
        return out

    def start(self, doc: dict) -> dict:
        with self._lock:
            if self._status["state"] == "running":
                raise HTTPException(409, "a run is already going")
            id = self._status["id"] + 1
            folder = Path(self._dir.name)
            doc_path, out_path = folder / f"{id}.vz.json", folder / f"{id}.parquet"
            doc_path.write_text(json.dumps(doc), encoding="utf-8")
            self._proc = subprocess.Popen([sys.executable, "-m", "vz.serve.runner", str(doc_path), str(out_path)],
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self._started = time.monotonic()
            self._status = {"state": "running", "id": id}
            threading.Thread(target=self._follow, args=(self._proc, id, out_path), daemon=True).start()
        return self.status()

    def cancel(self) -> dict:
        with self._lock:
            if self._status["state"] == "running":
                self._status = {"state": "cancelled", "id": self._status["id"]}
                self._proc.kill()
        return self.status()

    def close(self):
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.kill()

    def _follow(self, proc, id, out_path):
        """Read the run's lines until it ends, then record how it ended."""
        errors = []
        reader = threading.Thread(target=lambda: errors.extend(proc.stderr), daemon=True)  # drained, or a chatty model blocks
        reader.start()
        last = {}
        for line in proc.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            last = message
            if "rep" in message:
                with self._lock:
                    if self._status == {**self._status, "state": "running", "id": id}:
                        self._status = {**self._status, "rep": message["rep"], "reps": message.get("reps")}
        proc.wait()
        reader.join(timeout=2)
        elapsed = time.monotonic() - self._started
        replay = None
        if last.get("done"):
            try:
                replay = Replay(trace.read(out_path))
                ended = {"state": "done", "rows": last.get("rows")}
            except Exception as ex:  # the trace it just wrote cannot be read back
                ended = {"state": "failed", "error": f"the run's trace could not be read: {ex}"}
        elif "problems" in last:
            ended = {"state": "failed", "problems": last["problems"]}
        elif "error" in last:
            ended = {"state": "failed", "error": last["error"], "node": last.get("node")}
        else:  # it died without a word: a crash, or killed from outside
            tail = "".join(errors)[-2000:].strip()
            ended = {"state": "failed", "error": f"the run stopped with exit code {proc.returncode}" + (f":\n{tail}" if tail else "")}
        with self._lock:
            if self._status.get("id") != id or self._status["state"] != "running":
                return  # cancelled meanwhile
            if replay is not None:
                old = self.trace_path
                self.replay, self.trace_path, self.report = replay, out_path, None
                if old is not None and old != out_path:
                    old.unlink(missing_ok=True)
            self._status = {"id": id, "elapsed": elapsed, **ended}


def create_app(path: Path, static_dir: Path | None, host: str | None = None) -> FastAPI:
    app = FastAPI()
    runs = Runs()
    app.state.runs = runs  # the CLI and the tests stop a run through this

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        # A page from another site must not read or overwrite the model. Browsers send Origin on
        # every cross-site write, and "null" from a sandboxed page.
        origin = request.headers.get("origin")
        if origin is not None and urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "another origin"}, status_code=403)
        return await call_next(request)

    allow_local_hosts(app, host)

    def stamp():
        """What the file on disk is now: None when it does not exist."""
        try:
            return str(path.stat().st_mtime_ns)  # a string: the number is past what JavaScript keeps exactly
        except FileNotFoundError:
            return None

    @app.get("/api/model")
    def get_model():
        at = stamp()
        try:
            doc = read(path)
        except ModelFileError as ex:
            raise HTTPException(422, str(ex)) from None
        return {"path": str(path), "name": path.name, "doc": doc, "stamp": at,
                "catalog": modelfile.describe(), **check(doc)}

    @app.post("/api/check")
    def post_check(doc: Any = Body(None)):
        return check(doc)

    @app.post("/api/preview")
    def post_preview(value: Any = Body(None)):
        return preview(value)

    @app.put("/api/model")
    def put_model(body: Any = Body(None)):
        if not isinstance(body, dict) or not isinstance(body.get("doc"), dict):
            raise HTTPException(422, "expected {doc: a model document, stamp}")
        try:
            text = dumps(body["doc"])
        except ValueError as ex:
            raise HTTPException(422, f"not a JSON document: {ex}") from None
        if not body.get("force") and stamp() != body.get("stamp"):
            raise HTTPException(409, f"{path.name} changed on disk since it was opened")
        # Written whole beside the target, then renamed over it: a crash leaves the old file or the new one.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return {"stamp": stamp()}

    @app.post("/api/run")
    def post_run(body: Any = Body(None)):
        if not isinstance(body, dict) or not isinstance(body.get("doc"), dict):
            raise HTTPException(422, "expected {doc: a model document}")
        return runs.start(body["doc"])

    @app.get("/api/run")
    def get_run():
        return runs.status()

    @app.delete("/api/run")
    def delete_run():
        return runs.cancel()

    def last_run() -> Replay:
        if runs.replay is None:
            raise HTTPException(404, "no run yet")
        return runs.replay

    @app.get("/api/run/report")
    def get_report():
        replay = last_run()
        if runs.report is None or runs.report[0] is not replay:
            try:
                from vz.report import build_report
                runs.report = (replay, build_report(replay.table))
            except SystemExit as ex:  # the report needs plotly, an optional extra
                raise HTTPException(501, str(ex)) from None
        return HTMLResponse(runs.report[1])

    @app.get("/api/run/trace")
    def get_trace():
        last_run()
        return FileResponse(runs.trace_path, filename=f"{path.name.removesuffix('.json').removesuffix('.vz')}.parquet")

    add_replay_routes(app, last_run)
    if static_dir is not None:
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
