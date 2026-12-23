"""MCP server configuration helpers."""

from __future__ import annotations

import fnmatch

from app.core.config import get_settings

# Hidden unless MCP__TOOL_ALLOWLIST names the tool exactly; a pattern (``*``,
# ``extract_*``) never matches one, so an allowlist written before the tool
# existed does not start exposing it.
DEFAULT_OFF_TOOLS: frozenset[str] = frozenset({"extract_design"})  # spends Figma API calls


def is_tool_allowed(tool_name: str) -> bool:
    """Check if a tool name passes the operator allowlist filter."""
    settings = get_settings()
    allowlist = settings.mcp.tool_allowlist
    if tool_name in DEFAULT_OFF_TOOLS:
        return tool_name in allowlist
    if not allowlist:
        return True  # empty = all allowed
    return any(fnmatch.fnmatch(tool_name, pattern) for pattern in allowlist)
