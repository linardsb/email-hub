"""``convert_document_mjml`` with the DSL compiler flag (CE-19). The sidecar is stubbed."""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from lxml import etree

from app.core.config import get_settings
from app.core.exceptions import CompilationError
from app.design_sync.converter_service import (
    ConversionResult,
    DesignConverterService,
    MjmlCompileResult,
)
from app.design_sync.dsl.nodes import ColumnNode, SectionNode, WrapperNode
from app.design_sync.dsl.tests.test_builder import document, frame, image, in_column, text
from app.design_sync.email_design_document import EmailDesignDocument

URL = "https://cdn.test/a.png"


def _document() -> EmailDesignDocument:
    """A preheader and a band with text and two images."""
    preheader = frame(
        "pre", (0, 0, 600, 20), text("peek", (0, 0, 600, 20), "Peek & see"), name="preheader"
    )
    band = in_column(
        text("t", (0, 20, 600, 50)),
        image("found", (0, 70, 600, 40)),
        image("lost", (0, 110, 600, 40)),
    )
    return document(preheader, band)


def _v1(doc: EmailDesignDocument) -> EmailDesignDocument:
    return replace(doc, version="1.0", body=())


async def _convert(doc: EmailDesignDocument, **kwargs: Any) -> tuple[ConversionResult, str]:
    """The result, and the MJML the sidecar was given."""
    service = DesignConverterService()
    compiled = MjmlCompileResult(html="<html><body></body></html>", errors=[], build_time_ms=1)
    with patch.object(service, "compile_mjml", AsyncMock(return_value=compiled)) as sidecar:
        result = await service.convert_document_mjml(doc, **kwargs)
    sidecar.assert_awaited_once()
    assert sidecar.await_args is not None
    return result, sidecar.await_args.args[0]


@pytest.fixture
def dsl_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings().design_sync, "dsl_compiler_enabled", True)


def test_flag_is_off_by_default() -> None:
    assert type(get_settings().design_sync)().dsl_compiler_enabled is False


# ── T14: the template path is untouched ─────────────────────────────


@pytest.mark.asyncio
async def test_flag_off_ignores_the_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings().design_sync, "dsl_compiler_enabled", False)
    doc = _document()
    assert doc.body
    _, with_body = await _convert(doc)
    _, template = await _convert(_v1(doc))
    assert with_body == template


@pytest.mark.asyncio
async def test_flag_on_without_a_tree_uses_the_templates(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = _v1(_document())
    monkeypatch.setattr(get_settings().design_sync, "dsl_compiler_enabled", False)
    _, off = await _convert(doc)
    monkeypatch.setattr(get_settings().design_sync, "dsl_compiler_enabled", True)
    _, on = await _convert(doc)
    assert on == off


# ── T15: the DSL path ───────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("dsl_on")
async def test_repeat_conversion_keeps_ids_and_warnings() -> None:
    """No section cache on this path, so a second call loses nothing (D6)."""
    doc = _document()
    runs = [
        await _convert(doc, connection_id="dsl-repeat", image_urls={"found": URL}) for _ in range(2)
    ]
    for result, mjml in runs:
        assert result.section_node_ids == ("band", "last")
        assert result.sections_count == 2
        assert [w for w in result.warnings if w.startswith("dsl.")] == [
            "dsl.image_unresolved lost: no URL for this image"
        ]
        assert f'src="{URL}"' in mjml
    assert runs[0][1] == runs[1][1]
    assert runs[0][0].warnings == runs[1][0].warnings


@pytest.mark.asyncio
@pytest.mark.usefixtures("dsl_on")
async def test_preheader_goes_to_the_preview_only() -> None:
    _, mjml = await _convert(_document())
    root = etree.fromstring(mjml.encode())
    assert root.findtext(".//mj-preview") == "Peek & see"
    body = root.find("mj-body")
    assert body is not None
    assert "Peek" not in "".join(str(t) for t in body.itertext())


@pytest.mark.asyncio
@pytest.mark.usefixtures("dsl_on")
async def test_broken_tree_raises_before_the_sidecar_is_called() -> None:
    column = ColumnNode(id="c", name="c", children=(), width=599)
    section = SectionNode(id="s", name="s", children=(column,))
    doc = replace(_document(), body=(WrapperNode(id="band", name="w", children=(section,)),))
    service = DesignConverterService()
    with (
        patch.object(service, "compile_mjml", AsyncMock()) as sidecar,
        pytest.raises(CompilationError),
    ):
        await service.convert_document_mjml(doc)
    sidecar.assert_not_awaited()
