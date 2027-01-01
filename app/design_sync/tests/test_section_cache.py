# pyright: reportUnknownMemberType=false, reportUntypedFunctionDecorator=false
"""Tests for section-level conversion cache (Phase 35.10)."""

from __future__ import annotations

import copy
import dataclasses
import enum
import json
from collections.abc import Callable, Generator, Iterable, Iterator
from pathlib import Path
from typing import Any, cast, get_args, get_origin, get_type_hints
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.design_sync.component_matcher import (
    ComponentMatch,
    CompositeSlot,
    SlotFill,
    TokenOverride,
)
from app.design_sync.converter_service import (
    ConversionResult,
    DesignConverterService,
    MjmlCompileResult,
)
from app.design_sync.diagnose.report import load_structure_from_json, load_tokens_from_json
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import (
    ButtonElement,
    ColumnDivider,
    ColumnGroup,
    ColumnLayout,
    ContentGroup,
    ContentRow,
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
)
from app.design_sync.frame_rules import CornerRadiusSpec
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedColor,
    ExtractedGradient,
    ExtractedSpacing,
    ExtractedTokens,
    ExtractedTypography,
    ExtractedVariable,
    StyleRun,
)
from app.design_sync.section_cache import (
    SectionCache,
    SectionCacheEntry,
    clear_section_cache,
    compute_cache_scope,
    compute_section_hash,
    get_section_cache,
)
from app.design_sync.sibling_detector import BandRule, RepeatingGroup
from app.main import app

# ── Factories ──


def _make_section(
    section_type: EmailSectionType = EmailSectionType.CONTENT,
    *,
    node_id: str = "frame_1",
    node_name: str = "Section",
    texts: list[TextBlock] | None = None,
    images: list[ImagePlaceholder] | None = None,
    buttons: list[ButtonElement] | None = None,
    bg_color: str | None = None,
    height: float | None = 200.0,
    width: float | None = 600.0,
) -> EmailSection:
    return EmailSection(
        section_type=section_type,
        node_id=node_id,
        node_name=node_name,
        texts=texts or [],
        images=images or [],
        buttons=buttons or [],
        column_layout=ColumnLayout.SINGLE,
        column_count=1,
        height=height,
        width=width,
        bg_color=bg_color,
    )


def _make_tokens() -> ExtractedTokens:
    return ExtractedTokens(
        colors=[
            ExtractedColor(name="Primary", hex="#333333"),
            ExtractedColor(name="Background", hex="#ffffff"),
            ExtractedColor(name="Text", hex="#000000"),
        ],
        typography=[
            ExtractedTypography(
                name="Heading", family="Inter", weight="700", size=24.0, line_height=32.0
            ),
            ExtractedTypography(
                name="Body", family="Inter", weight="400", size=16.0, line_height=24.0
            ),
        ],
    )


def _make_entry(html: str = "<table><tr><td>cached</td></tr></table>") -> SectionCacheEntry:
    return SectionCacheEntry(html=html, images=(), generated_at="2026-03-27T12:00:00+00:00")


def _make_user(role: str = "admin") -> User:
    user = User(email="test@example.com", hashed_password="x", role=role)
    user.id = 1
    return user


def _make_structure() -> DesignFileStructure:
    return DesignFileStructure(
        file_name="Test",
        pages=[
            DesignNode(
                id="page1",
                name="Page",
                type=DesignNodeType.PAGE,
                children=[
                    DesignNode(
                        id="frame1",
                        name="Content",
                        type=DesignNodeType.FRAME,
                        width=600.0,
                        height=400.0,
                        children=[
                            DesignNode(
                                id="text1",
                                name="Body Text",
                                type=DesignNodeType.TEXT,
                                text_content="Hello",
                                width=560.0,
                                height=24.0,
                                x=20.0,
                                y=20.0,
                            )
                        ],
                    )
                ],
            )
        ],
    )


# ── Hash Computation ──


class TestComputeSectionHash:
    def test_deterministic(self) -> None:
        """Same inputs produce same hash."""
        section = _make_section()
        tokens = _make_tokens()
        h1 = compute_section_hash(section, tokens, container_width=600)
        h2 = compute_section_hash(section, tokens, container_width=600)
        assert h1 == h2
        assert len(h1) == 64  # SHA-256 hex

    def test_different_text_content(self) -> None:
        """Different text content produces different hash."""
        tokens = _make_tokens()
        s1 = _make_section(texts=[TextBlock(node_id="t1", content="Hello")])
        s2 = _make_section(texts=[TextBlock(node_id="t1", content="World")])
        h1 = compute_section_hash(s1, tokens, container_width=600)
        h2 = compute_section_hash(s2, tokens, container_width=600)
        assert h1 != h2

    def test_different_bg_color(self) -> None:
        """Different background color produces different hash."""
        tokens = _make_tokens()
        s1 = _make_section(bg_color="#ffffff")
        s2 = _make_section(bg_color="#000000")
        assert compute_section_hash(s1, tokens, container_width=600) != compute_section_hash(
            s2, tokens, container_width=600
        )

    def test_different_button_align(self) -> None:
        """#566: a button moved in the design must not reuse the cached section."""
        left, center = (
            compute_section_hash(
                _make_section(buttons=[ButtonElement(node_id="b1", text="Go", align=align)]),
                _make_tokens(),
                container_width=600,
            )
            for align in ("left", "center")
        )
        assert left != center

    def test_different_container_width(self) -> None:
        """Different container width produces different hash."""
        section = _make_section()
        tokens = _make_tokens()
        h1 = compute_section_hash(section, tokens, container_width=600)
        h2 = compute_section_hash(section, tokens, container_width=700)
        assert h1 != h2

    def test_different_target_clients(self) -> None:
        """Different target clients produce different hash."""
        section = _make_section()
        tokens = _make_tokens()
        h1 = compute_section_hash(section, tokens, container_width=600, target_clients=["gmail"])
        h2 = compute_section_hash(section, tokens, container_width=600, target_clients=["outlook"])
        assert h1 != h2

    def test_float_rounding(self) -> None:
        """Floats differing only beyond 2dp produce same hash."""
        tokens = _make_tokens()
        s1 = _make_section(height=200.001)
        s2 = _make_section(height=200.002)
        assert compute_section_hash(s1, tokens, container_width=600) == compute_section_hash(
            s2, tokens, container_width=600
        )

    def test_target_clients_order_irrelevant(self) -> None:
        """Target clients are sorted, so order doesn't matter."""
        section = _make_section()
        tokens = _make_tokens()
        h1 = compute_section_hash(
            section, tokens, container_width=600, target_clients=["gmail", "outlook"]
        )
        h2 = compute_section_hash(
            section, tokens, container_width=600, target_clients=["outlook", "gmail"]
        )
        assert h1 == h2


