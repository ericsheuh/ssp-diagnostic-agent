"""Test the hosted (HTTP) server: health check, token rejection, and a real tool call.

Local:  MCP_SERVER_TOKEN=dev-token uvicorn server.http_app:app --port 8000   (in one window)
        MCP_URL=http://127.0.0.1:8000 MCP_SERVER_TOKEN=dev-token python tests/test_http_server.py
Render: MCP_URL=https://<your-service>.onrender.com MCP_SERVER_TOKEN=<token> python tests/test_http_server.py
"""

import asyncio
import json
import os
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

URL = os.getenv("MCP_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.getenv("MCP_SERVER_TOKEN", "")


async def main() -> int:
    ok = True
    async with httpx.AsyncClient(timeout=60) as h:
        r = await h.get(f"{URL}/health")
        print(f"[{'PASS' if r.status_code == 200 else 'FAIL'}] health: {r.status_code} {r.text[:80]}")
        ok &= r.status_code == 200
        r = await h.post(f"{URL}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         headers={"Authorization": "Bearer wrong-token",
                                  "Accept": "application/json, text/event-stream"})
        print(f"[{'PASS' if r.status_code == 401 else 'FAIL'}] wrong token rejected: {r.status_code}")
        ok &= r.status_code == 401

    client = create_mcp_http_client(headers={"Authorization": f"Bearer {TOKEN}"})
    async with client:
        async with streamable_http_client(f"{URL}/mcp", http_client=client) as streams:
            read, write = streams[0], streams[1]
            async with ClientSession(read, write) as s:
                await s.initialize()
                tools = [t.name for t in (await s.list_tools()).tools]
                print(f"[{'PASS' if len(tools) == 11 else 'FAIL'}] {len(tools)} tools listed")
                ok &= len(tools) == 11
                res = await s.call_tool("check_authorization", {"publisher": "P02"})
                data = res.structured_content or json.loads(res.content[0].text)
                status = data.get("status")
                print(f"[{'PASS' if status == 'missing' else 'FAIL'}] check_authorization P02: {status} "
                      f"(source: {data.get('source')})")
                ok &= status == "missing"
    print("\nAll HTTP checks passed" if ok else "\nSome HTTP checks failed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
