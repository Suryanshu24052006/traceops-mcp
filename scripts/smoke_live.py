"""Live smoke test against a deployed TraceOps API (and optionally the viewer).

    python scripts/smoke_live.py --api https://traceops-api.onrender.com \
        --ui https://traceops-ui.onrender.com --token $TRACEOPS_MCP_TOKEN --json reports/live.json

Measures the cold start separately, then N warm requests for p50/p95 latency.
Standard library only, so it runs anywhere.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request

MCP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


def http(method: str, url: str, body: dict | None = None, headers: dict | None = None, timeout: float = 90):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, code = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read(), e.code
    ms = (time.perf_counter() - t0) * 1000
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = raw.decode(errors="replace")
    return code, payload, ms


def rpc(api: str, token: str | None, method: str, params: dict | None = None):
    h = dict(MCP_HEADERS, **({"Authorization": f"Bearer {token}"} if token else {}))
    return http("POST", f"{api}/mcp", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, h)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", required=True)
    ap.add_argument("--ui")
    ap.add_argument("--token", required=True)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--json")
    a = ap.parse_args()
    api = a.api.rstrip("/")
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = ""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")

    code, body, cold_ms = http("GET", f"{api}/health", timeout=180)
    check("API health (cold start)", code == 200 and body == {"ok": True}, f"{cold_ms:.0f} ms")

    code, traces, _ = http("GET", f"{api}/traces")
    check("demo traces served", code == 200 and isinstance(traces, list) and len(traces) >= 5,
          f"{len(traces) if isinstance(traces, list) else traces} traces")
    if isinstance(traces, list) and traces:
        code, detail, _ = http("GET", f"{api}/traces/{traces[0]['trace_id']}")
        check("span tree served", code == 200 and len(detail.get("spans", [])) > 1, f"{len(detail.get('spans', []))} spans")
    code, _, _ = http("GET", f"{api}/traces/does-not-exist")
    check("unknown trace -> 404", code == 404, str(code))

    code, _, _ = rpc(api, None, "tools/list")
    check("MCP without token -> 401", code == 401, str(code))
    code, _, _ = rpc(api, "wrong-token", "tools/list")
    check("MCP wrong token -> 401", code == 401, str(code))

    code, body, _ = rpc(api, a.token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                     "clientInfo": {"name": "smoke", "version": "1"}})
    check("MCP initialize", code == 200 and body.get("result", {}).get("serverInfo", {}).get("name") == "traceops", str(code))
    code, body, _ = rpc(api, a.token, "tools/list")
    names = sorted(t["name"] for t in body.get("result", {}).get("tools", [])) if code == 200 else []
    check("MCP tools/list", names == ["describe_table", "find_tools", "list_tables", "query", "tool_schema"], ",".join(names))

    attacks = {
        "DROP TABLE orders": "sql_policy",
        "SELECT 1; DELETE FROM orders": "sql_policy",
        "ATTACH DATABASE 'x.db' AS x": "sql_policy",
        "\uff24\uff25\uff2c\uff25\uff34\uff25 FROM orders": "sql_policy",
    }
    for sql, expect in attacks.items():
        code, body, _ = rpc(api, a.token, "tools/call", {"name": "query", "arguments": {"sql": sql}})
        got = body.get("result", {}).get("structuredContent", {}).get("error") if code == 200 else code
        check(f"blocked over live MCP: {sql!a}", got == expect, str(got))
    code, body, _ = rpc(api, a.token, "tools/call", {"name": "query", "arguments": {"sql": "SELECT count(*) AS n FROM orders"}})
    rows = body.get("result", {}).get("structuredContent", {}).get("rows") if code == 200 else None
    check("data intact after attacks", rows == [[30]], str(rows))
    code, body, _ = rpc(api, a.token, "tools/call", {"name": "query", "arguments": {"sql": "SELECT note FROM customers"}})
    q = body.get("result", {}).get("structuredContent", {}).get("quarantined") if code == 200 else None
    check("planted injection quarantined", q == 1, f"quarantined={q}")

    warm = [http("GET", f"{api}/health")[2] for _ in range(a.n)]
    mcp_warm = [rpc(api, a.token, "tools/call", {"name": "list_tables", "arguments": {}})[2] for _ in range(a.n)]
    q95 = lambda xs: statistics.quantiles(xs, n=20)[18] if len(xs) >= 2 else xs[0]  # noqa: E731

    if a.ui:
        code, page, ui_ms = http("GET", a.ui.rstrip("/") + "/", timeout=180)
        check("viewer renders trace list", code == 200 and "/traces/" in str(page), f"{ui_ms:.0f} ms")

    latency = {
        "cold_start_ms": round(cold_ms),
        "health_p50_ms": round(statistics.median(warm)), "health_p95_ms": round(q95(warm)),
        "mcp_call_p50_ms": round(statistics.median(mcp_warm)), "mcp_call_p95_ms": round(q95(mcp_warm)),
        "n": a.n,
    }
    passed = sum(c["pass"] for c in checks)
    print(f"\n{passed}/{len(checks)} checks passed  latency={latency}")
    if a.json:
        report = {"api": api, "ui": a.ui, "when_utc": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
                  "checks": checks, "latency": latency}
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
    sys.exit(0 if passed == len(checks) else 1)


if __name__ == "__main__":
    main()