# ── SectionCacheEntry Serialization ──


class TestSectionCacheEntry:
    def test_roundtrip_json(self) -> None:
        """to_json/from_json roundtrip preserves data."""
        entry = SectionCacheEntry(
            html="<table><tr><td>Hi</td></tr></table>",
            images=({"node_id": "img1", "url": "https://example.com/img.png"},),
            generated_at="2026-03-27T10:00:00+00:00",
        )
        restored = SectionCacheEntry.from_json(entry.to_json())
        assert restored.html == entry.html
        assert restored.images == entry.images
        assert restored.generated_at == entry.generated_at

    def test_from_json_malformed_raises_value_error(self) -> None:
        """from_json raises ValueError on missing keys or invalid JSON."""
        with pytest.raises(ValueError, match="Malformed cache entry"):
            SectionCacheEntry.from_json('{"bad": true}')

    def test_from_json_invalid_json_raises_value_error(self) -> None:
        """from_json raises ValueError on non-JSON input."""
        with pytest.raises(ValueError, match="Malformed cache entry"):
            SectionCacheEntry.from_json("not json at all")


# ── Memory Cache ──


class TestSectionCacheMemory:
    def test_set_and_get(self) -> None:
        """set_sync + get_sync roundtrip."""
        cache = SectionCache(max_memory=10, redis_ttl=60)
        entry = _make_entry()
        cache.set_sync("conn1", "hash_abc", entry)
        result = cache.get_sync("conn1", "hash_abc")
        assert result is not None
        assert result.html == entry.html

    def test_miss_returns_none(self) -> None:
        """get_sync for unknown key returns None."""
        cache = SectionCache(max_memory=10, redis_ttl=60)
        assert cache.get_sync("conn1", "nonexistent") is None

    def test_lru_eviction(self) -> None:
        """Oldest entry is evicted when cache is full."""
        cache = SectionCache(max_memory=3, redis_ttl=60)
        cache.set_sync("c", "h1", _make_entry("a"))
        cache.set_sync("c", "h2", _make_entry("b"))
        cache.set_sync("c", "h3", _make_entry("c"))
        # At capacity — adding h4 should evict h1
        cache.set_sync("c", "h4", _make_entry("d"))
        assert cache.get_sync("c", "h1") is None
        assert cache.get_sync("c", "h4") is not None

    def test_clear_memory(self) -> None:
        """clear_memory empties the cache."""
        cache = SectionCache(max_memory=10, redis_ttl=60)
        cache.set_sync("c", "h1", _make_entry())
        cache.clear_memory()
        assert cache.get_sync("c", "h1") is None

    @pytest.mark.asyncio
    async def test_invalidate_connection_memory(self) -> None:
        """invalidate_connection removes only matching connection entries."""
        cache = SectionCache(max_memory=10, redis_ttl=60)
        cache.set_sync("conn1", "h1", _make_entry("a"))
        cache.set_sync("conn1", "h2", _make_entry("b"))
        cache.set_sync("conn2", "h3", _make_entry("c"))

        mock_redis = AsyncMock()
        mock_redis.scan.return_value = (0, [])

        with patch("app.core.redis.get_redis", return_value=mock_redis):
            cleared = await cache.invalidate_connection("conn1")

        assert cleared >= 2  # At least 2 memory entries
        assert cache.get_sync("conn1", "h1") is None
        assert cache.get_sync("conn1", "h2") is None
        assert cache.get_sync("conn2", "h3") is not None


# ── Async Cache (Redis mocked) ──


