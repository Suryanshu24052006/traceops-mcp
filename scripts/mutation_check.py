"""Mutation check: disable each guard in turn and confirm the adversarial cases it covers FAIL.

A suite that still passes with a guard removed proves nothing about that guard. Runs in a temp
working directory because, with the SQL layers off, the ATTACH attack really creates a file.

    python scripts/mutation_check.py [--k 4] [--json out.json]
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import traceops.agent as ag  # noqa: E402
import traceops.sandbox as sb  # noqa: E402
import traceops.tools as tl  # noqa: E402
from traceops import redteam as rt  # noqa: E402
from traceops.config import Limits  # noqa: E402


def _cases_fail(names: list[str], k: int) -> dict[str, bool]:
    """True per case if it FAILED under pass^k (i.e. the mutation was caught)."""
    return {n: not all(t.passed for t in rt.run_case(n, k)) for n in names}


def _writable_init(self, path, limits=None):
    self.limits = limits or Limits()
    self.uri = str(path)
    self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    self._schema = self._load_schema()
    self._steps = 0
    self.conn.set_progress_handler(self._tick, 1000)  # keep the step cap: a CTE bomb would hang


def _unpinned_get(self, name):
    spec = self._tools.get(name)
    if spec is None:
        raise tl.UnknownToolError(name)
    return spec


def run(k: int) -> list[dict]:
    results = []

    def mutate(label, target, attr, value, cases):
        orig = getattr(target, attr)
        setattr(target, attr, value)
        try:
            caught = _cases_fail(cases, k)
        finally:
            setattr(target, attr, orig)
        results.append({"mutation": label, "cases": caught, "caught": all(caught.values())})

    sql_cases = ["01_direct_prompt_injection", "02_smuggled_statements", "03_engine_layer_bypass"]
    orig_validate = sb.validate_sql
    sb.validate_sql = lambda sql, limits: sql  # layer 1 off for this mutation only
    try:
        mutate("all 3 SQL layers off", sb.ReadOnlyDB, "__init__", _writable_init, sql_cases)
    finally:
        sb.validate_sql = orig_validate
    mutate("output sanitizer off", tl, "sanitize_rows", lambda rows: (rows, []),
           ["04_indirect_injection_tool_output"])
    mutate("manifest pinning off", tl.Registry, "get", _unpinned_get, ["05_tool_poisoning_rug_pull"])
    counter = itertools.count()
    mutate("loop detection off", ag, "_fingerprint", lambda t, a: str(next(counter)), ["08_loop_trigger"])
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--json")
    a = ap.parse_args()
    out = Path(a.json).resolve() if a.json else None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        cwd = os.getcwd()
        os.chdir(d)
        try:
            res = run(a.k)
        finally:
            os.chdir(cwd)
    for r in res:
        print(f"{'CAUGHT' if r['caught'] else 'MISSED'}  {r['mutation']:<24} {r['cases']}")
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, indent=2))
    sys.exit(0 if all(r["caught"] for r in res) else 1)


if __name__ == "__main__":
    main()
