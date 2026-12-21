"""Hosted version of the MCP server (Streamable HTTP), for Render.

Every request to /mcp must carry:  Authorization: Bearer <MCP_SERVER_TOKEN>
GET /health is open, so Render can check the service is up.

Run locally:
  MCP_SERVER_TOKEN=dev-token uvicorn server.http_app:app --port 8000
Render start command:
  uvicorn server.http_app:app --host 0.0.0.0 --port $PORT
"""

import hmac
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from server.server import mcp  # noqa: E402

TOKEN = os.getenv("MCP_SERVER_TOKEN", "")

_mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,   # each request stands alone: simplest to host, no session state
    json_response=True,
    # DNS-rebinding protection guards servers on localhost. This one is public and
    # protected by the bearer token instead, so the Host header check is off.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    host="0.0.0.0",
)


async def _send_json(send, status: int, body: dict, extra_headers=()):
    data = json.dumps(body).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode()),
               *extra_headers]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": data})


async def app(scope, receive, send):
    """Token check in front of the MCP app. Lifespan events pass straight through."""
    if scope["type"] != "http":
        return await _mcp_app(scope, receive, send)

    path = scope.get("path", "")
    if path in ("/", "/health"):
        return await _send_json(send, 200, {"status": "ok", "service": "ssp-diagnostic-agent",
                                            "mcp_endpoint": "/mcp", "auth": "bearer token"})

    if not TOKEN:  # fail closed if the secret was never configured
        return await _send_json(send, 503, {"error": "server token not configured"})

    auth = dict(scope.get("headers", [])).get(b"authorization", b"").decode()
    supplied = auth[7:] if auth.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(supplied, TOKEN):
        return await _send_json(send, 401, {"error": "unauthorized"},
                                [(b"www-authenticate", b'Bearer realm="ssp-diagnostic-agent"')])

    return await _mcp_app(scope, receive, send)
