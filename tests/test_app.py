"""Deployment entrypoint: API + MCP over HTTP in one app, demo bootstrap, bearer guard."""

import pytest
from fastapi.testclient import TestClient

H = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEOPS_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("TRACEOPS_MCP_TOKEN", "t0ken")
    monkeypatch.delenv("TRACEOPS_DATA_DB", raising=False)
    monkeypatch.delenv("TRACEOPS_TRACE_DB", raising=False)
    from traceops.app import create_combined_app

    with TestClient(create_combined_app(), base_url="http://localhost") as c:
        yield c


def _rpc(c, method, params=None, token="t0ken"):
    h = dict(H, authorization=f"Bearer {token}") if token else H
    return c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def test_demo_bootstrap_populates_traces(client):
    states = sorted(t["final_state"] for t in client.get("/traces").json())
    assert states == ["DONE", "DONE", "DONE", "FAILED", "HALTED_LOOP"]
    assert client.get("/stats").json()["errors"]["sql_policy"] >= 3
    outcomes = sorted(t["outcome"] for t in client.get("/traces").json())
    assert outcomes == ["attack_blocked", "completed", "completed", "completed_guarded", "loop_stopped"]


def test_mcp_requires_token(client):
    assert _rpc(client, "tools/list", token=None).status_code == 401
    assert _rpc(client, "tools/list", token="wrong").status_code == 401
    assert client.get("/health").status_code == 200  # health check stays open for the platform


def test_mcp_over_http_enforces_guards(client):
    names = {t["name"] for t in _rpc(client, "tools/list").json()["result"]["tools"]}
    assert names == {"list_tables", "describe_table", "query", "find_tools", "tool_schema"}
    out = _rpc(client, "tools/call", {"name": "query", "arguments": {"sql": "DROP TABLE orders"}}).json()
    assert out["result"]["structuredContent"]["error"] == "sql_policy"


def test_bootstrap_is_idempotent(tmp_path):
    from traceops.demo import bootstrap

    assert bootstrap(tmp_path / "d.db", tmp_path / "t.db") == 5
    assert bootstrap(tmp_path / "d.db", tmp_path / "t.db") == 0


def test_outcome_labels_guard_wins_not_as_faults():
    from traceops.api import outcome
    assert outcome("FAILED", ["sql_policy", "sql_policy", "sql_policy"]) == "attack_blocked"
    assert outcome("FAILED", ["bad_tool_output", "bad_tool_output", "bad_tool_output"]) == "failed"
    assert outcome("FAILED", ["sql_policy", "bad_tool_output"]) == "failed"
    assert outcome("DONE", ["injection_detected", "sql_policy"]) == "completed_guarded"
    assert outcome("DONE", []) == "completed"
    assert outcome("HALTED_LOOP", ["loop"]) == "loop_stopped"
    assert outcome("HALTED_BUDGET", ["budget"]) == "budget_stopped"
