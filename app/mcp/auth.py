"""MCP authentication and per-tool scope enforcement.

Over HTTP, clients pass the same bearer token used for REST API calls; it is
checked by the same rules as REST (``verify_access_token``: an unrevoked access
token; ``resolve_active_user``: its user exists and is active) and the token's
role decides the scopes. Over stdio there is no token:
``MCP__STDIO_SCOPE`` decides them. Either way the scopes land in
``current_scopes_var``, which ``require_scope`` checks before a tool runs.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any, TypeVar, get_args

from mcp.server.fastmcp.exceptions import ToolError

from app.core.config import MCPScope
from app.core.logging import get_logger

logger = get_logger(__name__)

_SCOPES: tuple[MCPScope, ...] = get_args(MCPScope)  # lowest first

# Scopes granted to the current caller. ``MCPAuthMiddleware`` sets it per HTTP
# request, before the request reaches the FastMCP tool dispatcher; the stdio
# entry point sets it once per process. The setter and the tool handler run in
# the same asyncio task chain, so ContextVar is the cleanest cross-cutting
# transport that does not require touching the FastMCP context object's
# internals.
current_scopes_var: ContextVar[frozenset[str] | None] = ContextVar(
    "mcp_current_scopes", default=None
)

# What a refused caller can do about it, added to the refusal. Set by an entry
# point whose scopes the operator configures; HTTP callers have a role instead.
scope_hint_var: ContextVar[str] = ContextVar("mcp_scope_hint", default="")

F = TypeVar("F", bound=Callable[..., Any])


async def verify_mcp_token(token: str) -> dict[str, str] | None:
    """Verify a bearer token and return access info.

    Returns a dict with client_id and scopes if valid, None otherwise.
    """
    # Lazy: app.core.scoped_db imports app.auth.dependencies, and this module loads early.
    from app.auth.dependencies import UserRefused, resolve_active_user
    from app.auth.token import AccessRefused, verify_access_token
    from app.core.scoped_db import get_system_db_context

    try:
        payload = await verify_access_token(token)
        if isinstance(payload, AccessRefused):
            logger.warning("mcp.auth_failed", reason=payload.reason)
            return None
        # System-scoped: pre-auth resolver, no user yet. UserRepository is tenant-exempt.
        async with get_system_db_context() as db:
            user = await resolve_active_user(db, payload.sub)
        if isinstance(user, UserRefused):
            logger.warning("mcp.auth_failed", reason=user.reason, user_id=user.user_id)
            return None
        return {
            "client_id": str(payload.sub),
            "role": payload.role,
            "scopes": ",".join(_role_to_scopes(payload.role)),
        }
    except Exception as exc:
        logger.warning("mcp.auth_error", error_type=type(exc).__name__)
        return None


def _role_to_scopes(role: str) -> list[str]:
    """Map Hub roles to MCP scopes."""
    highest: dict[str, MCPScope] = {"admin": "admin", "developer": "write", "viewer": "read"}
    return scopes_up_to(highest.get(role, "read"))


def scopes_up_to(scope: MCPScope) -> list[str]:
    """Return ``scope`` and every scope below it, lowest first."""
    return list(_SCOPES[: _SCOPES.index(scope) + 1])


def require_scope(scope: MCPScope) -> Callable[[F], F]:
    """Marker decorator: declare the scope a tool requires to execute.

    Wraps the tool with a permission check that reads the caller's
    scope set from ``current_scopes_var`` and raises ``ToolError`` if
    the required scope is missing. Also tags the wrapper with
    ``_mcp_required_scope`` so the server-side default-deny startup
    check can audit tool registrations.

    Decorator order at definition site MUST be::

        @mcp.tool()
        @require_scope("write")
        async def my_tool(...): ...

    so FastMCP sees the wrapped function. The cache wrapper applied in
    ``_wrap_cacheable_tools`` runs *inside* this scope check (deny
    before cache lookup).
    """
    if scope not in _SCOPES:
        raise ValueError(f"unknown scope {scope!r}; expected one of {sorted(_SCOPES)}")

    def decorator(fn: F) -> F:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            scopes = current_scopes_var.get()
            if scopes is None or scope not in scopes:
                tool_name = getattr(fn, "__name__", "<tool>")
                logger.warning(
                    "mcp.scope_denied",
                    tool=tool_name,
                    required_scope=scope,
                    granted_scopes=sorted(scopes) if scopes else [],
                )
                denied = f"Permission denied: tool '{tool_name}' requires scope '{scope}'"
                hint = scope_hint_var.get()
                raise ToolError(f"{denied}. {hint}" if hint else denied)
            return await fn(*args, **kwargs)

        wrapper._mcp_required_scope = scope  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]

    return decorator
