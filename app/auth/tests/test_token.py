"""Tests for Plan 02 Part C — JWT decode strictness, refresh TTL config-flow, revocation fail-open log."""

import datetime
import secrets
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import jwt as pyjwt
import pytest

from app.auth.token import (
    AccessRefused,
    TokenPayload,
    claim_refresh_token,
    create_access_token,
    create_refresh_token,
    decode_token,
    is_token_revoked,
    verify_access_token,
)

_SECRET = secrets.token_urlsafe(32)


@pytest.fixture
def mock_token_settings() -> Iterator[MagicMock]:
    """Patch app.auth.token.get_settings with deterministic auth config."""
    with patch("app.auth.token.get_settings") as mock:
        mock.return_value.auth.jwt_secret_key = _SECRET
        mock.return_value.auth.access_token_expire_minutes = 30
        mock.return_value.auth.refresh_token_expire_days = 7
        yield mock


# ── C1d: decode_token rejects tokens missing required claims ──


@pytest.mark.usefixtures("mock_token_settings")
def test_decode_rejects_token_without_jti() -> None:
    payload: dict[str, Any] = {
        "sub": "1",
        "role": "admin",
        "iat": 1,
        "exp": 9999999999,
        "type": "access",
    }
    token = pyjwt.encode(payload, _SECRET, algorithm="HS256")
    assert decode_token(token) is None


@pytest.mark.usefixtures("mock_token_settings")
def test_decode_rejects_token_without_exp() -> None:
    payload: dict[str, Any] = {
        "sub": "1",
        "role": "admin",
        "iat": 1,
        "type": "access",
        "jti": "abc",
    }
    token = pyjwt.encode(payload, _SECRET, algorithm="HS256")
    assert decode_token(token) is None


@pytest.mark.usefixtures("mock_token_settings")
def test_decode_rejects_token_without_iat() -> None:
    payload: dict[str, Any] = {
        "sub": "1",
        "role": "admin",
        "exp": 9999999999,
        "type": "access",
        "jti": "abc",
    }
    token = pyjwt.encode(payload, _SECRET, algorithm="HS256")
    assert decode_token(token) is None


# ── C1d: token creators emit iat ──


@pytest.mark.usefixtures("mock_token_settings")
def test_create_access_token_emits_iat() -> None:
    before = datetime.datetime.now(datetime.UTC)
    token = create_access_token(user_id=1, role="admin")
    after = datetime.datetime.now(datetime.UTC)

    payload = pyjwt.decode(token, _SECRET, algorithms=["HS256"], options={"verify_exp": False})
    assert "iat" in payload
    iat = datetime.datetime.fromtimestamp(payload["iat"], tz=datetime.UTC)
    assert before - datetime.timedelta(seconds=2) <= iat <= after + datetime.timedelta(seconds=2)


@pytest.mark.usefixtures("mock_token_settings")
def test_create_refresh_token_emits_iat() -> None:
    before = datetime.datetime.now(datetime.UTC)
    token = create_refresh_token(user_id=1)
    after = datetime.datetime.now(datetime.UTC)

    payload = pyjwt.decode(token, _SECRET, algorithms=["HS256"], options={"verify_exp": False})
    assert "iat" in payload
    iat = datetime.datetime.fromtimestamp(payload["iat"], tz=datetime.UTC)
    assert before - datetime.timedelta(seconds=2) <= iat <= after + datetime.timedelta(seconds=2)


# ── C4: refresh TTL flows from config ──


@pytest.mark.parametrize("days", [1, 7, 30])
def test_refresh_ttl_follows_config(days: int) -> None:
    from app.auth.routes import _refresh_ttl_seconds

    with patch("app.auth.routes.get_settings") as mock:
        mock.return_value.auth.refresh_token_expire_days = days
        assert _refresh_ttl_seconds() == days * 86400


# ── C4: Redis fail-open logs enriched warning ──


async def test_revocation_check_fails_open_emits_warning() -> None:
    """When Redis raises, is_token_revoked returns False and logs error / error_type."""

    class _Boom(Exception):
        pass

    async def _raise(*_args: Any, **_kwargs: Any) -> None:
        raise _Boom("connection refused")

    redis_mock = AsyncMock()
    redis_mock.get = _raise

    with (
        patch("app.core.redis.get_redis", AsyncMock(return_value=redis_mock)),
        patch("app.auth.token.logger") as mock_logger,
    ):
        result = await is_token_revoked("some-jti")

    assert result is False
    mock_logger.warning.assert_called_once()
    call = mock_logger.warning.call_args
    assert call.args[0] == "auth.token.revocation_check_degraded"
    assert call.kwargs["error_type"] == "_Boom"
    assert "connection refused" in call.kwargs["error"]


# ── verify_access_token: the access-token rule REST, websocket and MCP share ──


@pytest.mark.usefixtures("mock_token_settings")
async def test_verify_access_token_accepts_unrevoked_access_token() -> None:
    token = create_access_token(user_id=7, role="developer")
    with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=False)):
        result = await verify_access_token(token)
    assert isinstance(result, TokenPayload)
    assert result.sub == 7
    assert result.role == "developer"


@pytest.mark.usefixtures("mock_token_settings")
async def test_verify_access_token_refuses_garbage() -> None:
    result = await verify_access_token("not-a-jwt")
    assert result == AccessRefused(reason="invalid", payload=None)


@pytest.mark.usefixtures("mock_token_settings")
async def test_verify_access_token_refuses_refresh_token() -> None:
    result = await verify_access_token(create_refresh_token(user_id=7))
    assert isinstance(result, AccessRefused)
    assert result.reason == "wrong_type"


@pytest.mark.usefixtures("mock_token_settings")
async def test_verify_access_token_refuses_revoked_token() -> None:
    token = create_access_token(user_id=7, role="admin")
    with patch("app.auth.token.is_token_revoked", AsyncMock(return_value=True)):
        result = await verify_access_token(token)
    assert isinstance(result, AccessRefused)
    assert result.reason == "revoked"


# ── #565: claim_refresh_token grace window ──


def _redis_holding(value: str) -> AsyncMock:
    """Redis whose NX claim fails because the key already holds ``value``."""
    redis_mock = AsyncMock()
    redis_mock.set = AsyncMock(return_value=None)
    redis_mock.get = AsyncMock(return_value=value)
    return redis_mock


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("1000.1", "grace"),  # claimed 9.9 s earlier
        ("1000.0", "refused"),  # claimed exactly 10 s earlier: window is half-open
        ("1", "refused"),  # revoke_token's marker
        ("not-a-time", "refused"),
    ],
)
async def test_claim_refresh_token_window(stored: str, expected: str) -> None:
    with (
        patch("app.core.redis.get_redis", AsyncMock(return_value=_redis_holding(stored))),
        patch("app.auth.token.time") as clock,
    ):
        clock.time.return_value = 1010.0
        assert await claim_refresh_token("jti", ttl_seconds=60) == expected
