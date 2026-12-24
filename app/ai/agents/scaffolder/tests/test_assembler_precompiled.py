"""Brand tokens reach pre-optimized library templates (#574)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from bs4 import BeautifulSoup

from app.ai.agents.scaffolder.assembler import TemplateAssembler
from app.ai.agents.schemas.build_plan import DesignTokens, EmailBuildPlan, TemplateSelection
from app.ai.templates.models import GoldenTemplate
from app.ai.templates.registry import TemplateRegistry

BRAND_FONT = "Inter, 'Helvetica Neue', Arial, sans-serif"


class _SourceRegistry(TemplateRegistry):
    """Serves the library templates as written, without the pre-optimized HTML."""

    def get(self, name: str) -> GoldenTemplate | None:
        template = super().get(name)
        return replace(template, optimized_html=None) if template else None


@pytest.fixture(scope="module")
def registry() -> TemplateRegistry:
    return TemplateRegistry()


@pytest.fixture(scope="module")
def source_registry() -> TemplateRegistry:
    return _SourceRegistry()


def _assemble(
    registry: TemplateRegistry, name: str, tokens: DesignTokens, *, preoptimized: bool
) -> str:
    assembler = TemplateAssembler(registry=registry)
    html = assembler.assemble(
        EmailBuildPlan(
            template=TemplateSelection(template_name=name, reasoning="test"),
            slot_fills=(),
            design_tokens=tokens,
        )
    )
    assert assembler.used_preoptimized is preoptimized
    return html


def test_brand_tokens_land_as_often_as_in_the_source(
    registry: TemplateRegistry, source_registry: TemplateRegistry
) -> None:
    names = registry.names()
    assert len(names) == 15
    for name in names:
        template = registry.get(name)
        assert template is not None
        assert template.default_tokens is not None
        # One colour per role that no template contains.
        colors = {role: f"#a1b2{i:02d}" for i, role in enumerate(template.default_tokens.colors)}
        assert not any(color in template.html for color in colors.values())
        tokens = DesignTokens(colors=colors, fonts={"body": BRAND_FONT})

        source = _assemble(source_registry, name, tokens, preoptimized=False)
        optimized = _assemble(registry, name, tokens, preoptimized=True)

        wanted = {value: source.count(value) for value in (BRAND_FONT, *colors.values())}
        assert wanted[BRAND_FONT] > 0, name
        assert any(wanted[color] > 0 for color in colors.values()), name
        assert {value: optimized.count(value) for value in wanted} == wanted, name


def test_double_quoted_brand_font_leaves_the_attribute_intact(
    registry: TemplateRegistry, source_registry: TemplateRegistry
) -> None:
    tokens = DesignTokens(fonts={"body": '"Brand Sans", Arial, sans-serif'})
    for reg, preoptimized in ((source_registry, False), (registry, True)):
        html = _assemble(reg, "promotional_hero", tokens, preoptimized=preoptimized)
        article = BeautifulSoup(html, "html.parser").select_one("[role=article]")
        assert article is not None
        assert set(article.attrs) == {"role", "aria-roledescription", "aria-label", "lang", "style"}
        assert "Brand Sans" in str(article["style"])
        assert str(article["style"]).rstrip("; ").endswith("Arial, sans-serif")
