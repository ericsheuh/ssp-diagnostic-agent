"""End-to-end check of the path the Streamlit app will use:
Claude API (MCP connector) -> hosted MCP server on Render -> tools.

Needs in .env: ANTHROPIC_API_KEY, MCP_SERVER_TOKEN, MCP_URL (https://<service>.onrender.com)
Run: python tests/test_connector.py
"""

import os
import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
URL = os.getenv("MCP_URL", "").rstrip("/")
TOKEN = os.getenv("MCP_SERVER_TOKEN", "")
if not (URL.startswith("https://") and TOKEN and os.getenv("ANTHROPIC_API_KEY")):
    sys.exit("Set ANTHROPIC_API_KEY, MCP_SERVER_TOKEN and MCP_URL (https://...) in .env first.")

client = anthropic.Anthropic()
resp = client.beta.messages.create(
    model="claude-sonnet-5-5",
    max_tokens=1200,
    betas=["mcp-client-2025-11-20"],
    mcp_servers=[{"type": "url", "url": f"{URL}/mcp", "name": "ssp",
                  "authorization_token": TOKEN}],
    tools=[{"type": "mcp_toolset", "mcp_server_name": "ssp"}],
    messages=[{"role": "user", "content":
               "Use check_authorization on Summit Trail Weekly and tell me the status in one sentence."}],
)

used = [b.name for b in resp.content if b.type == "mcp_tool_use"]
text = " ".join(b.text for b in resp.content if b.type == "text")
print(f"Tools Claude called on the hosted server: {used or 'none'}")
print(f"Answer: {text.strip()}")
print("\nPASS: Claude API reached the hosted server" if used else "\nFAIL: no tool was called")
