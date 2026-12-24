"""Tests for get_current_user: token refusals (verify_access_token) and user refusals."""

import secrets
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.auth.dependencies import _user_cache, get_current_user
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


def _user(*, active: bool) -> MagicMock:
    user = MagicMock()
    user.id = 1
    user.is_active = active
    return user


@pytest.fixture
def access_token(mock_token_settings: MagicMock) -> Iterator[str]:
    """An unrevoked access token for user 1."""
    with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)):
        yield create_access_token(user_id=1, role="admin")


async def test_missing_user_is_refused(access_token: str) -> None:
    with patch("app.auth.dependencies.UserRepository") as repo_cls:
        repo_cls.return_value.find_by_id = AsyncMock(return_value=None)
        with pytest.raises(HTTPException) as exc:
            await get_current_user(credentials=_bearer(access_token), db=MagicMock())
    assert exc.value.status_code == 401
    assert exc.value.detail == "User not found"
    assert exc.value.headers == {"WWW-Authenticate": "Bearer"}


async def test_inactive_user_is_refused_and_not_cached(access_token: str) -> None:
    with patch("app.auth.dependencies.UserRepository") as repo_cls:
        repo_cls.return_value.find_by_id = AsyncMock(return_value=_user(active=False))
        with pytest.raises(HTTPException) as exc:
            await get_current_user(credentials=_bearer(access_token), db=MagicMock())
    assert exc.value.status_code == 403
    assert exc.value.detail == "Account is inactive"
    assert 1 not in _user_cache


async def test_inactive_cached_user_is_refused(access_token: str) -> None:
    _user_cache[1] = _user(active=False)
    with patch("app.auth.dependencies.UserRepository") as repo_cls:
        with pytest.raises(HTTPException) as exc:
            await get_current_user(credentials=_bearer(access_token), db=MagicMock())
    assert exc.value.status_code == 403
    assert exc.value.detail == "Account is inactive"
    repo_cls.assert_not_called()


async def test_active_user_is_returned_then_served_from_cache(access_token: str) -> None:
    user = _user(active=True)
    db = MagicMock()
    with patch("app.auth.dependencies.UserRepository") as repo_cls:
        repo_cls.return_value.find_by_id = AsyncMock(return_value=user)
        first = await get_current_user(credentials=_bearer(access_token), db=db)
        second = await get_current_user(credentials=_bearer(access_token), db=db)
    assert first is user
    assert second is user
    db.expunge.assert_called_once_with(user)
    repo_cls.return_value.find_by_id.assert_awaited_once_with(1)