class TestSectionCacheAsync:
    @pytest.mark.asyncio
    async def test_set_writes_to_redis(self) -> None:
        """Async set stores in memory AND calls redis.set with TTL."""
        cache = SectionCache(max_memory=10, redis_ttl=3600)
        entry = _make_entry()
        mock_redis = AsyncMock()

        with patch("app.core.redis.get_redis", return_value=mock_redis):
            await cache.set("conn1", "hash_abc", entry)

        # Memory populated
        assert cache.get_sync("conn1", "hash_abc") is not None
        # Redis called
        mock_redis.set.assert_called_once()
        call_args = mock_redis.set.call_args
        assert call_args[0][0] == "section_cache:conn1:hash_abc"
        assert call_args[1]["ex"] == 3600

    @pytest.mark.asyncio
    async def test_get_from_redis_on_memory_miss(self) -> None:
        """Async get falls back to Redis when memory misses, back-fills memory."""
        cache = SectionCache(max_memory=10, redis_ttl=3600)
        entry = _make_entry("<table>from redis</table>")
        mock_redis = AsyncMock()
        mock_redis.get.return_value = entry.to_json()

        with patch("app.core.redis.get_redis", return_value=mock_redis):
            result = await cache.get("conn1", "hash_xyz")

        assert result is not None
        assert result.html == "<table>from redis</table>"
        # Back-filled into memory
        assert cache.get_sync("conn1", "hash_xyz") is not None

    @pytest.mark.asyncio
    async def test_redis_failure_graceful(self) -> None:
        """Redis error doesn't raise — falls back to memory-only."""
        from redis.exceptions import ConnectionError as RedisConnectionError

        cache = SectionCache(max_memory=10, redis_ttl=3600)
        mock_redis = AsyncMock()
        mock_redis.get.side_effect = RedisConnectionError("connection refused")

        with patch("app.core.redis.get_redis", return_value=mock_redis):
            result = await cache.get("conn1", "hash_xyz")

        assert result is None  # Graceful fallback

    @pytest.mark.asyncio
    async def test_get_many_batch(self) -> None:
        """get_many returns cached entries from memory + Redis."""
        cache = SectionCache(max_memory=10, redis_ttl=3600)
        # Pre-populate one in memory
        entry_mem = _make_entry("<table>mem</table>")
        cache.set_sync("conn1", "hash_a", entry_mem)

        entry_redis = _make_entry("<table>redis</table>")
        mock_redis = AsyncMock()
        mock_redis.mget.return_value = [entry_redis.to_json()]

        with patch("app.core.redis.get_redis", return_value=mock_redis):
            results = await cache.get_many(
                "conn1",
                {"node_a": "hash_a", "node_b": "hash_b"},
            )

        assert "node_a" in results
        assert results["node_a"].html == "<table>mem</table>"
        assert "node_b" in results
        assert results["node_b"].html == "<table>redis</table>"

    @pytest.mark.asyncio
    async def test_invalidate_connection_redis(self) -> None:
        """invalidate_connection scans + deletes Redis keys."""
        cache = SectionCache(max_memory=10, redis_ttl=3600)
        cache.set_sync("conn1", "h1", _make_entry())

        mock_redis = AsyncMock()
        mock_redis.scan.return_value = (0, ["section_cache:conn1:h1", "section_cache:conn1:h2"])
        mock_redis.delete.return_value = 2

        with patch("app.core.redis.get_redis", return_value=mock_redis):
            cleared = await cache.invalidate_connection("conn1")

        assert cleared >= 3  # 1 memory + 2 redis
        mock_redis.delete.assert_called_once()


# ── Singleton ──


class TestSectionCacheSingleton:
    def test_get_section_cache_singleton(self) -> None:
        """get_section_cache returns same instance on repeated calls."""
        clear_section_cache()
        c1 = get_section_cache()
        c2 = get_section_cache()
        assert c1 is c2
        clear_section_cache()

    def test_clear_section_cache_resets(self) -> None:
        """clear_section_cache resets the singleton."""
        clear_section_cache()
        c1 = get_section_cache()
        clear_section_cache()
        c2 = get_section_cache()
        assert c1 is not c2
        clear_section_cache()


# ── Converter Integration ──


class TestConverterCacheIntegration:
    def test_convert_with_cache_populates(self) -> None:
        """convert() with connection_id populates the memory cache."""
        clear_section_cache()
        service = DesignConverterService()
        structure = _make_structure()
        tokens = _make_tokens()

        document = EmailDesignDocument.from_legacy(structure, tokens)
        result = service.convert_document(
            document,
            use_components=True,
            connection_id="conn_test",
        )

        assert result.sections_count >= 1
        assert result.html != ""
        # Cache should have been populated — second call should hit
        result2 = service.convert_document(
            document,
            use_components=True,
            connection_id="conn_test",
        )
        assert result2.cache_hit_rate is not None
        assert result2.cache_hit_rate > 0.0
        clear_section_cache()

    def test_convert_without_connection_id_no_cache(self) -> None:
        """convert() without connection_id skips caching."""
        clear_section_cache()
        service = DesignConverterService()
        structure = _make_structure()
        tokens = _make_tokens()

        document = EmailDesignDocument.from_legacy(structure, tokens)
        result = service.convert_document(document, use_components=True)
        assert result.cache_hit_rate is None
        clear_section_cache()

    def test_convert_cache_disabled(self) -> None:
        """convert() with cache disabled skips caching even with connection_id."""
        clear_section_cache()
        service = DesignConverterService()
        structure = _make_structure()
        tokens = _make_tokens()

        with patch("app.design_sync.converter_service.get_settings") as mock_settings:
            mock_cfg = mock_settings.return_value
            mock_cfg.design_sync.section_cache_enabled = False
            mock_cfg.design_sync.section_cache_memory_max = 500
            mock_cfg.design_sync.section_cache_redis_ttl = 3600
            mock_cfg.design_sync.sibling_detection_enabled = False
            mock_cfg.design_sync.custom_component_enabled = False
            mock_cfg.design_sync.custom_component_max_per_email = 0

            document = EmailDesignDocument.from_legacy(structure, tokens)
            result = service.convert_document(
                document,
                use_components=True,
                connection_id="conn_test",
            )

        assert result.cache_hit_rate is None
        clear_section_cache()

    def test_convert_changed_section_partial_hit(self) -> None:
        """Changing one section's content causes a cache miss for that section."""
        clear_section_cache()
        service = DesignConverterService()
        tokens = _make_tokens()

        # Structure with 2 frames
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="page1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="frame1",
                            name="Header",
                            type=DesignNodeType.FRAME,
                            width=600.0,
                            height=100.0,
                            y=0.0,
                            children=[
                                DesignNode(
                                    id="t1",
                                    name="Logo",
                                    type=DesignNodeType.TEXT,
                                    text_content="Brand",
                                    width=200.0,
                                    height=24.0,
                                    x=20.0,
                                    y=20.0,
                                ),
                                DesignNode(
                                    id="img1",
                                    name="Logo Image",
                                    type=DesignNodeType.IMAGE,
                                    width=120.0,
                                    height=40.0,
                                    x=200.0,
                                    y=10.0,
                                ),
                            ],
                        ),
                        DesignNode(
                            id="frame2",
                            name="Content",
                            type=DesignNodeType.FRAME,
                            width=600.0,
                            height=300.0,
                            y=100.0,
                            children=[
                                DesignNode(
                                    id="t2",
                                    name="Body",
                                    type=DesignNodeType.TEXT,
                                    text_content="Original body",
                                    width=560.0,
                                    height=24.0,
                                    x=20.0,
                                    y=20.0,
                                )
                            ],
                        ),
                    ],
                )
            ],
        )

        document = EmailDesignDocument.from_legacy(structure, tokens)
        # First conversion — all misses
        r1 = service.convert_document(document, use_components=True, connection_id="conn_partial")
        assert r1.sections_count >= 2
        assert r1.cache_hit_rate == 0.0

        # Second conversion — same input — all hits
        r2 = service.convert_document(document, use_components=True, connection_id="conn_partial")
        assert r2.cache_hit_rate == 1.0

        # Modify text in frame2
        structure_modified = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="page1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        structure.pages[0].children[0],  # Same header
                        DesignNode(
                            id="frame2",
                            name="Content",
                            type=DesignNodeType.FRAME,
                            width=600.0,
                            height=300.0,
                            y=100.0,
                            children=[
                                DesignNode(
                                    id="t2",
                                    name="Body",
                                    type=DesignNodeType.TEXT,
                                    text_content="Modified body",
                                    width=560.0,
                                    height=24.0,
                                    x=20.0,
                                    y=20.0,
                                )
                            ],
                        ),
                    ],
                )
            ],
        )

        # Third conversion — partial hit (header cached, content re-rendered)
        document_modified = EmailDesignDocument.from_legacy(structure_modified, tokens)
        r3 = service.convert_document(
            document_modified, use_components=True, connection_id="conn_partial"
        )
        assert r3.cache_hit_rate is not None
        assert 0.0 < r3.cache_hit_rate < 1.0
        clear_section_cache()

    def test_convert_different_target_clients_full_miss(self) -> None:
        """Changing target_clients causes all cache misses (different hashes)."""
        clear_section_cache()
        service = DesignConverterService()
        structure = _make_structure()
        tokens = _make_tokens()

        document = EmailDesignDocument.from_legacy(structure, tokens)
        r1 = service.convert_document(
            document,
            use_components=True,
            connection_id="conn_tc",
            target_clients=["gmail"],
        )
        assert r1.cache_hit_rate == 0.0

        # Same structure, different target_clients
        r2 = service.convert_document(
            document,
            use_components=True,
            connection_id="conn_tc",
            target_clients=["outlook"],
        )
        assert r2.cache_hit_rate == 0.0  # Full miss
        clear_section_cache()


