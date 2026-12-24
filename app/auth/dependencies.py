# pyright: reportUnknownMemberType=false
"""FastAPI dependencies for authentication and authorization."""

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Literal

from cachetools import TTLCache
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.auth.repository import UserRepository
from app.auth.token import AccessRefused, verify_access_token
from app.core.database import get_db
from app.core.logging import get_logger

logger = get_logger(__name__)

security = HTTPBearer(auto_error=False)

# Per-worker TTL cache, read and written only by resolve_active_user.
#
# SAFETY: Caching ORM User objects works because expire_on_commit=False is set
# in database.py and all accessed fields (id, is_active, role, username) are
# eagerly loaded columns — no lazy-loaded relationships. If relationships are
# added to User in the future, they must be eagerly loaded or this cache will
# raise DetachedInstanceError.
_user_cache: TTLCache[int, User] = TTLCache[int, User](maxsize=200, ttl=30)


def invalidate_user_cache(user_id: int) -> None:
    """Remove a user from the auth cache (call on update/delete/deactivate)."""
    _user_cache.pop(user_id, None)


def clear_user_cache() -> None:
    """Clear the entire auth user cache. Used by tests for isolation."""
    _user_cache.clear()


UserRefusalReason = Literal["user_not_found", "inactive_user"]


@dataclass(frozen=True)
class UserRefused:
    """Why the user behind an acceptable access token may not act."""

    reason: UserRefusalReason
    user_id: int


async def resolve_active_user(db: AsyncSession, user_id: int) -> User | UserRefused:
    """Decide whether the user behind an access token may act: it exists and is active.

    The one user rule REST, websocket and MCP authentication share, applied after
    ``verify_access_token``. Callers keep their own responses and log events.

    Active users are cached per worker for 30 s (max 200), so most requests skip the
    DB. ``invalidate_user_cache`` clears only the worker that made the change; on other
    workers a deactivated or deleted user is refused within the TTL, well inside the
    30 min access-token life. Inactive users are never cached.
    """
    cached: User | None = _user_cache.get(user_id)
    if cached is not None:
        if not cached.is_active:
            return UserRefused(reason="inactive_user", user_id=user_id)
        return cached

    user = await UserRepository(db).find_by_id(user_id)
    if user is None:
        return UserRefused(reason="user_not_found", user_id=user_id)
    if not user.is_active:
        return UserRefused(reason="inactive_user", user_id=user_id)

    # Detach from session before caching. session.close() triggers rollback
    # which expires all attributes even with expire_on_commit=False.
    # Expunging first preserves the loaded attribute state in the cache.
    db.expunge(user)
    _user_cache[user_id] = user
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008  # tenant-exempt: this resolver produces the user that scope depends on
) -> User:
    """Decode JWT access token, resolve its user, return User model.

    The user check (``resolve_active_user``) is cached for 30 s; token
    revocation is still checked in Redis on every request (no cache bypass).

    Raises:
        HTTPException(401): If token is missing, invalid, expired, or user not found.
        HTTPException(403): If user account is inactive.
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Revocation is checked here on every request, never cached.
    payload = await verify_access_token(credentials.credentials)
    if isinstance(payload, AccessRefused):
        if payload.reason == "revoked" and payload.payload is not None:
            logger.warning("auth.token_revoked", jti=payload.payload.jti)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been revoked",
                headers={"WWW-Authenticate": "Bearer"},
            )
        logger.warning("auth.token_invalid", reason="decode_failed_or_wrong_type")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await resolve_active_user(db, payload.sub)
    if isinstance(user, UserRefused):
        if user.reason == "user_not_found":
            logger.warning("auth.token_invalid", reason="user_not_found", user_id=user.user_id)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found",
                headers={"WWW-Authenticate": "Bearer"},
            )
        logger.warning("auth.unauthorized_access", reason="inactive_user", user_id=user.user_id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )
    return user


# Role hierarchy: admin > developer > viewer.
# require_role("viewer") allows admin and developer too.
_ROLE_HIERARCHY: dict[str, int] = {"admin": 3, "developer": 2, "viewer": 1}


def require_role(*roles: str) -> Callable[..., Coroutine[Any, Any, User]]:
    """Factory that returns a dependency checking user has sufficient role.

    Uses role hierarchy: admin > developer > viewer. If the required role is
    "viewer", then "developer" and "admin" also pass. If the required role is
    "developer", then "admin" also passes.

    Usage:
        current_user: User = Depends(require_role("developer"))  # admin also OK
        current_user: User = Depends(require_role("admin"))       # admin only
    """
    min_level = min(_ROLE_HIERARCHY.get(r, 0) for r in roles)

    async def _check_role(
        current_user: User = Depends(get_current_user),  # noqa: B008
    ) -> User:
        user_level = _ROLE_HIERARCHY.get(current_user.role, 0)
        if user_level < min_level:
            logger.warning(
                "auth.role_escalation_attempt",
                user_id=current_user.id,
                user_role=current_user.role,
                required_roles=list(roles),
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user

    return _check_role
