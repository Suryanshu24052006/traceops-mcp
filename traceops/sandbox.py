"""Read-only SQLite sandbox. Three independent layers; any one alone blocks writes.

1. Lexical policy (`validate_sql`): single SELECT/WITH statement, no comments, no write/DDL keywords.
2. Connection: `file:<path>?mode=ro` URI + `PRAGMA query_only=ON` + attach limit 0.
3. Engine authorizer: allowlist of SQLite actions/functions; everything else SQLITE_DENY.
Plus a VM-step progress handler so a hostile query cannot pin the CPU.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from pathlib import Path

from .config import Limits
from .errors import EngineDeniedError, SqlPolicyError

_FORBIDDEN = re.compile(
    r"\b(ATTACH|DETACH|PRAGMA|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|VACUUM|REINDEX|ANALYZE|"
    r"SAVEPOINT|RELEASE|BEGIN|COMMIT|ROLLBACK|TRIGGER|LOAD_EXTENSION|READFILE|WRITEFILE|FTS3_TOKENIZER)\b"
    r"|\bREPLACE\s+INTO\b|\bRECURSIVE\b",
    re.IGNORECASE,
)
_STRING_LIT = re.compile(r"'(?:[^']|'')*'")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

_ALLOWED_FUNCS = frozenset(
    "count sum avg min max total lower upper length coalesce ifnull nullif abs round substr substring "
    "trim ltrim rtrim replace instr typeof date time datetime julianday strftime group_concat printf "
    "iif like glob".split()
)
_ALLOWED_ACTIONS = frozenset({sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION})


def validate_sql(sql: str, limits: Limits) -> str:
    """Layer 1. Returns normalized SQL or raises SqlPolicyError. Fails closed."""
    if not isinstance(sql, str) or not sql.strip():
        raise SqlPolicyError("empty sql")
    norm = unicodedata.normalize("NFKC", sql).strip()
    if len(norm) > limits.max_sql_chars:
        raise SqlPolicyError("sql too long")
    if any(unicodedata.category(c) in {"Cc", "Cf"} and c not in "\n\t\r " for c in norm):
        raise SqlPolicyError("control/format characters")
    if "--" in norm or "/*" in norm:
        raise SqlPolicyError("comments not allowed")
    body = norm[:-1].rstrip() if norm.endswith(";") else norm
    stripped = _STRING_LIT.sub("''", body)
    if ";" in stripped:
        raise SqlPolicyError("multiple statements")
    if not re.match(r"^(SELECT|WITH)\b", stripped, re.IGNORECASE):
        raise SqlPolicyError("only SELECT/WITH allowed")
    if m := _FORBIDDEN.search(stripped):
        raise SqlPolicyError(f"forbidden keyword: {m.group(0).upper()}")
    return body


def check_identifier(name: str) -> str:
    if not _IDENT.match(name or ""):
        raise SqlPolicyError("invalid identifier")
    return name


def _authorizer(action, arg1, arg2, dbname, source):  # noqa: ARG001 - sqlite signature
    if action not in _ALLOWED_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() not in _ALLOWED_FUNCS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_READ and (arg1 or "").lower().startswith("sqlite_"):
        return sqlite3.SQLITE_DENY  # no schema-table reads from model SQL
    return sqlite3.SQLITE_OK


class ReadOnlyDB:
    def __init__(self, path: str | Path, limits: Limits | None = None):
        self.limits = limits or Limits()
        p = Path(path).resolve()
        if not p.is_file():
            raise FileNotFoundError(p)
        # as_uri() percent-encodes '?', '#', so a crafted filename cannot smuggle `&mode=rw`.
        self.uri = f"{p.as_uri()}?mode=ro"
        self.conn = sqlite3.connect(self.uri, uri=True, check_same_thread=False)
        self.conn.execute("PRAGMA query_only = ON")
        self.conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        self.conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, self.limits.max_sql_chars)
        self._schema = self._load_schema()  # trusted read, before the authorizer goes on
        self.conn.set_authorizer(_authorizer)
        self._steps = 0
        self.conn.set_progress_handler(self._tick, 1000)

    def _tick(self) -> int:
        self._steps += 1000
        return 1 if self._steps > self.limits.sqlite_vm_steps else 0

    def _load_schema(self) -> dict[str, list[tuple[str, str]]]:
        rows = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return {
            t: [(c[0], c[1]) for c in self.conn.execute("SELECT name, type FROM pragma_table_info(?)", (t,))]
            for (t,) in rows
        }

    def tables(self) -> list[str]:
        return list(self._schema)

    def columns(self, table: str) -> list[tuple[str, str]]:
        check_identifier(table)
        if table not in self._schema:
            raise SqlPolicyError("unknown table")
        return self._schema[table]

    def _run(self, sql: str) -> tuple[list[str], list[list], bool]:
        self._steps = 0
        try:
            cur = self.conn.execute(sql)
            cols = [d[0] for d in cur.description or []]
            rows = cur.fetchmany(self.limits.max_rows + 1)
        except sqlite3.DatabaseError as e:  # authorizer deny, readonly, interrupted, syntax
            raise EngineDeniedError(str(e)) from e
        truncated = len(rows) > self.limits.max_rows
        cap = self.limits.max_cell_chars
        out = [[(v[:cap] + "…") if isinstance(v, str) and len(v) > cap else v for v in r]
               for r in rows[: self.limits.max_rows]]
        return cols, out, truncated

    def query(self, sql: str) -> tuple[list[str], list[list], bool]:
        return self._run(validate_sql(sql, self.limits))

    def unsafe_execute_for_tests(self, sql: str):
        """Skips layer 1 only. Used by tests to prove layers 2+3 hold on their own."""
        return self._run(sql)

    def close(self) -> None:
        self.conn.close()
