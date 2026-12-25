"""Route tests for POST /api/v1/qa/repair, with the real service behind the route."""

from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.dependencies import get_current_user
from app.core.rate_limit import limiter
from app.core.scoped_db import get_scoped_db
from app.main import app
from app.qa_engine.tests._helpers import contains_in_order

URL = "/api/v1/qa/repair"
DEBUG_CASE = Path(__file__).resolve().parents[3] / "data/debug/5/expected.html"


@pytest.fixture(autouse=True)
def _disable_rate_limiter() -> Generator[None]:
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture
def session() -> Generator[AsyncMock]:
    """Sign a developer in and hand the route a mock database session."""
    db = AsyncMock()
    saved = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=1, role="developer")
    app.dependency_overrides[get_scoped_db] = lambda: db
    yield db
    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def test_repairs_html_without_touching_the_database(client: TestClient, session: AsyncMock) -> None:
    html = DEBUG_CASE.read_text("utf-8")

    resp = client.post(URL, json={"html": html})

    assert resp.status_code == 200
    body = resp.json()
    assert "meta_color-scheme" in body["repairs_applied"]
    assert '<meta name="color-scheme"' in body["html"]
    assert contains_in_order(body["html"], html)
    assert '<meta name="color-scheme"' in body["diff"]
    assert body["warnings"] == []
    assert body["before"]["checks_total"] == body["after"]["checks_total"] == 14
    session.add.assert_not_called()
    session.execute.assert_not_called()
    session.commit.assert_not_called()


def test_requires_auth(client: TestClient) -> None:
    assert client.post(URL, json={"html": "<html></html>"}).status_code == 401


@pytest.mark.usefixtures("session")
def test_rejects_empty_html(client: TestClient) -> None:
    assert client.post(URL, json={"html": ""}).status_code == 422


def test_request_accepts_at_most_500_000_characters() -> None:
    """Over HTTP the 102,400-byte body limit answers 413 first, so this is checked on the schema."""
    from app.qa_engine.schemas import QARepairRequest

    QARepairRequest(html="x" * 500_000)
    with pytest.raises(ValidationError):
        QARepairRequest(html="x" * 500_001)
