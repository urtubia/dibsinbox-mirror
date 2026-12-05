"""MCP tools. Agent-oriented (not CRUD mirrors): compact output, conversations by number."""

from mcp.server.mcpserver import MCPServer

from app.mcp_server.server import current, tool_errors


def register(server: MCPServer) -> None:
    @server.tool(
        description="Who you're acting as: user, workspace, and what this connection may do."
    )
    @tool_errors
    async def whoami() -> dict:
        info = current().token
        return {
            "user": {"id": str(info.user.id), "name": info.user.name, "email": info.user.email},
            "workspace": {"id": str(info.workspace.id), "name": info.workspace.name},
            "role": info.role.value,
            "scopes": sorted(info.scopes),
            "can_send": "inbox:send" in info.scopes,
        }
