"""JWT token creation and validation utilities."""

import datetime
import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal

import jwt
from jwt import InvalidTokenError
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Pinned algorithm — never read from config to prevent algorithm confusion attacks.
# HS256 (HMAC-SHA256) with a strong secret is sufficient for single-service JWT.
_JWT_ALGORITHM: str = "HS256"

# A refresh token presented again within this many seconds of its first use still gets
# a fresh pair, so concurrent refreshes from one web session do not sign it out.
_REFRESH_REUSE_GRACE_SECONDS = 10


def _revoked_key(jti: str) -> str:
    """Redis key that marks a token JTI as used or revoked."""
    return f"auth:revoked:{jti}"


class TokenPayload(BaseModel):
    """Decoded JWT token payload."""

    sub: int  # user_id
    role: str
    exp: datetime.datetime
    type: str  # "access" or "refresh"
    jti: str  # unique token ID for revocation


def create_access_token(user_id: int, role: str) -> str:
    """Create a short-lived access token.

    Args:
        user_id: The database ID of the authenticated user.
        role: The user's role.

    Returns:
        Encoded JWT access token string.
    """
    settings = get_settings()
    now = datetime.datetime.now(datetime.UTC)
    expire = now + datetime.timedelta(minutes=settings.auth.access_token_expire_minutes)
    payload: dict[str, Any] = {  # JWT payload values are heterogeneous (str, datetime, int)
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": expire,
        "type": "access",
        "jti": uuid.uuid4().hex,
    }
    token: str = jwt.encode(payload, settings.auth.jwt_secret_key, algorithm=_JWT_ALGORITHM)
    return token


def create_refresh_token(user_id: int) -> str:
    """Create a longer-lived refresh token.

    Args:
        user_id: The database ID of the authenticated user.

    Returns:
        Encoded JWT refresh token string.
    """
    settings = get_settings()
    now = datetime.datetime.now(datetime.UTC)
    expire = now + datetime.timedelta(days=settings.auth.refresh_token_expire_days)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": "",  # refresh tokens don't carry role — re-fetched on refresh
        "iat": now,
        "exp": expire,
        "type": "refresh",
        "jti": uuid.uuid4().hex,
    }
    token: str = jwt.encode(payload, settings.auth.jwt_secret_key, algorithm=_JWT_ALGORITHM)
    return token


async def revoke_token(jti: str, ttl_seconds: int = 1800) -> None:
    """Add a token JTI to the revocation denylist in Redis.

    Args:
        jti: The unique token identifier (from JWT 'jti' claim).
        ttl_seconds: Time to keep in denylist (default: 30 min = access token lifetime).
    """
    try:
        from app.core.redis import get_redis

        redis_client = await get_redis()
        await redis_client.setex(_revoked_key(jti), ttl_seconds, "1")
    except Exception as e:
        logger.warning(
            "auth.token.revocation_failed",
            jti=jti,
            error=str(e),
            error_type=type(e).__name__,
        )


RefreshClaim = Literal["claimed", "grace", "refused"]


async def claim_refresh_token(jti: str, ttl_seconds: int) -> RefreshClaim:
    """Mark a refresh token JTI as used, and say whether it may be exchanged.

    One atomic ``SET NX`` on the denylist key writes the claim time as its value.
    A token already claimed less than ``_REFRESH_REUSE_GRACE_SECONDS`` ago is let
    through once more (``"grace"``); any older claim is refused. ``revoke_token``
    writes ``"1"`` (epoch 1, always outside the window) over the claim time, so a
    revoked token is refused even inside the window.

    Fails open like ``is_token_revoked``: if Redis is unavailable the token is
    accepted and the degradation is logged.

    Args:
        jti: The refresh token's unique identifier.
        ttl_seconds: How long to keep the claim (the refresh token's lifetime).

    Returns:
        ``"claimed"`` on first use, ``"grace"`` for a reuse inside the window,
        otherwise ``"refused"``.
    """
    now = time.time()
    try:
        from app.core.redis import get_redis

        redis_client = await get_redis()
        key = _revoked_key(jti)
        if await redis_client.set(key, str(now), nx=True, ex=ttl_seconds):
            return "claimed"
        value = await redis_client.get(key)
    except Exception as exc:  # bare except — the import inside try can also raise ImportError
        logger.warning(
            "auth.token.revocation_check_degraded",
            jti=jti,
            error=str(exc),
            error_type=type(exc).__name__,
            detail="Redis unavailable - token revocation check skipped (fail-open)",
        )
        return "claimed"
    try:
        claimed_at = float(value) if value is not None else None
    except ValueError:
        claimed_at = None
    if claimed_at is not None and now - claimed_at < _REFRESH_REUSE_GRACE_SECONDS:
        return "grace"
    return "refused"


async def is_token_revoked(jti: str) -> bool:
    """Check if a token JTI has been revoked.

    Args:
        jti: The unique token identifier.

    Returns:
        True if the token is in the revocation denylist.
    """
    if not jti:
        return False
    try:
        from app.core.redis import get_redis

        redis_client = await get_redis()
        result = await redis_client.get(_revoked_key(jti))
        return result is not None
    except Exception as exc:  # bare except — the import inside try can also raise ImportError
        logger.warning(
            "auth.token.revocation_check_degraded",
            jti=jti,
            error=str(exc),
            error_type=type(exc).__name__,
            detail="Redis unavailable - token revocation check skipped (fail-open)",
        )
        # TODO follow-up: consider in-memory short-window denylist as fallback for sustained Redis outages
        return False  # Redis down = allow (fail-open for availability, logged for operators)


def decode_token(token: str) -> TokenPayload | None:
    """Decode and validate a JWT token.

    Args:
        token: The encoded JWT token string.

    Returns:
        TokenPayload if valid, None if invalid/expired.
    """
    settings = get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.auth.jwt_secret_key,
            algorithms=[_JWT_ALGORITHM],
            options={"require": ["exp", "iat", "type", "jti"]},
        )
        jti = str(payload["jti"])
        if not jti:
            raise InvalidTokenError("missing jti")
        return TokenPayload(
            sub=int(payload["sub"]),
            role=str(payload.get("role", "")),
            exp=datetime.datetime.fromtimestamp(float(payload["exp"]), tz=datetime.UTC),
            type=str(payload["type"]),
            jti=jti,
        )
    except (InvalidTokenError, KeyError, ValueError) as e:
        logger.warning("auth.token.decode_failed", error=str(e))
        return None


AccessRefusalReason = Literal["invalid", "wrong_type", "revoked"]


@dataclass(frozen=True)
class AccessRefused:
    """Why a bearer token is not an acceptable access token.

    ``payload`` is None only when ``reason`` is ``"invalid"`` (the token did not decode).
    """

    reason: AccessRefusalReason
    payload: TokenPayload | None


async def verify_access_token(token: str) -> TokenPayload | AccessRefused:
    """Decide whether a bearer token is an acceptable access token.

    The one rule REST, websocket and MCP authentication share: the token decodes,
    its type is ``access``, and its ``jti`` is not revoked. Callers keep their own
    responses and log events.

    Args:
        token: The encoded JWT token string.

    Returns:
        The payload if the token is acceptable, otherwise the refusal and its reason.
    """
    payload = decode_token(token)
    if payload is None:
        return AccessRefused(reason="invalid", payload=None)
    if payload.type != "access":
        return AccessRefused(reason="wrong_type", payload=payload)
    if await is_token_revoked(payload.jti):
        return AccessRefused(reason="revoked", payload=payload)
    return payload
