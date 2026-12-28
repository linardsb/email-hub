"""Memory compaction against real Postgres (issue #552).

The ageing statement divided by a `CASE` whose branches were all untyped
parameters. Postgres reads such a `CASE` as text and refuses the statement
(`operator does not exist: numeric / text`), so every compaction cycle failed.
Only a real server resolves those types: the unit tests in `app/memory/tests`
mock the repository and stayed green.

Where this runs: `make test-integration`. CI does not run it, because its
`integration` job runs only `app/tests/test_tenant_isolation.py`.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.scoped_db import get_system_db_context
from app.memory.models import MemoryEntry
from app.memory.repository import MemoryRepository
from app.memory.service import MemoryService
from app.projects.models import Project
from app.shared.models import utcnow
from app.tests.factories import seed_org, seed_user

pytestmark = [
    pytest.mark.integration,
    # Use the real `scoped_access`, not the unit-test bypass in root conftest.py.
    pytest.mark.tenant_isolation,
    # Share the loop of the session-scoped engine behind the `db` fixture.
    pytest.mark.asyncio(loop_scope="session"),
]


class _ConstantEmbedder:
    """Maps every text to the same 1024-dim vector (the column's dimension)."""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * 1024 for _ in texts]

    @property
    def dimension(self) -> int:
        return 1024


def make_memory(
    content: str,
    *,
    project_id: int | None = None,
    is_evergreen: bool = False,
    created_at: datetime | None = None,
    embedding: list[float] | None = None,
) -> MemoryEntry:
    return MemoryEntry(
        agent_type="scaffolder",
        memory_type="semantic",
        content=content,
        project_id=project_id,
        is_evergreen=is_evergreen,
        created_at=created_at or utcnow(),
        embedding=embedding,
    )


async def test_compaction_cycle_ages_memories_by_project_phase(db: AsyncSession) -> None:
    """A full cycle completes, and each weight is 2^(-age / half-life of its phase)."""
    created_at = utcnow() - timedelta(days=60)
    org = await seed_org(db)
    for phase in ("active", "maintenance", "archived"):
        seeded = await seed_user(db, client_org_id=org.id)
        project = await db.get_one(Project, seeded.project_id)
        project.phase = phase
        db.add(make_memory(phase, project_id=project.id, created_at=created_at))
    db.add(make_memory("global", created_at=created_at))
    db.add(make_memory("evergreen", is_evergreen=True, created_at=created_at))
    await db.commit()

    async with get_system_db_context() as system_db:
        stats = await MemoryService(system_db, _ConstantEmbedder()).run_compaction()

    assert stats.remaining_count == 5
    rows = await db.execute(select(MemoryEntry.content, MemoryEntry.decay_weight))
    weights = dict(rows.tuples().all())
    assert weights.pop("evergreen") == 1.0
    assert weights == pytest.approx(
        {
            "active": 0.5,  # 60-day half-life
            "maintenance": 2 ** (-60 / 14),
            "archived": 2 ** (-60 / 3),
            "global": 0.25,  # default 30-day half-life
        },
        abs=0.01,
    )


async def test_evergreen_memory_is_not_a_merge_candidate(db: AsyncSession) -> None:
    """Merging deletes the older of a pair, so an evergreen memory is never offered."""
    vector = [0.1] * 1024
    entry = make_memory("entry", embedding=vector)
    duplicate = make_memory("duplicate", embedding=vector)
    evergreen = make_memory("evergreen", embedding=vector, is_evergreen=True)
    db.add_all([entry, duplicate, evergreen])
    await db.commit()

    candidates = await MemoryRepository(db).find_similar_for_compaction(entry, 0.85)

    assert [candidate.content for candidate in candidates] == ["duplicate"]
