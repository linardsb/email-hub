"""Unit tests for WebSocket authentication."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.streaming.websocket.auth import authenticate_websocket, verify_room_access


def _make_user(user_id: int = 1, role: str = "admin", is_active: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id, name="Test", role=role, email="test@test.com", is_active=is_active
    )


def _make_payload(sub: int = 1, token_type: str = "access", jti: str = "abc123") -> SimpleNamespace:  # noqa: S107
    return SimpleNamespace(sub=sub, type=token_type, jti=jti)


@pytest.mark.anyio
async def test_authenticate_missing_token() -> None:
    result = await authenticate_websocket(None)
    assert result is None


@pytest.mark.anyio
@patch("app.auth.token.decode_token", return_value=None)
async def test_authenticate_invalid_token(mock_decode: AsyncMock) -> None:
    result = await authenticate_websocket("bad-token")
    assert result is None


@pytest.mark.anyio
@patch("app.auth.token.is_token_revoked", new_callable=AsyncMock, return_value=True)
@patch("app.auth.token.decode_token")
async def test_authenticate_revoked_token(mock_decode: AsyncMock, mock_revoked: AsyncMock) -> None:
    mock_decode.return_value = _make_payload()
    result = await authenticate_websocket("revoked-token")
    assert result is None


@pytest.mark.anyio
@patch("app.auth.token.decode_token")
async def test_authenticate_refresh_token(mock_decode: AsyncMock) -> None:
    mock_decode.return_value = _make_payload(token_type="refresh")
    result = await authenticate_websocket("refresh-token")
    assert result is None


def _mock_db_ctx() -> MagicMock:
    """Build a sync callable that returns an async context manager yielding a db mock.

    `get_system_db_context` / `get_scoped_db_context` are `@asynccontextmanager` —
    the call itself is sync, only `__aenter__`/`__aexit__` are awaited.
    """
    cm = MagicMock()
    # MagicMock session: AsyncSession.expunge is sync.
    cm.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
    cm.return_value.__aexit__ = AsyncMock(return_value=False)
    return cm


@pytest.mark.anyio
@patch("app.streaming.websocket.auth.get_system_db_context", new_callable=_mock_db_ctx)
@patch("app.auth.token.is_token_revoked", new_callable=AsyncMock, return_value=False)
@patch("app.auth.token.decode_token")
async def test_authenticate_user_not_found(
    mock_decode: AsyncMock,
    mock_revoked: AsyncMock,
    mock_session_ctx: AsyncMock,
) -> None:
    mock_decode.return_value = _make_payload()

    with patch("app.auth.dependencies.UserRepository") as mock_repo_cls:
        mock_repo_cls.return_value.find_by_id = AsyncMock(return_value=None)
        result = await authenticate_websocket("valid-token")

    assert result is None


@pytest.mark.anyio
@patch("app.streaming.websocket.auth.get_system_db_context", new_callable=_mock_db_ctx)
@patch("app.auth.token.is_token_revoked", new_callable=AsyncMock, return_value=False)
@patch("app.auth.token.decode_token")
async def test_authenticate_inactive_user(
    mock_decode: AsyncMock,
    mock_revoked: AsyncMock,
    mock_session_ctx: AsyncMock,
) -> None:
    mock_decode.return_value = _make_payload()

    with patch("app.auth.dependencies.UserRepository") as mock_repo_cls:
        mock_repo_cls.return_value.find_by_id = AsyncMock(return_value=_make_user(is_active=False))
        result = await authenticate_websocket("valid-token")

    assert result is None


@pytest.mark.anyio
@patch("app.streaming.websocket.auth.get_system_db_context", new_callable=_mock_db_ctx)
@patch("app.auth.token.is_token_revoked", new_callable=AsyncMock, return_value=False)
@patch("app.auth.token.decode_token")
async def test_authenticate_success_admin(
    mock_decode: AsyncMock,
    mock_revoked: AsyncMock,
    mock_session_ctx: AsyncMock,
) -> None:
    mock_decode.return_value = _make_payload()
    user = _make_user(role="admin")

    with patch("app.auth.dependencies.UserRepository") as mock_repo_cls:
        mock_repo_cls.return_value.find_by_id = AsyncMock(return_value=user)
        result = await authenticate_websocket("valid-token")

    assert result is not None
    assert result.can_edit is True
    assert result.user.role == "admin"


@pytest.mark.anyio
@patch("app.streaming.websocket.auth.get_system_db_context", new_callable=_mock_db_ctx)
@patch("app.auth.token.is_token_revoked", new_callable=AsyncMock, return_value=False)
@patch("app.auth.token.decode_token")
async def test_authenticate_success_viewer(
    mock_decode: AsyncMock,
    mock_revoked: AsyncMock,
    mock_session_ctx: AsyncMock,
) -> None:
    mock_decode.return_value = _make_payload()
    user = _make_user(role="viewer")

    with patch("app.auth.dependencies.UserRepository") as mock_repo_cls:
        mock_repo_cls.return_value.find_by_id = AsyncMock(return_value=user)
        result = await authenticate_websocket("valid-token")

    assert result is not None
    assert result.can_edit is False


@pytest.mark.anyio
@patch("app.streaming.websocket.auth.get_scoped_db_context", new_callable=_mock_db_ctx)
async def test_verify_room_access_valid(mock_session_ctx: AsyncMock) -> None:
    user = _make_user()

    with patch("app.streaming.websocket.auth.ProjectService") as mock_svc_cls:
        mock_svc_cls.return_value.verify_project_access = AsyncMock()
        result = await verify_room_access(user, "project:1:template:10")  # type: ignore[arg-type]

    assert result is True


@pytest.mark.anyio
@patch("app.streaming.websocket.auth.get_scoped_db_context", new_callable=_mock_db_ctx)
async def test_verify_room_access_denied(mock_session_ctx: AsyncMock) -> None:
    user = _make_user()

    with patch("app.streaming.websocket.auth.ProjectService") as mock_svc_cls:
        mock_svc_cls.return_value.verify_project_access = AsyncMock(
            side_effect=PermissionError("No access")
        )
        result = await verify_room_access(user, "project:1:template:10")  # type: ignore[arg-type]

    assert result is False


@pytest.mark.anyio
async def test_verify_room_access_invalid_format() -> None:
    user = _make_user()
    assert await verify_room_access(user, "invalid-room") is False  # type: ignore[arg-type]
    assert await verify_room_access(user, "project:abc:template:10") is False  # type: ignore[arg-type]
    assert await verify_room_access(user, "") is False  # type: ignore[arg-type]
