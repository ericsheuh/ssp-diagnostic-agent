"""SSP Diagnostic Agent: MCP server.

Phase 0: a hello-world server to confirm Claude Desktop can see and call tools.
Real tools (authorization checks and deal health diagnostics) arrive in Phase 3.
"""

from mcp.server.mcpserver import MCPServer

mcp = MCPServer(
    name="ssp-diagnostic-agent",
    instructions=(
        "Diagnostic tools for a fictional SSP (Exchange Z): ads.txt and "
        "sellers.json authorization checks plus deal health diagnostics."
    ),
)


@mcp.tool()
def ping(name: str = "Eric") -> str:
    """Health check. Confirms the SSP Diagnostic Agent server is connected."""
    return f"Hi {name}, the SSP Diagnostic Agent server is connected and working."


if __name__ == "__main__":
    mcp.run()  # stdio transport for local Claude Desktop testing
