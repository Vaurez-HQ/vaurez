import json
from pathlib import Path

import pyarrow as pa
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from vz.serve.series import entity_journey, series
from vz.serve.state import Index, reps

STATIC = Path(__file__).parent / "static"


def create_app(table: pa.Table, static_dir: Path | None) -> FastAPI:
    app = FastAPI()
    cache: dict[int, Index] = {}

    def index(rep: int) -> Index:
        if rep not in cache:
            try:
                cache[rep] = Index(table, rep)
            except KeyError as e:
                raise HTTPException(404, str(e).strip("'\""))
        return cache[rep]

    @app.get("/api/meta")
    def get_meta():
        m = index(reps(table)[0]).meta
        return {"meta": m, "reps": reps(table), "end": m["until"]}

    @app.get("/api/state")
    def get_state(rep: int, t: float):
        idx = index(rep)
        snap, rows = idx.state_at(min(max(t, 0.0), idx.end))
        return {"state": snap, "rows": rows}

    @app.get("/api/series")
    def get_series(rep: int, t0: float, t1: float, points: int = Query(200, ge=1, le=2000)):
        index(rep)
        return series(table, rep, t0, t1, points)

    @app.get("/api/entity/{eid}")
    def get_entity(eid: int, rep: int):
        index(rep)
        return {"journey": entity_journey(table, rep, eid)}

    @app.websocket("/ws/rows")
    async def ws_rows(ws: WebSocket):
        await ws.accept()
        try:
            while True:
                text = await ws.receive_text()
                try:
                    msg = json.loads(text)
                    idx = await run_in_threadpool(index, int(msg["rep"]))
                    after, count = int(msg["after_seq"]), min(max(int(msg["count"]), 1), 20000)
                except (KeyError, TypeError, ValueError, HTTPException, AttributeError) as e:
                    await ws.send_json({"error": f"bad message: {e!r}"})
                    continue
                i = max(after + 1, 0)  # rows[i][0] == i
                await ws.send_json({"rows": idx.rows[i:i + count], "done": i + count >= len(idx.rows)})
        except WebSocketDisconnect:
            pass

    if static_dir is not None:
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
