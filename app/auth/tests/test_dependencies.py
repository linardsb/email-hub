"""Tests for get_current_user's token refusals (shared rule: verify_access_token)."""

import secrets
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.auth.dependencies import get_current_user
from app.auth.token import create_access_token, create_refresh_token

_SECRET = secrets.token_urlsafe(32)


@pytest.fixture
def mock_token_settings() -> Iterator[MagicMock]:
    """Patch app.auth.token.get_settings so real tokens can be minted and decoded."""
    with patch("app.auth.token.get_settings") as mock:
        mock.return_value.auth.jwt_secret_key = _SECRET
        mock.return_value.auth.access_token_expire_minutes = 30
        mock.return_value.auth.refresh_token_expire_days = 7
        yield mock


def _bearer(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


@pytest.mark.usefixtures("mock_token_settings")
async def test_refresh_token_is_refused() -> None:
    with pytest.raises(HTTPException) as exc:
        await get_current_user(credentials=_bearer(create_refresh_token(user_id=1)), db=MagicMock())
    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid or expired token"
    assert exc.value.headers == {"WWW-Authenticate": "Bearer"}


@pytest.mark.usefixtures("mock_token_settings")
async def test_revoked_access_token_is_refused() -> None:
    token = create_access_token(user_id=1, role="admin")
    with (
        patch("app.auth.token.is_token_revoked", AsyncMock(return_value=True)),
        pytest.raises(HTTPException) as exc,
    ):
        await get_current_user(credentials=_bearer(token), db=MagicMock())
    assert exc.value.status_code == 401
    assert exc.value.detail == "Token has been revoked"
    assert exc.value.headers == {"WWW-Authenticate": "Bearer"}
