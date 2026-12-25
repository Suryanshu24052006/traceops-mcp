"""Read-only trace API for the Next.js viewer.

Run:  TRACEOPS_TRACE_DB=traces.db uvicorn traceops.api:app --port 8000
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware


SECURITY_ERRORS = frozenset({"sql_policy", "engine_denied", "tool_integrity", "injection_detected"})


def outcome(final_state: str | None, error_types: list[str]) -> str:
    """What a run means, not just how it ended: a FAILED run whose failures were all guard blocks
    is the sandbox doing its job, so viewers should not show it as a fault."""
    sec = any(e in SECURITY_ERRORS for e in error_types)
    if final_state == "DONE":
        return "completed_guarded" if sec else "completed"
    if final_state == "HALTED_LOOP":
        return "loop_stopped"
    if final_state == "HALTED_BUDGET":
        return "budget_stopped"
    if final_state == "FAILED" and error_types and all(e in SECURITY_ERRORS for e in error_types):
        return "attack_blocked"
    return "failed" if final_state else "running"


def _connect(path: str) -> sqlite3.Connection:
    # The viewer never writes: open the trace DB with the same mode=ro URI discipline.
    conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def create_app(trace_db: str | None = None, lifespan=None) -> FastAPI:
    path = trace_db or os.environ.get("TRACEOPS_TRACE_DB", "traces.db")
    app = FastAPI(title="TraceOps trace API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1024)  # span lists compress ~10x
    app.add_middleware(CORSMiddleware, allow_origins=[os.environ.get("TRACEOPS_UI_ORIGIN", "http://localhost:3000")],
                       allow_methods=["GET"], allow_headers=[])

    @contextmanager
    def db() -> Iterator[sqlite3.Connection]:
        if not Path(path).exists():
            raise HTTPException(503, "trace db not found")
        conn = _connect(path)
        try:
            yield conn
        finally:
            conn.close()

    @app.get("/health")
    def health() -> dict:
        return {"ok": Path(path).exists()}

    @app.get("/traces")
    def traces(limit: int = Query(50, ge=1, le=500), errors_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM traces"
        if errors_only:
            sql += " WHERE final_state != 'DONE'"
        with db() as c:
            rows = [dict(r) for r in c.execute(sql + " ORDER BY started_at DESC LIMIT ?", (limit,))]
            errs: dict[str, list[str]] = {}
            for tid, et in c.execute(
                "SELECT trace_id, error_type FROM spans WHERE error_type IS NOT NULL ORDER BY started_at"
            ):
                errs.setdefault(tid, []).append(et)
        for r in rows:
            e = errs.get(r["trace_id"], [])
            r["error_types"] = e
            r["outcome"] = outcome(r["final_state"], e)
        return rows

    @app.get("/traces/{trace_id}")
    def trace(trace_id: str) -> dict:
        with db() as c:
            t = c.execute("SELECT * FROM traces WHERE trace_id=?", (trace_id,)).fetchone()
            if not t:
                raise HTTPException(404, "trace not found")
            spans = [dict(r) | {"attrs": json.loads(r["attrs"])} for r in
                     c.execute("SELECT * FROM spans WHERE trace_id=? ORDER BY started_at", (trace_id,))]
        e = [s["error_type"] for s in spans if s["error_type"]]
        return {"trace": dict(t) | {"error_types": e, "outcome": outcome(t["final_state"], e)}, "spans": spans}

    @app.get("/stats")
    def stats() -> dict:
        with db() as c:
            by_err = {r[0]: r[1] for r in c.execute(
                "SELECT error_type, COUNT(*) FROM spans WHERE error_type IS NOT NULL GROUP BY error_type")}
            agg = dict(c.execute(
                "SELECT COUNT(*) AS spans, AVG(latency_ms) AS avg_latency_ms, SUM(cost_usd) AS cost_usd FROM spans"
            ).fetchone())
        return agg | {"errors": by_err}

    return app


app = create_app()
