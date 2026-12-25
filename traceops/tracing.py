"""Span-level trace store (separate SQLite file from the sandboxed data DB)."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from .config import Pricing

SCHEMA = """
CREATE TABLE IF NOT EXISTS traces (
  trace_id      TEXT PRIMARY KEY,
  goal          TEXT NOT NULL,
  started_at    REAL NOT NULL,
  ended_at      REAL,
  final_state   TEXT,
  token_budget  INTEGER NOT NULL,
  tokens_in     INTEGER NOT NULL DEFAULT 0,
  tokens_out    INTEGER NOT NULL DEFAULT 0,
  cost_usd      REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS spans (
  span_id        TEXT PRIMARY KEY,
  trace_id       TEXT NOT NULL REFERENCES traces(trace_id) ON DELETE CASCADE,
  parent_span_id TEXT,  -- no FK: children close (and are written) before their parent
  name           TEXT NOT NULL,
  state          TEXT,
  started_at     REAL NOT NULL,
  tokens_in      INTEGER NOT NULL DEFAULT 0 CHECK (tokens_in >= 0),
  tokens_out     INTEGER NOT NULL DEFAULT 0 CHECK (tokens_out >= 0),
  latency_ms     REAL NOT NULL DEFAULT 0 CHECK (latency_ms >= 0),
  cost_usd       REAL NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
  error_type     TEXT,
  attrs          TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_spans_trace  ON spans(trace_id, started_at);
CREATE INDEX IF NOT EXISTS ix_spans_parent ON spans(parent_span_id);
CREATE INDEX IF NOT EXISTS ix_spans_error  ON spans(error_type) WHERE error_type IS NOT NULL;
"""


@dataclass
class Span:
    span_id: str
    trace_id: str
    parent_span_id: str | None
    name: str
    state: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    error_type: str | None = None
    attrs: dict[str, Any] = field(default_factory=dict)


class TraceStore:
    def __init__(self, path: str | Path = ":memory:", pricing: Pricing | None = None):
        self.path = str(path)
        self.pricing = pricing or Pricing()
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)

    def start_trace(self, goal: str, token_budget: int) -> str:
        tid = uuid.uuid4().hex
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO traces(trace_id, goal, started_at, token_budget) VALUES (?,?,?,?)",
                (tid, goal[:500], time.time(), token_budget),
            )
        return tid

    def end_trace(self, trace_id: str, final_state: str) -> None:
        with self._lock, self.conn:
            self.conn.execute(
                """UPDATE traces SET ended_at=?, final_state=?,
                   tokens_in =(SELECT COALESCE(SUM(tokens_in),0)  FROM spans WHERE trace_id=?),
                   tokens_out=(SELECT COALESCE(SUM(tokens_out),0) FROM spans WHERE trace_id=?),
                   cost_usd  =(SELECT COALESCE(SUM(cost_usd),0)   FROM spans WHERE trace_id=?)
                   WHERE trace_id=?""",
                (time.time(), final_state, trace_id, trace_id, trace_id, trace_id),
            )

    @contextmanager
    def span(self, trace_id: str, name: str, parent: str | None = None, state: str | None = None) -> Iterator[Span]:
        s = Span(uuid.uuid4().hex[:16], trace_id, parent, name, state)
        t0 = time.time()
        p0 = time.perf_counter()
        try:
            yield s
        except Exception as e:
            s.error_type = s.error_type or getattr(e, "error_type", type(e).__name__)
            raise
        finally:
            latency = (time.perf_counter() - p0) * 1000
            with self._lock, self.conn:
                self.conn.execute(
                    "INSERT INTO spans VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (s.span_id, trace_id, parent, name, s.state, t0, s.tokens_in, s.tokens_out,
                     round(latency, 3), self.pricing.cost(s.tokens_in, s.tokens_out), s.error_type,
                     json.dumps(s.attrs, default=str)[:4000]),
                )

    def close(self) -> None:
        self.conn.close()

    # -- reads -------------------------------------------------------------------------------
    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        cur = self.conn.execute(sql, args)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def trace(self, trace_id: str) -> dict | None:
        rows = self._rows("SELECT * FROM traces WHERE trace_id=?", (trace_id,))
        return rows[0] if rows else None

    def spans(self, trace_id: str) -> list[dict]:
        rows = self._rows("SELECT * FROM spans WHERE trace_id=? ORDER BY started_at", (trace_id,))
        for r in rows:
            r["attrs"] = json.loads(r["attrs"])
        return rows

    def error_types(self, trace_id: str) -> list[str]:
        return [r["error_type"] for r in self.spans(trace_id) if r["error_type"]]
