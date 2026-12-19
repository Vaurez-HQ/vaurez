import json
import math
import threading
from pathlib import Path
from urllib.parse import urlparse

import pyarrow as pa
import pyarrow.compute as pc
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from vz.core.trace import meta as trace_meta
from vz.serve.series import agent_history, entity_journey, series
from vz.serve.state import Index, reps

STATIC = Path(__file__).parent / "static"
MAX_PULL = 100_000  # rows per websocket pull; the page asks for what its playback speed needs


def finite(o):
    """Strict JSON has no inf or nan: map non-finite floats to "inf", "-inf", "nan"."""
    if isinstance(o, float) and not math.isfinite(o):
        return "nan" if math.isnan(o) else ("inf" if o > 0 else "-inf")
    if isinstance(o, dict):
        return {k: finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [finite(v) for v in o]
    return o


class Replay:
    """One trace, ready to be replayed: its header, and per replication its rows and state index, made on first use."""

    def __init__(self, table: pa.Table):
        self.table = table
        self.rep_ids = reps(table)
        self.header = trace_meta(table)
        self._by_rep: dict[int, pa.Table] = {}
        self._cache: dict[int, Index] = {}
        self._lock = threading.Lock()  # ponytail: one lock for all reps; a slow first build blocks other reps' first build

    def rep_table(self, rep: int) -> pa.Table:
        if rep not in self.rep_ids:
            raise HTTPException(404, f"rep {rep} has no rows")
        with self._lock:
            if rep not in self._by_rep:
                self._by_rep[rep] = self.table.filter(pc.equal(self.table.column("rep"), rep))
            return self._by_rep[rep]

    def index(self, rep: int) -> Index:
        t = self.rep_table(rep)
        with self._lock:
            if rep not in self._cache:
                self._cache[rep] = Index(t, rep)
            return self._cache[rep]


def add_replay_routes(app: FastAPI, current) -> None:
    """The replay API over whatever `current()` returns (a Replay; it raises HTTPException when
    there is none). `vz serve` has one trace for good; `vz edit` has the last run's."""

    @app.get("/api/meta")
    def get_meta():
        replay = current()
        return finite({"meta": replay.header, "reps": replay.rep_ids, "end": replay.header["until"]})

    @app.get("/api/state")
    def get_state(rep: int, t: float):
        idx = current().index(rep)
        snap, rows = idx.state_at(min(max(t, 0.0), idx.end))
        return {"state": snap, "rows": rows}

    @app.get("/api/series")
    def get_series(rep: int, t0: float, t1: float, points: int = Query(200, ge=1, le=2000)):
        return series(current().rep_table(rep), rep, t0, t1, points)

    @app.get("/api/entity/{eid}")
    def get_entity(eid: int, rep: int):
        t = current().rep_table(rep)
        mine = t.filter(pc.equal(t.column("entity"), eid))
        return {"journey": entity_journey(mine, rep, eid), "agent": agent_history(mine, rep, eid)}

    @app.websocket("/ws/rows")
    async def ws_rows(ws: WebSocket):
        origin = ws.headers.get("origin")
        if origin is not None and urlparse(origin).netloc != ws.headers.get("host"):
            await ws.close(code=1008)  # a page from another site must not read the trace
            return
        await ws.accept()
        try:
            while True:
                text = await ws.receive_text()
                try:
                    msg = json.loads(text)
                    idx = await run_in_threadpool(lambda: current().index(int(msg["rep"])))
                    after, count = int(msg["after_seq"]), min(max(int(msg["count"]), 1), MAX_PULL)
                except (KeyError, TypeError, ValueError, HTTPException, AttributeError) as e:
                    await ws.send_json({"error": f"bad message: {e!r}"})
                    continue
                i = max(after + 1, 0)  # rows[i][0] == i
                await ws.send_json({"rows": idx.rows[i:i + count], "done": i + count >= len(idx.rows)})
        except WebSocketDisconnect:
            pass


def allow_local_hosts(app: FastAPI, host: str | None) -> None:
    # Only this machine's names (plus --host) may address the server, so a page on another site cannot
    # reach it through DNS rebinding. ponytail: --host 0.0.0.0 allows any Host; list the LAN names if that matters.
    exposed = host in ("0.0.0.0", "::")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["*"] if exposed else ["127.0.0.1", "localhost", *([host] if host else [])])


def create_app(table: pa.Table, static_dir: Path | None, host: str | None = None) -> FastAPI:
    app = FastAPI()
    allow_local_hosts(app, host)
    replay = Replay(table)
    add_replay_routes(app, lambda: replay)
    if static_dir is not None:
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
