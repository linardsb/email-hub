# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
"""GDPR erasure through the API, against a real database.

Deletes a user with ``DELETE /api/v1/auth/users/{id}`` and reads the rows back in a
new session: the 204 alone proves nothing, because it was also returned when the
deletion was never committed.

Activation mirrors ``test_briefs_user_isolation.py``: integration-only, on a
session-scoped event loop, with the ``db`` fixture from ``app/tests/conftest.py``.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompt_store import PromptTemplate
from app.auth.models import User
from app.auth.token import create_access_token
from app.core.database import AsyncSessionLocal
from app.core.rate_limit import limiter
from app.core.scoped_db import clear_membership_cache
from app.main import app
from app.mcp.auth import verify_mcp_token
from app.streaming.websocket.auth import authenticate_websocket
from app.tests.factories import auth_header, seed_org, seed_user

pytestmark = [
    pytest.mark.integration,
    pytest.mark.tenant_isolation,
    pytest.mark.asyncio(loop_scope="session"),
]

# example.com, because the factory's default `.test` domain is refused by EmailStr
# when the address is registered again.
_EMAIL = "erase-me@example.com"
_OTHER_AUTHOR = "other-author@example.com"


@pytest_asyncio.fixture(loop_scope="session")
async def client() -> AsyncGenerator[AsyncClient, None]:
    """ASGI client against the live app, with the rate limiter off."""
    was_enabled = limiter.enabled
    limiter.enabled = False
    clear_membership_cache()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    limiter.enabled = was_enabled


async def test_deleted_user_is_erased_and_refused_everywhere(
    db: AsyncSession, client: AsyncClient
) -> None:
    org = await seed_org(db)
    admin = await seed_user(db, client_org_id=org.id, role="admin")
    target = await seed_user(db, client_org_id=org.id, role="admin", email=_EMAIL)
    original_name = target.user.name
    original_hash = target.user.hashed_password
    token = create_access_token(target.id, target.role)
    bearer = {"Authorization": f"Bearer {token}"}

    created = await client.post(
        "/api/v1/prompts", json={"agent_id": "scaffolder", "content": "x"}, headers=bearer
    )
    assert created.status_code == 201, created.text
    assert created.json()["created_by"] == _EMAIL
    other_prompt = PromptTemplate(
        agent_id="content", version=1, content="y", created_by=_OTHER_AUTHOR
    )
    db.add(other_prompt)
    await db.commit()

    # Accepted on all three before the delete; this also fills the user cache.
    assert (await client.get("/api/v1/projects", headers=bearer)).status_code == 200
    assert await verify_mcp_token(token) is not None
    assert await authenticate_websocket(token) is not None

    deleted = await client.delete(f"/api/v1/auth/users/{target.id}", headers=auth_header(admin))
    assert deleted.status_code == 204, deleted.text

    async with AsyncSessionLocal() as fresh:
        row = (await fresh.execute(select(User).where(User.id == target.id))).scalar_one()
        authors = {
            p.id: p.created_by for p in (await fresh.execute(select(PromptTemplate))).scalars()
        }
    assert row.deleted_at is not None
    assert row.is_active is False
    assert row.email != _EMAIL
    assert row.name != original_name
    assert row.hashed_password != original_hash
    assert authors == {created.json()["id"]: row.email, other_prompt.id: _OTHER_AUTHOR}

    assert (await client.get("/api/v1/projects", headers=bearer)).status_code == 401
    assert await verify_mcp_token(token) is None
    assert await authenticate_websocket(token) is None

    again = await client.post(
        "/api/v1/auth/users",
        json={
            "email": _EMAIL,
            "name": "New Person",
            "password": f"Aa1-{secrets.token_urlsafe(16)}",
        },
        headers=auth_header(admin),
    )
    assert again.status_code == 201, again.text
