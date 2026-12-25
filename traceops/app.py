"""Production entrypoint: trace API + MCP (streamable HTTP) in one ASGI app, one process.

    uvicorn traceops.app:app --host 0.0.0.0 --port $PORT

Routes:  /health  /traces  /traces/{id}  /stats  (read-only)   ·   /mcp  (MCP endpoint)
One service instead of two: a single trace DB file, no cross-service network hop, half the
instance hours. MCP runs stateless with JSON responses so idle spin-downs and restarts never
strand a session.
"""

from __future__ import annotations

import hmac
import os
from pathlib import Path

from .api import create_app
from .demo import bootstrap
from .server import build_server


class BearerGuard:
    """ASGI middleware: if TRACEOPS_MCP_TOKEN is set, /mcp requires `Authorization: Bearer <token>`."""

    def __init__(self, app, token: str | None, prefix: str = "/mcp"):
        self.app, self.token, self.prefix = app, (token or "").encode(), prefix

    async def __call__(self, scope, receive, send):
        if self.token and scope["type"] == "http" and scope["path"].startswith(self.prefix):
            auth = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(auth, b"Bearer " + self.token):  # constant-time
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
        await self.app(scope, receive, send)


def _allowed_hosts() -> list[str] | None:
    hosts = [h.strip() for h in os.environ.get("TRACEOPS_ALLOWED_HOSTS", "").split(",") if h.strip()]
    if render_host := os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
        hosts.append(render_host)
    return hosts or None  # None keeps FastMCP's localhost-only DNS-rebinding protection


def create_combined_app():
    data_dir = Path(os.environ.get("TRACEOPS_DATA_DIR", "var"))
    data_db = os.environ.get("TRACEOPS_DATA_DB", str(data_dir / "data.db"))
    trace_db = os.environ.get("TRACEOPS_TRACE_DB", str(data_dir / "traces.db"))
    if os.environ.get("TRACEOPS_SEED_DEMO", "1") == "1":
        bootstrap(data_db, trace_db)
    mcp, _store = build_server(data_db, trace_db)
    # Embedded http_app() leaves DNS-rebinding protection OFF unless asked; turn it on explicitly.
    # "auto" + an explicit host list rejects any other Host header with 421.
    mcp_app = mcp.http_app(path="/mcp", stateless_http=True, json_response=True,
                           host_origin_protection="auto", allowed_hosts=_allowed_hosts())
    api = create_app(trace_db, lifespan=mcp_app.lifespan)  # API routes are matched before the mount
    api.mount("/", mcp_app)
    return BearerGuard(api, os.environ.get("TRACEOPS_MCP_TOKEN"))


app = create_combined_app()