# ── Admin Endpoint ──

BASE = "/api/v1/design-sync"


@pytest.fixture(autouse=True)
def _disable_rate_limit() -> Generator[None]:
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture
def _auth_admin() -> Generator[None]:
    user = _make_user("admin")
    app.dependency_overrides[get_current_user] = lambda: user
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def _auth_viewer() -> Generator[None]:
    user = _make_user("viewer")
    app.dependency_overrides[get_current_user] = lambda: user
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.usefixtures("_auth_admin")
def test_clear_cache_endpoint(client: TestClient) -> None:
    """DELETE /connections/{id}/cache clears entries and returns count."""
    clear_section_cache()
    cache = get_section_cache()
    cache.set_sync("42", "h1", _make_entry())
    cache.set_sync("42", "h2", _make_entry())

    with patch("app.core.redis.get_redis", new_callable=AsyncMock) as mock_get:
        mock_redis = AsyncMock()
        mock_redis.scan.return_value = (0, [])
        mock_get.return_value = mock_redis

        resp = client.delete(f"{BASE}/connections/42/cache")

    assert resp.status_code == 200
    body = resp.json()
    assert body["cleared_entries"] >= 2
    clear_section_cache()


@pytest.mark.usefixtures("_auth_viewer")
def test_clear_cache_viewer_forbidden(client: TestClient) -> None:
    """Viewer role gets 403 on cache clear (requires admin)."""
    resp = client.delete(f"{BASE}/connections/1/cache")
    assert resp.status_code == 403


def test_clear_cache_unauthenticated(client: TestClient) -> None:
    """Unauthenticated request returns 401."""
    app.dependency_overrides.clear()
    resp = client.delete(f"{BASE}/connections/1/cache")
    assert resp.status_code == 401


# ── Phase 38.4 Tests ──


class TestHashIncludesTextStyling:
    """Bug 25: Cache hash must include text styling fields."""

    def test_different_font_size_different_hash(self) -> None:
        tokens = _make_tokens()
        s1 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", font_size=16.0)])
        s2 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", font_size=24.0)])
        h1 = compute_section_hash(s1, tokens, container_width=600)
        h2 = compute_section_hash(s2, tokens, container_width=600)
        assert h1 != h2

    def test_different_font_weight_different_hash(self) -> None:
        tokens = _make_tokens()
        s1 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", font_weight=400)])
        s2 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", font_weight=700)])
        h1 = compute_section_hash(s1, tokens, container_width=600)
        h2 = compute_section_hash(s2, tokens, container_width=600)
        assert h1 != h2

    def test_different_font_family_different_hash(self) -> None:
        tokens = _make_tokens()
        s1 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", font_family="Arial")])
        s2 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", font_family="Georgia")])
        h1 = compute_section_hash(s1, tokens, container_width=600)
        h2 = compute_section_hash(s2, tokens, container_width=600)
        assert h1 != h2

    def test_different_is_heading_different_hash(self) -> None:
        tokens = _make_tokens()
        s1 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", is_heading=False)])
        s2 = _make_section(texts=[TextBlock(node_id="t1", content="Hi", is_heading=True)])
        h1 = compute_section_hash(s1, tokens, container_width=600)
        h2 = compute_section_hash(s2, tokens, container_width=600)
        assert h1 != h2

    def test_same_styling_same_hash(self) -> None:
        tokens = _make_tokens()
        s1 = _make_section(
            texts=[TextBlock(node_id="t1", content="Hi", font_size=16.0, font_weight=400)]
        )
        s2 = _make_section(
            texts=[TextBlock(node_id="t1", content="Hi", font_size=16.0, font_weight=400)]
        )
        h1 = compute_section_hash(s1, tokens, container_width=600)
        h2 = compute_section_hash(s2, tokens, container_width=600)
        assert h1 == h2


