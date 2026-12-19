"""`vz edit`: the server behind the model editor. It serves one working folder: it lists, opens,
checks, saves, and renames the `.vz.json` documents in it, each request naming its file, and runs
a document when asked. The document's code never runs in this process: a run is a
child process (`vz.serve.runner`)."""
import hashlib
import itertools
import json
import math
import os
import random
import shutil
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

from vz import experiments, modelfile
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


SUFFIX = ".vz.json"
# A model's pictures (its floor's background, image shapes) live beside the model file.
PICTURES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml"}
MAX_PICTURE = 20 * 1024 * 1024  # bytes


def inside(root: Path, file) -> Path:
    """The path `file` names in the folder `root` (resolved), or HTTPException(400): it must end in
    `.vz.json`, have no part starting with a dot, and, after symlinks, still be inside the folder."""
    root = root.resolve()
    rel = Path(file) if isinstance(file, str) and "\x00" not in file else None
    if rel is None or rel.is_absolute() or not file.endswith(SUFFIX) or any(p.startswith(".") for p in rel.parts):
        raise HTTPException(400, f"not a model file name in this folder: {file!r}")
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not path.name.endswith(SUFFIX) or any(
            p.startswith(".") for p in path.relative_to(root).parts):
        raise HTTPException(400, f"not a model file name in this folder: {file!r}")
    try:
        if path.is_dir() or any(p.is_file() for p in path.parents if root in p.parents):
            raise HTTPException(400, f"a folder, or under a file, so not a model file: {file!r}")
    except OSError as ex:  # a name too long for the disk
        raise HTTPException(400, f"not a usable file name: {ex.strerror}") from None
    return path


def files(root: Path, most=500) -> list[dict]:
    """Every model file in the folder, newest first: dot folders and node_modules skipped."""
    root = root.resolve()

    def found():
        # ponytail: at most 2000 folders are looked into, so a start in a home folder cannot stall the
        # page; a model deeper than that is opened by `vz edit FILE`
        for at, dirs, names in itertools.islice(os.walk(root), 2000):  # symlinked folders are not followed
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "node_modules")
            for n in sorted(names):
                rel = (Path(at) / n).relative_to(root).as_posix()
                try:
                    path = inside(root, rel)
                    yield {"file": rel, "name": _name(path), "modified": path.stat().st_mtime}
                except (HTTPException, OSError):
                    continue

    # ponytail: the first 500 found, then sorted; in a huge folder a newer file deeper down can be missed.
    return sorted(itertools.islice(found(), most), key=lambda f: -f["modified"])


def _name(path: Path) -> str:
    """The document's own name when the file is small and reads, else the file stem."""
    try:
        if path.stat().st_size < 1_000_000:
            name = json.loads(path.read_text(encoding="utf-8")).get("name")
            if isinstance(name, str) and name:
                return name
    except (OSError, ValueError, AttributeError):
        pass
    return path.name.removesuffix(SUFFIX)


def _stamp(path: Path):
    """What the file on disk is now: None when it does not exist."""
    try:
        return str(path.stat().st_mtime_ns)  # a string: the number is past what JavaScript keeps exactly
    except (FileNotFoundError, NotADirectoryError):
        return None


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
        self.trace_name = "trace"  # the download name: the stem of the file the run came from
        self.replay_of = None  # that file, as the page named it: a run belongs to the file it came from
        self.report = None  # its HTML report, built on first ask

    def status(self) -> dict:
        with self._lock:
            out = {**self._status, "replay_of": self.replay_of}
        if out["state"] == "running":
            out["elapsed"] = time.monotonic() - self._started
        return out

    def start(self, doc: dict, name: str = "trace", file=None) -> dict:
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
            threading.Thread(target=self._follow, args=(self._proc, id, out_path, name, file), daemon=True).start()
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

    def _follow(self, proc, id, out_path, name, file):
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
                self.replay, self.trace_path, self.trace_name, self.replay_of, self.report = replay, out_path, name, file, None
                if old is not None and old != out_path:
                    old.unlink(missing_ok=True)
            self._status = {"id": id, "elapsed": elapsed, **ended}


EXP = ".vzexp.json"  # an experiment recipe; its kept result is the folder `<name>.vzexp` beside it


def exp_name(name) -> str:
    """A bare experiment name (its file is `<name>.vzexp.json` beside the model), or HTTPException(400)."""
    if (not isinstance(name, str) or not name.strip() or len(name) > 200 or name.startswith(".")
            or any(c in name for c in "/\\\x00")):
        raise HTTPException(400, f"not an experiment name: {name!r}; a name with no slash, not starting with a dot")
    return name


