"""MCP server for SongBridge (docs/architecture.md 7).

Own minimal implementation of the Model Context Protocol (server side, stdio transport) on top of
the standard library – no `mcp` SDK at runtime (decision E3). `protocol` holds the JSON-RPC 2.0 core
and the tool registry; the SongBridge tools themselves live in `tools` (T29).
"""

from songbridge.mcp.protocol import (
    SUPPORTED_PROTOCOL_VERSIONS,
    McpServer,
    Tool,
    ToolError,
    ToolRegistry,
    ToolResult,
)

__all__ = [
    "SUPPORTED_PROTOCOL_VERSIONS",
    "McpServer",
    "Tool",
    "ToolError",
    "ToolRegistry",
    "ToolResult",
]
