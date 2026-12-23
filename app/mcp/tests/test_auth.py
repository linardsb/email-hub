"""Tests for MCP auth middleware."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import structlog
from starlette.types import Receive, Scope, Send

from app.auth.token import create_access_token, create_refresh_token
from app.core.config import MCPConfig
from app.mcp.auth import _role_to_scopes, current_scopes_var, verify_mcp_token
from app.mcp.server import MCPAuthMiddleware

_SECRET = secrets.token_urlsafe(32)


@pytest.fixture
def mock_token_settings() -> Iterator[MagicMock]:
    """Patch app.auth.token.get_settings so real tokens can be minted and decoded."""
    with patch("app.auth.token.get_settings") as mock:
        mock.return_value.auth.jwt_secret_key = _SECRET
        mock.return_value.auth.access_token_expire_minutes = 30
        mock.return_value.auth.refresh_token_expire_days = 7
        yield mock


@pytest.fixture
def find_user() -> Iterator[AsyncMock]:
    """Stand in for the user lookup; tests set the user it returns (default: active)."""
    db_ctx = MagicMock()
    db_ctx.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
    db_ctx.return_value.__aexit__ = AsyncMock(return_value=False)
    with (
        patch("app.core.scoped_db.get_system_db_context", db_ctx),
        patch("app.auth.dependencies.UserRepository") as repo_cls,
    ):
        repo_cls.return_value.find_by_id = AsyncMock(return_value=_user(active=True))
        yield repo_cls.return_value.find_by_id


def _user(*, active: bool) -> MagicMock:
    user = MagicMock()
    user.is_active = active
    return user


class TestRoleToScopes:
    def test_admin_gets_all_scopes(self) -> None:
        assert _role_to_scopes("admin") == ["read", "write", "admin"]

    def test_developer_gets_read_write(self) -> None:
        assert _role_to_scopes("developer") == ["read", "write"]

    def test_viewer_gets_read_only(self) -> None:
        assert _role_to_scopes("viewer") == ["read"]

    def test_unknown_role_gets_read_only(self) -> None:
        assert _role_to_scopes("unknown") == ["read"]


class TestVerifyMCPToken:
    """Async token verification tests."""

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings", "find_user")
    async def test_valid_token_returns_access_info(self) -> None:
        """Valid JWT returns client_id, role, and scopes."""
        token = create_access_token(user_id=123, role="developer")
        with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)):
            result = await verify_mcp_token(token)
            assert result is not None
            assert result["client_id"] == "123"
            assert result["role"] == "developer"
            assert "read" in result["scopes"]
            assert "write" in result["scopes"]

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings")
    async def test_missing_user_returns_none(self, find_user: AsyncMock) -> None:
        find_user.return_value = None
        token = create_access_token(user_id=123, role="developer")
        with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)):
            assert await verify_mcp_token(token) is None

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings")
    async def test_inactive_user_returns_none(self, find_user: AsyncMock) -> None:
        find_user.return_value = _user(active=False)
        token = create_access_token(user_id=123, role="developer")
        with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)):
            assert await verify_mcp_token(token) is None

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings")
    async def test_lookup_error_fails_closed_at_warning(self, find_user: AsyncMock) -> None:
        find_user.side_effect = ConnectionError("db down")
        token = create_access_token(user_id=123, role="developer")
        with (
            patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)),
            structlog.testing.capture_logs() as logs,
        ):
            assert await verify_mcp_token(token) is None
        assert {
            "event": "mcp.auth_error",
            "error_type": "ConnectionError",
            "log_level": "warning",
        } in logs

    @pytest.mark.anyio
    async def test_invalid_token_returns_none(self) -> None:
        """Invalid/expired token returns None."""
        with patch("app.auth.token.decode_token", side_effect=Exception("expired")):
            result = await verify_mcp_token("bad-token")
            assert result is None

    @pytest.mark.anyio
    async def test_auth_failure_does_not_leak_details(self) -> None:
        """Auth errors return None with no internal details exposed."""
        with patch(
            "app.auth.token.decode_token",
            side_effect=ValueError("secret key mismatch"),
        ):
            result = await verify_mcp_token("bad-token")
            assert result is None  # No error details returned


class TestMCPAuthMiddleware:
    """The HTTP refusal a client sees, through the ASGI middleware."""

    @staticmethod
    async def _call(token: str) -> tuple[httpx.Response, list[frozenset[str] | None]]:
        seen: list[frozenset[str] | None] = []

        async def inner(scope: Scope, receive: Receive, send: Send) -> None:
            seen.append(current_scopes_var.get())
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        transport = httpx.ASGITransport(app=MCPAuthMiddleware(inner))
        async with httpx.AsyncClient(transport=transport, base_url="http://mcp") as client:
            response = await client.post("/", headers={"Authorization": f"Bearer {token}"})
        return response, seen

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings")
    async def test_refresh_token_gets_401(self) -> None:
        response, seen = await self._call(create_refresh_token(user_id=1))
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid token"}
        assert seen == []

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings")
    async def test_revoked_access_token_gets_401(self) -> None:
        token = create_access_token(user_id=1, role="admin")
        with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=True)):
            response, seen = await self._call(token)
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid token"}
        assert seen == []

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings")
    @pytest.mark.parametrize("user", [None, _user(active=False)], ids=["missing", "inactive"])
    async def test_refused_user_gets_401(
        self, find_user: AsyncMock, user: MagicMock | None
    ) -> None:
        find_user.return_value = user
        token = create_access_token(user_id=1, role="admin")
        with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)):
            response, seen = await self._call(token)
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid token"}
        assert seen == []

    @pytest.mark.anyio
    @pytest.mark.usefixtures("mock_token_settings", "find_user")
    async def test_valid_access_token_reaches_app_with_role_scopes(self) -> None:
        # Viewer, not admin: the autouse conftest fixture already grants admin scopes.
        token = create_access_token(user_id=1, role="viewer")
        with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)):
            response, seen = await self._call(token)
        assert response.status_code == 200
        assert seen == [frozenset({"read"})]


class TestStdioScope:
    def test_defaults_to_read(self) -> None:
        assert MCPConfig().stdio_scope == "read"