def read_recipe(path: Path) -> dict:
    """The recipe object in a file, read as strictly as `vz experiment` reads it. Raises ValueError."""
    try:
        spec = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=modelfile._unique,
                          parse_constant=modelfile._no_constant)
    except (OSError, ValueError, RecursionError) as ex:
        raise ValueError(f"cannot read a recipe: {ex}") from None
    if not isinstance(spec, dict):
        raise ValueError("a recipe file must hold a JSON object")
    return spec


class Experiments:
    """The experiment run, one at a time, as a child process (`vz.serve.runner --experiment`). It
    writes into a hidden folder beside the recipe; when it finishes, that folder becomes the kept
    result `<name>.vzexp`, replacing the last. A cancel or a failure leaves the last result as it was."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self._path = None  # the running recipe
        self._work = None  # the folder it writes into
        self._status = {"state": "idle", "id": 0}
        self._started = 0.0

    def running(self, recipe: Path | None = None) -> bool:
        """Whether an experiment is going (that of `recipe`, when given)."""
        with self._lock:
            return self._status["state"] == "running" and recipe in (None, self._path)

    def status(self) -> dict:
        with self._lock:
            out = dict(self._status)
        if out["state"] == "running":
            out["elapsed"] = time.monotonic() - self._started
        return out

    def start(self, recipe: Path, kept: Path, name: str, file: str) -> dict:
        with self._lock:
            if self._status["state"] == "running":
                raise HTTPException(409, "an experiment is already running")
            id = self._status["id"] + 1
            work = Path(tempfile.mkdtemp(dir=recipe.parent, prefix=".vz-experiment-"))
            try:
                self._proc = subprocess.Popen(
                    [sys.executable, "-m", "vz.serve.runner", "--experiment", str(recipe), str(work)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            except BaseException:  # no child (out of processes or files): its folder must not stay
                shutil.rmtree(work, ignore_errors=True)
                raise
            self._path, self._work, self._started = recipe, work, time.monotonic()
            self._status = {"state": "running", "id": id, "name": name, "file": file}
            threading.Thread(target=self._follow, args=(self._proc, id, work, kept), daemon=True).start()
        return self.status()

    def cancel(self) -> dict:
        with self._lock:
            if self._status["state"] == "running":
                self._status = {**self._status, "state": "cancelled"}
                self._proc.kill()
        return self.status()

    def _follow(self, proc, id, work, kept):
        """Read the run's lines until it ends, then keep its result or clear its folder."""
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
            with self._lock:
                if self._status["id"] != id or self._status["state"] != "running":
                    continue
                if "cases" in message:
                    self._status = {**self._status, "cases": message["cases"], "reps": message["reps"], "done": 0}
                elif "rep" in message:
                    self._status = {**self._status, "case": message["case"], "rep": message["rep"]}
                elif "finished" in message:
                    self._status = {**self._status, "done": message["finished"] + 1}
        proc.wait()
        reader.join(timeout=2)
        with self._lock:
            ours = self._status["id"] == id and self._status["state"] == "running"
            if ours and last.get("done"):
                old = kept.with_name(f".{kept.name}.old-{id}")
                try:
                    if kept.exists():
                        kept.rename(old)
                    work.rename(kept)
                    ended = {"state": "done"}
                except OSError as ex:  # the folder went read-only, or the old result could not move
                    if old.exists() and not kept.exists():
                        old.rename(kept)
                    ended = {"state": "failed", "error": f"the result could not be kept: {ex.strerror or ex}"}
                shutil.rmtree(old, ignore_errors=True)
            elif "error" in last:
                ended = {"state": "failed", "error": last["error"]}
            else:  # it died without a word: a crash, or killed from outside
                tail = "".join(errors)[-2000:].strip()
                ended = {"state": "failed", "error": f"the experiment stopped with exit code {proc.returncode}" +
                         (f":\n{tail}" if tail else "")}
            if ours:
                self._status = {**self._status, **ended, "elapsed": time.monotonic() - self._started}
        shutil.rmtree(work, ignore_errors=True)  # gone already when it became the kept result

    def close(self):
        """Stop the run now and clear its work folder: the editor is going, and `_follow` (a daemon
        thread) may not get to either."""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._status = {**self._status, "state": "cancelled"}
                self._proc.kill()
                self._proc.wait()
            if self._work is not None:
                shutil.rmtree(self._work, ignore_errors=True)


