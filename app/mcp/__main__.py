"""Stdio entry point for local MCP clients (Claude Desktop, Cursor, Claude Code).

Usage, from the repo root with the project's Python environment:
    python -m app.mcp

Configure in the client:
    {"mcpServers": {"email-hub": {
        "command": "python", "args": ["-m", "app.mcp"]
    }}}

No token is read. Whoever can start the process gets the scope set in
``MCP__STDIO_SCOPE``: ``read`` by default; ``write`` and ``admin`` include the
lower ones. A tool above that scope is refused. ``MCP__ENABLED`` only gates HTTP.

Stdout carries only MCP messages. Logs, and anything else the process prints,
go to stderr.
"""

import os
import sys
from typing import TextIO

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.stdio import stdio_server

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.mcp.auth import current_scopes_var, scopes_up_to
from app.mcp.server import create_mcp_server


def _claim_stdout() -> TextIO:
    """Reserve the real stdout for MCP messages and return it as a text stream.

    File descriptor 1 then points at stderr, so every other writer (logs,
    prints, library handlers, child processes) ends up there.
    """
    sys.stdout.flush()
    protocol = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    return protocol


async def _serve(mcp: FastMCP, protocol: TextIO) -> None:
    """Serve MCP on stdin and ``protocol``.

    ``mcp.run(transport="stdio")`` is not used because it always writes to
    ``sys.stdout``, which would share the stream with every other writer again.
    """
    server = mcp._mcp_server
    async with stdio_server(stdout=anyio.wrap_file(protocol)) as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    """Run the MCP server in stdio transport mode."""
    protocol = _claim_stdout()  # first: loading the settings can already log
    settings = get_settings()
    setup_logging(log_level=settings.log_level, pii_redaction=settings.logging_pii_redaction)
    current_scopes_var.set(frozenset(scopes_up_to(settings.mcp.stdio_scope)))
    anyio.run(_serve, create_mcp_server(), protocol)


if __name__ == "__main__":
    main()
