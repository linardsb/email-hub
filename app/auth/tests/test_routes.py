# pyright: reportUnknownMemberType=false
"""Route tests for POST /api/v1/auth/refresh: rotation, reuse and revocation (#565)."""

from __future__ import annotations

import secrets
from collections.abc import Generator
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.auth.models import User
from app.auth.routes import get_service
from app.auth.service import AuthService
from app.auth.token import create_refresh_token, decode_token, revoke_token
from app.core.rate_limit import limiter
from app.main import app
from app.shared.models import utcnow

URL = "/api/v1/auth/refresh"
_SECRET = secrets.token_urlsafe(32)
_REVOKED_PREFIX = "auth:revoked:"


class FakeRedis:
    """Dict-backed stand-in for the async Redis calls the auth module makes."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttl: dict[str, int | None] = {}
        self.fail = False

    async def get(self, key: str) -> str | None:
        if self.fail:
            raise ConnectionError("redis down")
        return self.store.get(key)

    async def setex(self, key: str, ttl: int, value: str) -> None:
        _ = ttl
        if self.fail:
            raise ConnectionError("redis down")
        self.store[key] = value

    async def set(
        self, key: str, value: str, *, nx: bool = False, ex: int | None = None
    ) -> bool | None:
        if self.fail:
            raise ConnectionError("redis down")
        if nx and key in self.store:
            return None
        self.store[key] = value
        self.ttl[key] = ex
        return True

    def age_claims(self, seconds: float) -> None:
        """Let `seconds` pass: expire claims whose TTL ran out, age the rest (not revoked `"1"`)."""
        for key, value in list(self.store.items()):
            if not key.startswith(_REVOKED_PREFIX) or value == "1":
                continue
            ttl = self.ttl.get(key)
            if ttl is not None and ttl <= seconds:
                del self.store[key]
            else:
                self.store[key] = str(float(value) - seconds)


def _user() -> User:
    user = User(email="user@example.com", hashed_password="x", role="developer", name="U")
    user.id = 1
    user.is_active = True
    user.failed_attempts = 0
    user.locked_until = None
    return user


@pytest.fixture
def redis() -> Generator[FakeRedis]:
    fake = FakeRedis()
    with patch("app.core.redis.get_redis", AsyncMock(return_value=fake)):
        yield fake


@pytest.fixture
def user() -> User:
    return _user()


@pytest.fixture
def client(redis: FakeRedis, user: User) -> Generator[TestClient]:
    _ = redis
    service = AuthService(AsyncMock())
    service.repo = MagicMock()
    service.repo.find_by_id = AsyncMock(return_value=user)
    app.dependency_overrides[get_service] = lambda: service
    limiter.enabled = False
    with (
        patch("app.auth.token.get_settings") as token_settings,
        patch("app.auth.routes.get_settings") as route_settings,
    ):
        for settings in (token_settings, route_settings):
            settings.return_value.auth.jwt_secret_key = _SECRET
            settings.return_value.auth.access_token_expire_minutes = 30
            settings.return_value.auth.refresh_token_expire_days = 7
        yield TestClient(app)
    limiter.enabled = True
    app.dependency_overrides.pop(get_service, None)


def _refresh(client: TestClient, token: str) -> tuple[int, dict[str, str]]:
    res = client.post(URL, json={"refresh_token": token})
    body: dict[str, str] = res.json()
    return res.status_code, body


class TestRefreshReplay:
    def test_token_reused_after_grace_window_is_refused(
        self, client: TestClient, redis: FakeRedis
    ) -> None:
        token = create_refresh_token(1)
        assert _refresh(client, token)[0] == 200

        redis.age_claims(7 * 86400 - 60)  # a minute before the token itself expires
        status, body = _refresh(client, token)

        assert status == 401
        assert body["detail"] == "Invalid or expired refresh token"

    def test_token_reused_within_grace_window_gets_fresh_pair(
        self, client: TestClient, redis: FakeRedis
    ) -> None:
        _ = redis
        token = create_refresh_token(1)
        first_status, first = _refresh(client, token)
        second_status, second = _refresh(client, token)

        assert first_status == second_status == 200
        assert second["refresh_token"] not in (token, first["refresh_token"])
        assert second["access_token"]


class TestRefreshFailure:
    def test_token_survives_a_refresh_refused_by_lockout(
        self, client: TestClient, redis: FakeRedis, user: User
    ) -> None:
        token = create_refresh_token(1)
        user.locked_until = utcnow() + timedelta(minutes=15)
        assert _refresh(client, token)[0] == 423

        user.locked_until = None
        redis.age_claims(15 * 60)

        assert _refresh(client, token)[0] == 200


class TestRefreshRotation:
    def test_response_carries_new_refresh_token_that_works(self, client: TestClient) -> None:
        token = create_refresh_token(1)
        status, body = _refresh(client, token)

        assert status == 200
        rotated = body["refresh_token"]
        assert rotated != token
        payload = decode_token(rotated)
        assert payload is not None
        assert payload.type == "refresh"
        assert _refresh(client, rotated)[0] == 200


class TestRefreshRevoked:
    @pytest.mark.asyncio
    async def test_revoked_token_is_refused(self, client: TestClient) -> None:
        token = create_refresh_token(1)
        payload = decode_token(token)
        assert payload is not None
        await revoke_token(payload.jti)

        status, body = _refresh(client, token)

        assert status == 401
        assert body["detail"] == "Invalid or expired refresh token"

    @pytest.mark.asyncio
    async def test_token_revoked_inside_grace_window_is_refused(self, client: TestClient) -> None:
        token = create_refresh_token(1)
        assert _refresh(client, token)[0] == 200
        payload = decode_token(token)
        assert payload is not None
        await revoke_token(payload.jti)

        assert _refresh(client, token)[0] == 401


class TestRefreshRedisDown:
    def test_fails_open_and_logs_degraded(self, client: TestClient, redis: FakeRedis) -> None:
        redis.fail = True
        with patch("app.auth.token.logger") as mock_logger:
            status, body = _refresh(client, create_refresh_token(1))

        assert status == 200
        assert body["refresh_token"]
        events = [c.args[0] for c in mock_logger.warning.call_args_list]
        assert "auth.token.revocation_check_degraded" in events
