"""Tests for the stdio entry point (``python -m app.mcp``).

Everything runs in a subprocess: the entry point redirects fd 1, which inside
pytest would be pytest's own stdout. The tests speak raw JSON-RPC because the
official client skips the non-JSON lines these tests exist to catch.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from asyncio.subprocess import DEVNULL, PIPE, Process
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest_asyncio

_REPO_ROOT = Path(__file__).resolve().parents[3]
_EMAIL_HTML = (_REPO_ROOT / "app/ai/templates/library/minimal_text.html").read_text(
    encoding="utf-8"
)

_TIMEOUT_S = 60
# A reply is one line and may carry a whole email; asyncio's default readline limit is 64 KiB.
_LINE_LIMIT = 4 * 1024 * 1024


@dataclass(frozen=True)
class ToolReply:
    is_error: bool
    text: str


@dataclass(frozen=True)
class StdioSession:
    css_optimize: ToolReply
    chaos_test: ToolReply
    stdout_lines: list[str]
    stderr: str


def _server_env(scope: str) -> dict[str, str]:
    return {
        **os.environ,
        "LOG_LEVEL": "INFO",
        "MCP__TOOL_ALLOWLIST": "[]",
        "MCP__STDIO_SCOPE": scope,
        # A typo'd nested variable makes config log a warning before the server exists.
        "AUT__TYPO": "1",
    }


async def _send(proc: Process, message: dict[str, Any]) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
    await proc.stdin.drain()


async def _read_line(proc: Process, lines: list[str]) -> str | None:
    """Record and return the next stdout line, or None at EOF."""
    assert proc.stdout is not None
    raw = await asyncio.wait_for(proc.stdout.readline(), _TIMEOUT_S)
    if not raw:
        return None
    lines.append(raw.decode().rstrip("\n"))
    return lines[-1]


def _parse(line: str) -> dict[str, Any] | None:
    """Return the JSON-RPC message on this line, or None if it is anything else."""
    try:
        message = json.loads(line)
    except ValueError:
        return None
    if not isinstance(message, dict):
        return None
    rpc = cast("dict[str, Any]", message)
    return rpc if rpc.get("jsonrpc") == "2.0" else None


async def _request(
    proc: Process, lines: list[str], request_id: int, method: str, params: dict[str, Any]
) -> dict[str, Any]:
    """Send one request and wait for its result.

    Lines that are not the reply are skipped here; ``lines`` keeps them for the purity test.
    """
    await _send(proc, {"id": request_id, "method": method, "params": params})
    while (line := await _read_line(proc, lines)) is not None:
        message = _parse(line)
        if message is not None and message.get("id") == request_id:
            result: dict[str, Any] = message["result"]
            return result
    raise AssertionError(f"server closed stdout before replying to {method}")


async def _call_tool(
    proc: Process, lines: list[str], request_id: int, name: str, html: str
) -> ToolReply:
    params = {"name": name, "arguments": {"html": html}}
    result = await _request(proc, lines, request_id, "tools/call", params)
    return ToolReply(is_error=result["isError"], text=result["content"][0]["text"])


async def _run_session(scope: str, *, chaos_html: str) -> StdioSession:
    """Run one whole session: handshake, both tool calls, close stdin, read to EOF."""
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.mcp",
        cwd=_REPO_ROOT,
        env=_server_env(scope),
        stdin=PIPE,
        stdout=PIPE,
        stderr=PIPE,
        limit=_LINE_LIMIT,
    )
    assert proc.stdin is not None
    assert proc.stderr is not None
    # Drained concurrently, so a full stderr pipe cannot block the server.
    stderr_task = asyncio.create_task(proc.stderr.read())
    lines: list[str] = []
    try:
        handshake = {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test-stdio", "version": "0"},
        }
        await _request(proc, lines, 1, "initialize", handshake)
        await _send(proc, {"method": "notifications/initialized"})
        css_optimize = await _call_tool(proc, lines, 2, "css_optimize", _EMAIL_HTML)
        chaos_test = await _call_tool(proc, lines, 3, "chaos_test", chaos_html)

        proc.stdin.close()
        while await _read_line(proc, lines) is not None:
            pass
        await asyncio.wait_for(proc.wait(), _TIMEOUT_S)
        stderr = await asyncio.wait_for(stderr_task, _TIMEOUT_S)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        stderr_task.cancel()
    return StdioSession(css_optimize, chaos_test, lines, stderr.decode())


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def read_session() -> StdioSession:
    return await _run_session("read", chaos_html=_EMAIL_HTML)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def write_session() -> StdioSession:
    # Empty HTML: chaos_test answers from its input check, past the scope gate but before any work.
    return await _run_session("write", chaos_html="")


# Tools swallow their own exceptions and still report isError false, so the tests check the text.


def test_read_scope_allows_read_tool(read_session: StdioSession) -> None:
    reply = read_session.css_optimize
    assert not reply.is_error, reply.text
    assert "CSS Compiled" in reply.text


def test_read_scope_denies_write_tool(read_session: StdioSession) -> None:
    reply = read_session.chaos_test
    assert reply.is_error, reply.text
    assert "requires scope 'write'" in reply.text
    assert "MCP__STDIO_SCOPE" in reply.text


def test_stdout_carries_only_json_rpc(read_session: StdioSession) -> None:
    stray = [line[:200] for line in read_session.stdout_lines if _parse(line) is None]
    assert stray == []


def test_logs_land_on_stderr(read_session: StdioSession) -> None:
    events = ("config.unknown_env_var", "mcp.server_created", "mcp.scope_denied")
    missing = [event for event in events if event not in read_session.stderr]
    assert missing == []


def test_write_scope_allows_read_and_write_tools(write_session: StdioSession) -> None:
    css_optimize, chaos_test = write_session.css_optimize, write_session.chaos_test
    assert not css_optimize.is_error, css_optimize.text
    assert "CSS Compiled" in css_optimize.text
    assert not chaos_test.is_error, chaos_test.text
    assert chaos_test.text == "HTML input is empty."


async def test_claim_stdout_sends_stray_writers_to_stderr() -> None:
    # print goes through sys.stdout; os.write proves that fd 1 itself moved.
    script = (
        "import os\n"
        "from app.mcp.__main__ import _claim_stdout\n"
        "stream = _claim_stdout()\n"
        "print('stray print')\n"
        "os.write(1, b'stray bytes\\n')\n"
        "stream.write('protocol\\n')\n"
        "stream.flush()\n"
    )
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-c", script, cwd=_REPO_ROOT, stdout=PIPE, stderr=PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), _TIMEOUT_S)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    assert proc.returncode == 0, stderr.decode()
    assert stdout.decode() == "protocol\n"
    assert "stray print" in stderr.decode()
    assert "stray bytes" in stderr.decode()


async def test_qa_check_tables_can_resolve_their_foreign_keys() -> None:
    # An unresolved key fails qa_check when it saves its result. With no stdin, main() sets
    # the process up, serves nothing and returns. The service is what qa_check loads on
    # its first call. No database is needed.
    script = (
        "from app.mcp.__main__ import main\n"
        "main()\n"
        "import app.qa_engine.service\n"
        "from app.core.database import Base\n"
        "for table in Base.metadata.tables.values():\n"
        "    for key in table.foreign_keys:\n"
        "        key.column\n"
    )
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-c", script, cwd=_REPO_ROOT, stdin=DEVNULL, stdout=DEVNULL, stderr=PIPE
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), _TIMEOUT_S)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    assert proc.returncode == 0, stderr.decode()