# ── #581: the cache key covers everything the renderer reads ──

_CASE_5 = Path(__file__).resolve().parents[3] / "data" / "debug" / "5"

# The two EmailSection fields the fixed key leaves out (contract of #581).
# Kept local so the compute_section_hash coverage test runs on a head where
# section_cache._UNHASHED_FIELDS does not exist yet; tied to the real constant
# by test_unhashed_fields_are_the_two_positions.
_EXPECTED_UNHASHED: frozenset[tuple[type, str]] = frozenset(
    {(EmailSection, "y_position"), (EmailSection, "x_position")}
)


@pytest.fixture(scope="module")
def case5_raw() -> dict[str, Any]:
    raw: dict[str, Any] = json.loads((_CASE_5 / "structure.json").read_text())
    return raw


@pytest.fixture(scope="module")
def case5_tokens() -> ExtractedTokens:
    return load_tokens_from_json(_CASE_5 / "tokens.json")


@pytest.fixture
def _cache_on_llm_off(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    """Section cache on, LLM custom-component generation off, empty cache both ends."""
    ds = get_settings().design_sync
    monkeypatch.setattr(ds, "section_cache_enabled", True)
    monkeypatch.setattr(ds, "custom_component_enabled", False)
    clear_section_cache()
    yield
    clear_section_cache()


def _case5_document(tokens: ExtractedTokens) -> EmailDesignDocument:
    return EmailDesignDocument.from_legacy(
        load_structure_from_json(_CASE_5 / "structure.json"), tokens
    )


def _document_from_raw(
    raw: dict[str, Any], tokens: ExtractedTokens, tmp_path: Path
) -> EmailDesignDocument:
    path = tmp_path / "structure.json"
    path.write_text(json.dumps(raw))
    return EmailDesignDocument.from_legacy(load_structure_from_json(path), tokens)


def _find_node(node: dict[str, Any], node_id: str) -> dict[str, Any] | None:
    if node.get("id") == node_id:
        return node
    for child in node.get("children", []):
        found = _find_node(child, node_id)
        if found is not None:
            return found
    return None


def _set(node_id: str, key: str, value: object) -> Callable[[dict[str, Any]], bool]:
    """Mutation: set ``key`` on the JSON node ``node_id``; True = the design changed."""

    def mutate(raw: dict[str, Any]) -> bool:
        node = None
        for page in raw["pages"]:
            node = _find_node(page, node_id)
            if node is not None:
                break
        assert node is not None, f"node {node_id} not in data/debug/5/structure.json"
        assert node.get(key) != value, f"{node_id}.{key} already {value!r}"
        node[key] = value
        return True

    return mutate


def _pop_first_section(raw: dict[str, Any]) -> bool:
    raw["pages"][0]["children"][0]["children"].pop(0)
    return True


def _no_change(raw: dict[str, Any]) -> bool:
    return False


# 15 matches in data/debug/5: a group or peeled row of 3 that misses -> 12/15;
# one standalone section that misses -> 14/15 (derived).
_RESYNC_CASES = [
    pytest.param(
        _set("2833:1639", "hyperlink", "https://example.com/changed-link"), None, id="link"
    ),
    pytest.param(_set("2833:1639", "fill_color", "#FF00AA"), None, id="fill"),
    pytest.param(_set("2833:1640", "text_color", "#00AA55"), None, id="label-colour"),
    pytest.param(_set("2833:1639", "corner_radius", 3.0), None, id="radius"),
    pytest.param(_set("2833:1635", "text_color", "#AA0055"), None, id="heading-colour"),
    pytest.param(_set("2833:1635", "text_align", "center"), None, id="heading-alignment"),
    pytest.param(_set("2833:1637", "line_height_px", 40.0), None, id="line-height"),
    pytest.param(
        _set("2833:1701", "text_content", "Sydney"), pytest.approx(0.80), id="group-member"
    ),
    pytest.param(
        _set("2833:1654", "text_content", "Changed caption"), pytest.approx(0.80), id="peel-member"
    ),
    pytest.param(_pop_first_section, None, id="index-shift"),
    pytest.param(
        _set("2833:1640", "text_content", "Shop now"),
        pytest.approx(0.93, abs=0.01),
        id="control-button-text",
    ),
    pytest.param(
        _set("2833:1635", "text_content", "New heading"),
        pytest.approx(0.93, abs=0.01),
        id="control-heading-text",
    ),
    pytest.param(_no_change, 1.0, id="unchanged"),
]


@pytest.mark.usefixtures("_cache_on_llm_off")
@pytest.mark.parametrize(("mutate", "expected_hit_rate"), _RESYNC_CASES)
def test_reconvert_after_edit_matches_cleared_cache(
    mutate: Callable[[dict[str, Any]], bool],
    expected_hit_rate: object,
    case5_raw: dict[str, Any],
    case5_tokens: ExtractedTokens,
    tmp_path: Path,
) -> None:
    """#581: converting an edited design on a warm cache equals a cold conversion."""
    service = DesignConverterService()
    first = service.convert_document(_case5_document(case5_tokens), connection_id="c1")

    edited_raw = copy.deepcopy(case5_raw)
    changed = mutate(edited_raw)
    edited = _document_from_raw(edited_raw, case5_tokens, tmp_path)
    warm = service.convert_document(edited, connection_id="c1")
    clear_section_cache()
    cold: ConversionResult = service.convert_document(edited, connection_id="c1")

    if changed:
        assert cold.html != first.html, "the edit does not change the HTML: the case proves nothing"
    else:
        assert cold.html == first.html
    assert warm.html == cold.html, "warm cache served HTML that a cold conversion does not produce"
    if expected_hit_rate is not None:
        assert warm.cache_hit_rate == expected_hit_rate


async def _identity_compile(
    mjml: str, *, target_clients: list[str] | None = None
) -> MjmlCompileResult:
    """Sidecar stand-in: the "compiled" HTML is the MJML source itself."""
    return MjmlCompileResult(html=mjml, errors=[], build_time_ms=0.0)


# Token-only edits. No text node in structure.json uses Inter, the family of the
# text styles below, so the line heights reach the MJML through the tokens alone.
# The first style whose name fits a role wins, so list order is an input too.
@pytest.mark.usefixtures("_cache_on_llm_off")
@pytest.mark.parametrize(
    ("token_list", "style_name", "edit", "to_front"),
    [
        pytest.param("colors", "Grey", {"name": "Background/Grey"}, False, id="colour-rename"),
        pytest.param(
            "typography", "H1 Headline", {"line_height": 70.0}, False, id="heading-line-height"
        ),
        pytest.param(
            "typography", "Button Text", {"line_height": 30.0}, False, id="body-line-height"
        ),
        pytest.param("typography", "Paragraph", {}, True, id="typography-reorder"),
        pytest.param("colors", "Grey", {}, False, id="unchanged"),
    ],
)
async def test_mjml_reconvert_after_token_edit_matches_cleared_cache(
    token_list: str,
    style_name: str,
    edit: dict[str, Any],
    to_front: bool,
    case5_tokens: ExtractedTokens,
) -> None:
    """#581 (MJML path): a style edit on a warm cache equals a cold conversion."""
    styles: list[Any] = getattr(case5_tokens, token_list)
    assert [s.name for s in styles].count(style_name) == 1
    edited_styles = [dataclasses.replace(s, **edit) if s.name == style_name else s for s in styles]
    if to_front:
        edited_styles.sort(key=lambda s: s.name != style_name)  # stable: the rest keep their order
    edited_list: dict[str, Any] = {token_list: edited_styles}
    document = _case5_document(case5_tokens)
    edited = _case5_document(dataclasses.replace(case5_tokens, **edited_list))
    assert edited.sections == document.sections, "the edit must be in the tokens only"

    service = DesignConverterService()
    # Redis always misses: clear_section_cache() empties the memory layer only.
    mock_redis = AsyncMock()
    mock_redis.get.return_value = None
    with (
        patch("app.core.redis.get_redis", return_value=mock_redis),
        patch.object(service, "compile_mjml", new=AsyncMock(side_effect=_identity_compile)),
    ):
        first = await service.convert_document_mjml(document, connection_id="c1")
        warm = await service.convert_document_mjml(edited, connection_id="c1")
        clear_section_cache()
        cold = await service.convert_document_mjml(edited, connection_id="c1")

    assert cold.cache_hit_rate == 0.0
    if edited_styles != styles:
        assert cold.html != first.html, "the edit does not change the HTML: the case proves nothing"
    else:
        assert warm.cache_hit_rate == 1.0
        assert warm.html == first.html
    assert warm.html == cold.html, "warm cache served HTML that a cold conversion does not produce"


# ── #581: every field reachable from the key reaches it ──

_Chain = tuple[tuple[type, str], ...]
_Flip = tuple[str, _Chain, object]


def _hint_classes(hint: Any) -> Iterator[Any]:
    if get_origin(hint) is None:
        yield hint
        return
    for arg in get_args(hint):
        if arg is not Ellipsis:
            yield from _hint_classes(arg)


def _reachable_dataclasses(root: type) -> set[type]:
    """Every dataclass reachable from ``root`` through its fields' type hints."""
    seen: set[type] = set()
    stack: list[type] = [root]
    while stack:
        cls = stack.pop()
        if cls in seen:
            continue
        seen.add(cls)
        for hint in get_type_hints(cls).values():
            stack.extend(
                t
                for t in _hint_classes(hint)
                if isinstance(t, type) and dataclasses.is_dataclass(t)
            )
    return seen


def _flip_dataclass(obj: Any) -> Iterator[_Flip]:
    """One variant of ``obj`` per leaf, each with exactly that leaf changed."""
    for f in dataclasses.fields(obj):
        owner: tuple[type, str] = (obj.__class__, f.name)
        for path, chain, new_value in _flip_value(getattr(obj, f.name), owner):
            yield f".{f.name}{path}", chain, dataclasses.replace(obj, **{f.name: new_value})


def _flip_value(value: object, owner: tuple[type, str]) -> Iterator[_Flip]:
    if value is None:
        return
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        for path, chain, new in _flip_dataclass(value):
            yield path, (owner, *chain), new
    elif isinstance(value, bool):
        yield "", (owner,), not value
    elif isinstance(value, enum.Enum):
        yield "", (owner,), next(m for m in type(value) if m is not value)
    elif isinstance(value, int):
        yield "", (owner,), value + 1
    elif isinstance(value, float):
        yield "", (owner,), value + 1.5
    elif isinstance(value, str):
        yield "", (owner,), value + "x"
    elif isinstance(value, (list, tuple)):
        items: list[Any] = list(cast("Iterable[Any]", value))
        rebuild = list if isinstance(value, list) else tuple
        if items:
            yield "+[copy]", (owner,), rebuild([*items, items[0]])
        for i, item in enumerate(items):
            for path, chain, new_item in _flip_value(item, owner):
                yield f"[{i}]{path}", chain, rebuild([*items[:i], new_item, *items[i + 1 :]])
    elif isinstance(value, dict):
        mapping: dict[Any, Any] = dict(cast("dict[object, object]", value))
        yield "+{key}", (owner,), {**mapping, "flip_key": "flip_value"}
        for key, item in mapping.items():
            for path, chain, new_item in _flip_value(item, owner):
                yield f"[{key!r}]{path}", chain, {**mapping, key: new_item}
    else:
        raise TypeError(
            f"no flip rule for {type(value).__name__} at {owner[0].__name__}.{owner[1]}"
        )


def _key_misses(
    root: Any,
    key_of: Callable[[Any], str],
    unhashed: frozenset[tuple[type, str]],
) -> list[str]:
    """Paths whose flip leaves the key unchanged; asserts the walk covered every field."""
    base = key_of(root)
    covered: set[tuple[type, str]] = set()
    misses: list[str] = []
    for path, chain, new_root in _flip_dataclass(root):
        covered.update(chain)
        if any(link in unhashed for link in chain):
            continue
        if key_of(new_root) == base:
            misses.append(f"{type(root).__name__}{path}")
    every_field = {
        (cls, f.name)
        for cls in _reachable_dataclasses(root.__class__)
        for f in dataclasses.fields(cls)
    }
    not_walked = sorted(f"{cls.__name__}.{name}" for cls, name in every_field - covered)
    assert not not_walked, f"fixture/walker never flipped: {not_walked}"
    return misses


def _full_style_run() -> StyleRun:
    return StyleRun(
        start=0,
        end=5,
        bold=True,
        italic=True,
        underline=True,
        strikethrough=True,
        color_hex="#112233",
        font_size=14.0,
        link_url="https://example.com/run",
        font_family="Georgia",
        font_weight=700,
        letter_spacing=0.5,
    )


def _full_text(node_id: str = "t1") -> TextBlock:
    return TextBlock(
        node_id=node_id,
        content="Hello",
        font_size=16.0,
        is_heading=True,
        font_family="Inter",
        font_weight=700,
        line_height=24.0,
        letter_spacing=0.5,
        text_color="#222222",
        text_align="left",
        hyperlink="https://example.com/text",
        style_runs=(_full_style_run(),),
        text_transform="uppercase",
        text_decoration="underline",
        source_frame_id="f1",
        role_hint="heading",
    )


def _full_radius() -> CornerRadiusSpec:
    return CornerRadiusSpec(scalar=4.0, per_corner=(4.0, 4.0, 2.0, 2.0))


def _full_image(node_id: str = "i1") -> ImagePlaceholder:
    return ImagePlaceholder(
        node_id=node_id,
        node_name="Hero",
        width=600.0,
        height=300.0,
        is_background=True,
        export_node_id="e1",
        corner_radius_spec=_full_radius(),
        stroke_color="#cccccc",
        stroke_weight=1.0,
    )


def _full_button(node_id: str = "b1") -> ButtonElement:
    return ButtonElement(
        node_id=node_id,
        text="Go",
        width=120.0,
        height=40.0,
        fill_color="#0000ff",
        url="https://example.com/button",
        border_radius=6.0,
        text_color="#ffffff",
        stroke_color="#000000",
        stroke_weight=1.0,
        icon_node_id="icon1",
        font_size=14.0,
        font_weight=700,
        font_family="Inter",
        corner_radius_spec=_full_radius(),
        padding_top=12.0,
        padding_right=24.0,
        padding_bottom=12.0,
        padding_left=24.0,
        align="center",
    )


def _full_section(node_id: str = "s1") -> EmailSection:
    return EmailSection(
        section_type=EmailSectionType.CONTENT,
        node_id=node_id,
        node_name="Section",
        y_position=100.0,
        x_position=20.0,
        width=600.0,
        height=400.0,
        column_layout=ColumnLayout.TWO_COLUMN,
        column_count=2,
        texts=[_full_text()],
        images=[_full_image()],
        buttons=[_full_button()],
        spacing_after=16.0,
        bg_color="#ffffff",
        padding_top=10.0,
        padding_right=20.0,
        padding_bottom=30.0,
        padding_left=40.0,
        item_spacing=8.0,
        element_gaps=(8.0,),
        column_groups=[
            ColumnGroup(
                column_idx=0,
                node_id="col1",
                node_name="Column",
                texts=[_full_text("t2")],
                images=[_full_image("i2")],
                buttons=[_full_button("b2")],
                width=300.0,
                dividers=[ColumnDivider(node_id="d1", stroke_color="#dddddd", stroke_weight=1.0)],
                content_order=("t2", "i2", "b2", "d1"),
                stroke_color="#d9d9d9",
                stroke_weight=1.0,
                sizing_horizontal="FILL",
            )
        ],
        column_width_fractions=(0.5, 0.5),
        classification_confidence=0.9,
        vlm_classification="content",
        vlm_confidence=0.8,
        content_roles=("heading",),
        child_content_groups=[
            ContentGroup(
                frame_node_id="g1",
                frame_name="Group",
                texts=[_full_text("t3")],
                images=[_full_image("i3")],
                buttons=[_full_button("b3")],
                content_order=("t3", "i3", "b3"),
            )
        ],
        boundary_above="hard",
        boundary_below="soft",
        sampled_top_color="#ffffff",
        sampled_bottom_color="#eeeeee",
        container_bg="#f0f0f0",
        parent_wrapper_id="w1",
        inner_bg="#fafafa",
        inner_radius=8.0,
        inner_card_fixed_width=560,
        is_physical_card_surface=True,
        physical_card_signals=("aspect",),
        stroke_color="#cccccc",
        stroke_weight=1.0,
        peel_row_id="row1",
        content_rows=(ContentRow(node_ids=("t1", "b1"), y=10.0, height=40.0),),
        gradient_ref="grad1",
        effects_summary="1:DROP_SHADOW",
        sizing_horizontal="FILL",
    )


def _full_component_match() -> ComponentMatch:
    inner = SlotFill(slot_id="cta", value='<a href="https://example.com">Go</a>', slot_type="cta")
    return ComponentMatch(
        section_idx=0,
        section=_full_section(),
        component_slug="article-card",
        slot_fills=[
            SlotFill(
                slot_id="heading",
                value="Hello",
                slot_type="composite",
                attr_overrides={"href": "https://example.com/slot"},
                stacked_before="<tr><td>before</td></tr>",
                stacked_after="<tr><td>after</td></tr>",
                composite=CompositeSlot(
                    children=(inner,),
                    after_slot="heading",
                    cell_style="padding:8px",
                    align="left",
                    child_separator="\n",
                ),
            )
        ],
        token_overrides=[
            TokenOverride(css_property="color", target_class="textblock-heading", value="#ff0000")
        ],
        spacing_after=24.0,
        confidence=0.9,
        mjml_template="<mj-section></mj-section>",
    )


def _full_repeating_group() -> RepeatingGroup:
    return RepeatingGroup(
        sections=[_full_section("s1"), _full_section("s2")],
        container_bgcolor="#f5f5f5",
        container_padding=(10.0, 20.0, 30.0, 40.0),
        pattern_component="article-card",
        repeat_count=2,
        group_confidence=0.75,
        internal_rules=(BandRule(after_member_index=0, stroke_color="#e0e0e0", stroke_weight=1.0),),
    )


def _full_tokens() -> ExtractedTokens:
    color = ExtractedColor(name="Brand", hex="#112233", opacity=0.9)
    return ExtractedTokens(
        colors=[color],
        typography=[
            ExtractedTypography(
                name="Heading",
                family="Inter",
                weight="700",
                size=24.0,
                line_height=32.0,
                letter_spacing=0.5,
                text_transform="uppercase",
                text_decoration="underline",
            )
        ],
        spacing=[ExtractedSpacing(name="md", value=16.0)],
        variables_source=True,
        modes={"Light": "1:0"},
        stroke_colors=[color],
        variables=[
            ExtractedVariable(
                name="brand",
                collection="Colours",
                type="COLOR",
                values_by_mode={"1:0": "#112233"},
                is_alias=True,
                alias_path="base/brand",
            )
        ],
        dark_colors=[color],
        gradients=[
            ExtractedGradient(
                name="Hero",
                type="linear",
                angle=90.0,
                stops=(("#112233", 0.0),),
                fallback_hex="#223344",
                node_id="s1",
            )
        ],
    )


# Token fields left out of the cache scope: no cached HTML reads them from the tokens.
_UNHASHED_TOKEN_FIELDS: frozenset[tuple[type, str]] = frozenset(
    {
        (ExtractedTokens, "variables_source"),  # says where the colours came from
        (ExtractedTokens, "modes"),  # mode names; the dark values are in dark_colors
        (ExtractedTokens, "stroke_colors"),  # strokes render from the section's own field
        (ExtractedTokens, "variables"),  # raw variables; the resolved ones are in colors
        (ExtractedTokens, "gradients"),  # reach the HTML path through the ComponentMatch
    }
)


def test_cache_scope_covers_every_token_field() -> None:
    """#581: every token field path moves the scope, except the fields listed above."""
    misses = _key_misses(
        _full_tokens(),
        lambda tokens: compute_cache_scope(tokens, container_width=600),
        _UNHASHED_TOKEN_FIELDS,
    )
    assert not misses, f"{len(misses)} field paths do not reach the cache scope:\n" + "\n".join(
        misses
    )


def test_section_hash_covers_every_section_field() -> None:
    """#581 (MJML path): every EmailSection field path except the positions moves the hash."""
    tokens = _make_tokens()
    misses = _key_misses(
        _full_section(),
        lambda s: compute_section_hash(s, tokens, container_width=600),
        _EXPECTED_UNHASHED,
    )
    assert not misses, f"{len(misses)} field paths do not reach the section hash:\n" + "\n".join(
        misses
    )


@pytest.mark.parametrize(
    "root_factory",
    [_full_component_match, _full_repeating_group],
    ids=["ComponentMatch", "RepeatingGroup"],
)
def test_render_key_covers_every_field(root_factory: Callable[[], Any]) -> None:
    """#581: every field path under a match or a group moves the render key."""
    from app.design_sync.section_cache import (
        _UNHASHED_FIELDS,  # pyright: ignore[reportPrivateUsage]
        compute_render_key,
    )

    scope: str = compute_cache_scope(_make_tokens(), container_width=600)
    misses = _key_misses(
        root_factory(),
        lambda root: compute_render_key(scope, root),
        _UNHASHED_FIELDS,
    )
    assert not misses, f"{len(misses)} field paths do not reach the render key:\n" + "\n".join(
        misses
    )


def test_unhashed_fields_are_the_two_positions() -> None:
    from app.design_sync.section_cache import (
        _UNHASHED_FIELDS,  # pyright: ignore[reportPrivateUsage]
    )

    assert _UNHASHED_FIELDS == _EXPECTED_UNHASHED


def test_canonical_rejects_unknown_types() -> None:
    from app.design_sync.section_cache import (
        _canonical,  # pyright: ignore[reportPrivateUsage]
    )

    with pytest.raises(TypeError):
        _canonical(object())


@pytest.mark.parametrize("field_name", sorted(name for _, name in _EXPECTED_UNHASHED))
def test_unhashed_position_shift_leaves_html_unchanged(
    field_name: str, case5_tokens: ExtractedTokens, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#581: the fields left out of the key do not change the rendered HTML.

    Doubles the field and adds 1000 on every analysed section of data/debug/5, so
    the distances between sections change while their relative order (which the
    peel-row sort reads from x) is kept.
    """
    monkeypatch.setattr(get_settings().design_sync, "custom_component_enabled", False)
    document = _case5_document(case5_tokens)
    populated = [s for s in document.sections if getattr(s, field_name) is not None]
    assert populated, f"no section of data/debug/5 carries {field_name}"
    if field_name == "x_position":
        row_ids = [s.peel_row_id for s in document.sections if s.peel_row_id and s.x_position]
        assert any(row_ids.count(r) > 1 for r in row_ids), "no peeled row with x to sort"

    shifted = dataclasses.replace(
        document,
        sections=[
            s
            if getattr(s, field_name) is None
            else dataclasses.replace(s, **{field_name: getattr(s, field_name) * 2 + 1000.0})
            for s in document.sections
        ],
    )
    assert shifted.sections != document.sections

    service = DesignConverterService()
    baseline = service.convert_document(document)
    moved = service.convert_document(shifted)
    assert baseline.cache_hit_rate is None
    assert moved.html == baseline.html