def create_app(root: Path, static_dir: Path | None, host: str | None = None) -> FastAPI:
    """The editor's server on the working folder `root`."""
    root = root.resolve()
    app = FastAPI()
    runs = Runs()
    app.state.runs = runs  # the CLI and the tests stop a run through this

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        # A page from another site must not read or overwrite a model. Browsers send Origin on
        # every cross-site write, and "null" from a sandboxed page.
        origin = request.headers.get("origin")
        if origin is not None and urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "another origin"}, status_code=403)
        return await call_next(request)

    allow_local_hosts(app, host)

    @app.exception_handler(OSError)
    def disk_said_no(request: Request, ex: OSError):
        """A name the disk refuses (under a file, no permission) is the request's fault, not a crash."""
        return JSONResponse({"detail": f"{ex.strerror or ex}"}, status_code=400)

    def write(path: Path, text: str):
        """Written whole beside the target, then renamed over it: a crash leaves the old file or the new one."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    @app.get("/api/files")
    def get_files():
        return {"root": str(root), "files": files(root)}

    @app.get("/api/model")
    def get_model(file: str):
        path = inside(root, file)
        at = _stamp(path)
        try:
            doc = read(path)
        except ModelFileError as ex:
            raise HTTPException(422, str(ex)) from None
        return {"root": str(root), "path": str(path), "file": path.relative_to(root).as_posix(), "name": path.name, "doc": doc,
                "stamp": at, "catalog": modelfile.describe(), **check(doc)}

    @app.get("/api/stamp")
    def get_stamp(file: str):
        return {"stamp": _stamp(inside(root, file))}

    @app.post("/api/check")
    def post_check(doc: Any = Body(None)):
        return check(doc)

    @app.post("/api/preview")
    def post_preview(value: Any = Body(None)):
        return preview(value)

    @app.put("/api/model")
    def put_model(file: str, body: Any = Body(None)):
        path = inside(root, file)
        if not isinstance(body, dict) or not isinstance(body.get("doc"), dict):
            raise HTTPException(422, "expected {doc: a model document, stamp}")
        try:
            text = dumps(body["doc"])
        except ValueError as ex:
            raise HTTPException(422, f"not a JSON document: {ex}") from None
        # ponytail: check then write, so a file made in between can be overwritten; os.link for a no-clobber create if that matters
        if body.get("create"):
            if path.exists():
                raise HTTPException(409, f"{file} already exists")
        elif not body.get("force") and _stamp(path) != body.get("stamp"):
            raise HTTPException(409, f"{path.name} changed on disk since it was opened")
        write(path, text)
        return {"stamp": _stamp(path)}

    def picture(file: str, name) -> Path:
        """The picture `name` beside the model `file`, or HTTPException(400): a bare file name with
        a picture's suffix, and, after symlinks, still in the model's own folder."""
        model = inside(root, file)
        if (not isinstance(name, str) or not name or "\x00" in name or "/" in name or "\\" in name or name.startswith(".")
                or name.rsplit(".", 1)[-1].lower() not in PICTURES or "." not in name):
            raise HTTPException(400, f"not a picture name: {name!r}; a file name ending in {', '.join(PICTURES)}")
        try:
            path = (model.parent / name).resolve()
        except OSError as ex:
            raise HTTPException(400, f"not a usable file name: {ex.strerror}") from None
        if path.parent != model.parent or path.is_dir():
            raise HTTPException(400, f"not a picture beside the model: {name!r}")
        return path

    @app.get("/api/picture")
    def get_picture(file: str, name: str):
        path = picture(file, name)
        if not path.is_file():
            raise HTTPException(404, f"no picture {name} beside {file}")
        # An SVG can hold script. The page only ever shows a picture through an image, where none
        # runs; these headers keep it inert if someone opens the address itself.
        return FileResponse(path, media_type=PICTURES[name.rsplit(".", 1)[-1].lower()], headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"})

    @app.post("/api/picture")
    async def post_picture(file: str, name: str, request: Request):
        path = picture(file, name)
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_PICTURE:
            raise HTTPException(413, f"a picture may be at most {MAX_PICTURE // (1024 * 1024)} MB")
        data = bytearray()
        async for chunk in request.stream():  # stop reading at the cap, whatever the header said
            data += chunk
            if len(data) > MAX_PICTURE:
                raise HTTPException(413, f"a picture may be at most {MAX_PICTURE // (1024 * 1024)} MB")
        if not data:
            raise HTTPException(422, "the picture is empty")
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".vz-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return {"name": path.name, "bytes": len(data)}

    @app.post("/api/rename")
    def post_rename(body: Any = Body(None)):
        if not isinstance(body, dict) or not isinstance(body.get("from"), str) or not isinstance(body.get("to"), str):
            raise HTTPException(422, "expected {from: a file, to: a file}")
        old, new = inside(root, body["from"]), inside(root, body["to"])
        if not old.exists():
            raise HTTPException(404, f"{body['from']} does not exist")
        if new.exists():
            raise HTTPException(409, f"{body['to']} already exists")
        new.parent.mkdir(parents=True, exist_ok=True)
        old.rename(new)  # ponytail: as in save, a file made at `to` in between is replaced
        return {"file": new.relative_to(root).as_posix(), "stamp": _stamp(new)}

    @app.post("/api/run")
    def post_run(body: Any = Body(None)):
        if not isinstance(body, dict) or not isinstance(body.get("doc"), dict):
            raise HTTPException(422, "expected {doc: a model document}")
        if exps.running():
            raise HTTPException(409, "an experiment is running")
        file = body.get("file")  # optional: names the trace download
        name = Path(file).name.removesuffix(SUFFIX) if isinstance(file, str) else ""
        return runs.start(body["doc"], name or "trace", file if isinstance(file, str) else None)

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
        return FileResponse(runs.trace_path, filename=f"{runs.trace_name}.parquet")

    # --- experiments: recipe files beside the open model -----------------------------------------
    exps = Experiments()
    app.state.experiments = exps  # `vz edit` stops a run through this on exit, as the tests do

    def recipe_path(file: str, name) -> tuple[Path, Path]:
        """(the model, the recipe `name` beside it)."""
        model = inside(root, file)
        return model, model.parent / f"{exp_name(name)}{EXP}"

    def kept(recipe: Path) -> Path:
        return recipe.with_name(recipe.name.removesuffix(EXP) + ".vzexp")

    def recipe_check(model: Path, path: Path) -> dict:
        """{"recipe", "problems", "cases"} of the recipe file at `path`, as the open model's experiment."""
        try:
            spec = read_recipe(path)
        except ValueError as ex:
            return {"recipe": None, "problems": [{"where": "recipe", "message": str(ex)}], "cases": None}
        if spec.get("model") != model.name:
            return {"recipe": spec, "problems": [{"where": "model", "message":
                    f"this is an experiment of {spec.get('model')}, not of {model.name}"}], "cases": None}
        rest = {k: v for k, v in spec.items() if k != "model"}
        return {"recipe": spec, **experiments.check_recipe(model, rest)}

    @app.get("/api/experiments")
    def get_experiments(file: str):
        model = inside(root, file)
        found = []
        for path in sorted(model.parent.glob(f"*{EXP}")):
            if not path.is_file() or path.name.startswith("."):
                continue
            try:
                spec = read_recipe(path)
            except ValueError:
                spec = {"model": model.name}  # unreadable: it may be this model's, so it is listed to be fixed
            if spec.get("model") == model.name:
                mode = spec.get("mode")
                found.append({"name": path.name.removesuffix(EXP), "mode": mode if isinstance(mode, str) else None,
                              "result": (kept(path) / "results.json").is_file()})
        return {"experiments": found}

    @app.get("/api/experiment")
    def get_experiment(file: str, name: str):
        model, path = recipe_path(file, name)
        if not path.is_file():
            raise HTTPException(404, f"no experiment {name} beside {file}")
        return {"name": name, **recipe_check(model, path), "result": (kept(path) / "results.json").is_file()}

    @app.put("/api/experiment")
    def put_experiment(file: str, name: str, body: Any = Body(None)):
        model, path = recipe_path(file, name)
        if not isinstance(body, dict) or not isinstance(body.get("recipe"), dict):
            raise HTTPException(422, "expected {recipe: an experiment recipe, create}")
        spec = body["recipe"]
        if spec.get("model") != model.name:
            raise HTTPException(422, f"an experiment of {model.name} has \"model\": {json.dumps(model.name)}")
        if exps.running(path):
            raise HTTPException(409, f"experiment {name} is running")
        if body.get("create") and path.exists():
            raise HTTPException(409, f"experiment {name} already exists")
        try:
            same = path.is_file() and experiments.same_json(read_recipe(path), spec)
        except ValueError:
            same = False
        if not same:
            try:
                text = experiments.dumps_recipe(spec)
            except ValueError as ex:
                raise HTTPException(422, f"not a JSON recipe: {ex}") from None
            write(path, text)
        found = recipe_check(model, path)
        return {"written": not same, "problems": found["problems"], "cases": found["cases"]}

    @app.post("/api/experiment/rename")
    def rename_experiment(body: Any = Body(None)):
        if not isinstance(body, dict) or not all(isinstance(body.get(k), str) for k in ("file", "from", "to")):
            raise HTTPException(422, "expected {file: the model, from: a name, to: a name}")
        _, old = recipe_path(body["file"], body["from"])
        _, new = recipe_path(body["file"], body["to"])
        if not old.is_file():
            raise HTTPException(404, f"no experiment {body['from']}")
        if new.exists() or kept(new).exists():
            raise HTTPException(409, f"experiment {body['to']} already exists")
        if exps.running(old):
            raise HTTPException(409, f"experiment {body['from']} is running")
        old.rename(new)
        if kept(old).is_dir():
            kept(old).rename(kept(new))
        return {"name": body["to"]}

    @app.delete("/api/experiment")
    def delete_experiment(file: str, name: str):
        _, path = recipe_path(file, name)
        if not path.is_file():
            raise HTTPException(404, f"no experiment {name}")
        if exps.running(path):
            raise HTTPException(409, f"experiment {name} is running")
        path.unlink()
        shutil.rmtree(kept(path), ignore_errors=True)
        return {"name": name}

    @app.get("/api/experiment/choices")
    def get_choices(file: str):
        try:
            doc = modelfile.read(inside(root, file))
        except ModelFileError as ex:
            raise HTTPException(422, str(ex)) from None
        return experiments.choices(doc)

    @app.post("/api/experiment/run")
    def post_experiment_run(file: str, name: str):
        model, path = recipe_path(file, name)
        if not path.is_file():
            raise HTTPException(404, f"no experiment {name} beside {file}")
        if runs.status()["state"] == "running":
            raise HTTPException(409, "a model run is going")
        found = recipe_check(model, path)  # refused here with the problem the page shows
        if found["problems"]:
            p = found["problems"][0]
            raise HTTPException(422, f"{p['where']}: {p['message']}")
        return exps.start(path, kept(path), name, model.relative_to(root).as_posix())

    @app.get("/api/experiment/run")
    def get_experiment_run():
        return exps.status()

    @app.delete("/api/experiment/run")
    def delete_experiment_run():
        return exps.cancel()

    def result_dir(file: str, name: str) -> tuple[Path, Path, Path]:
        model, path = recipe_path(file, name)
        out = kept(path)
        if not (out / "results.json").is_file():
            raise HTTPException(404, f"no kept result for experiment {name}")
        return model, path, out

    @app.get("/api/experiment/result")
    def get_experiment_result(file: str, name: str):
        model, path, out = result_dir(file, name)
        try:
            data = json.loads((out / "results.json").read_text(encoding="utf-8"))
            result = experiments.ExperimentResult(data)
            body = {"settings": result.settings, "version": data["version"],
                    "cases": [{k: v for k, v in c.items() if k != "replications"} for c in result.cases],
                    "summary": result.summary, "distributions": result.distributions,
                    "swings": experiments.swings(data), "made_from": (data["recipe"], data["model"]["sha256"])}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as ex:  # cut short, or not ours
            raise HTTPException(422, f"the kept result of {name} cannot be read ({type(ex).__name__}: {ex}); "
                                     "run it again to replace it") from None
        made_recipe, made_sha = body.pop("made_from")
        try:
            spec = read_recipe(path)
            recipe_changed = not experiments.same_json({k: v for k, v in spec.items() if k != "model"}, made_recipe)
        except ValueError:
            recipe_changed = True
        try:
            model_changed = hashlib.sha256(model.read_bytes()).hexdigest() != made_sha
        except OSError:
            model_changed = True
        return {**body, "recipe_changed": recipe_changed, "model_changed": model_changed}

    @app.get("/api/experiment/result.csv")
    def get_experiment_csv(file: str, name: str, table: str):
        if table not in ("replications", "summary"):
            raise HTTPException(400, f"table is replications or summary, not {table!r}")
        _, _, out = result_dir(file, name)
        return FileResponse(out / f"{table}.csv", media_type="text/csv", filename=f"{name}-{table}.csv")

    add_replay_routes(app, last_run)
    if static_dir is not None:
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
