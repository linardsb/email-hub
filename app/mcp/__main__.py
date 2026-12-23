"""Stdio entry point for local MCP clients (Claude Desktop, Cursor, Claude Code).

Usage, from the repo root with the project's Python environment:
    python -m app.mcp

Configure in the client (``mcp-config.json`` holds the same block):
    {"mcpServers": {"email-hub": {
        "command": "python", "args": ["-m", "app.mcp"]
    }}}

The block works only when the client launches it from the repo root with the
project's Python on PATH, for example a client started from a shell in
``<repo root>`` with the virtual environment active. Otherwise the server does
not start: ``python`` is not found, or there is ``No module named 'app'``. The
env file is also looked up in the folder the server starts in, so a
``MCP__STDIO_SCOPE`` set there takes effect only from the repo root.

No token is read. Whoever can start the process gets the scope set in
``MCP__STDIO_SCOPE``: ``read`` by default; ``write`` and ``admin`` include the
lower ones. A tool above that scope is refused, and the refusal names the
setting. ``MCP__ENABLED`` only gates HTTP.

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
from app.mcp.auth import current_scopes_var, scope_hint_var, scopes_up_to
from app.mcp.server import create_mcp_server

_SCOPE_HINT = (
    "This local session's scope is set by MCP__STDIO_SCOPE. "
    "The operator can raise it to the required scope and restart the server."
)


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

    # The tools' tables have foreign keys to these; the web app loads them with
    # its routes. Not at module top: loading them logs, and stdout must be claimed.
    import app.email_engine.models  # pyright: ignore[reportUnusedImport]
    import app.templates.models  # noqa: F401  # pyright: ignore[reportUnusedImport]

    current_scopes_var.set(frozenset(scopes_up_to(settings.mcp.stdio_scope)))
    scope_hint_var.set(_SCOPE_HINT)
    anyio.run(_serve, create_mcp_server(), protocol)


if __name__ == "__main__":
    main()
