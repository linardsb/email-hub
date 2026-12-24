"""Unit guard for GDPR erasure: everything is overwritten before the one commit.

The database-backed proof is ``app/tests/test_user_erasure.py``. CI does not run
that file, so this one guards the commit and its order there.
"""

import secrets
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import sqlalchemy as sa

from app.auth.models import User
from app.auth.service import AuthService


async def test_delete_erases_personal_data_then_commits_once() -> None:
    original_hash = secrets.token_urlsafe(32)
    user = User(
        id=7,
        email="erase-me@example.com",
        name="Erase Me",
        hashed_password=original_hash,
        role="admin",
        is_active=True,
        deleted_at=None,
    )
    authorship_updates: list[dict[str, Any]] = []
    saved: list[dict[str, Any]] = []

    async def execute(statement: sa.Executable) -> MagicMock:
        if isinstance(statement, sa.Update) and "prompt_templates" in str(statement):
            authorship_updates.append(dict(statement.compile().params))
        return MagicMock(scalar_one_or_none=MagicMock(return_value=user))

    async def commit() -> None:
        saved.append(
            {
                "email": user.email,
                "name": user.name,
                "hashed_password": user.hashed_password,
                "is_active": user.is_active,
                "deleted_at": user.deleted_at,
                "authorship_updates": list(authorship_updates),
            }
        )

    db = AsyncMock()
    db.execute.side_effect = execute
    db.commit.side_effect = commit

    with patch("app.auth.service._clear_redis_brute_force", AsyncMock()) as clear_redis:
        assert await AuthService(db).delete_user_data(7, requesting_user_id=1)

    assert len(saved) == 1, "the deletion must be committed exactly once"
    row = saved[0]
    assert row["email"] != "erase-me@example.com"
    assert row["name"] != "Erase Me"
    assert row["hashed_password"] != original_hash
    assert row["is_active"] is False
    assert row["deleted_at"] is not None
    assert row["authorship_updates"] == [
        {"created_by": row["email"], "created_by_1": "erase-me@example.com"}
    ]
    # Login attempts are tracked under the address the user had, not the placeholder.
    clear_redis.assert_awaited_once_with("erase-me@example.com")
