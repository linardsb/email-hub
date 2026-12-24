"""Brand tokens reach pre-optimized library templates (#574)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from typing import NamedTuple

import pytest
from bs4 import BeautifulSoup, Tag

from app.ai.agents.scaffolder.assembler import TemplateAssembler
from app.ai.agents.scaffolder.pipeline import ScaffolderPipeline
from app.ai.agents.schemas.build_plan import DesignTokens, EmailBuildPlan, TemplateSelection
from app.ai.templates.models import GoldenTemplate
from app.ai.templates.registry import TemplateRegistry
from app.projects.design_system import BrandPalette, DesignSystem
from app.qa_engine.repair.pipeline import RepairPipeline
from app.shared.color import contrast_ratio, relative_luminance

BRAND_FONT = "Inter, 'Helvetica Neue', Arial, sans-serif"
_TEXT_COLOR_RE = re.compile(r"(?<![\w-])color\s*:\s*(#[0-9a-f]{6})\b", re.IGNORECASE)
_BACKGROUND_RE = re.compile(
    r"(?<![\w-])background(?:-color)?\s*:\s*(#[0-9a-f]{6})\b", re.IGNORECASE
)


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
    assert len(names) >= 15
    for name in names:
        template = registry.get(name)
        assert template is not None
        assert template.default_tokens is not None
        # One colour per role that no template contains: light for backgrounds and for the text
        # on buttons and dark mode, dark for the rest, so that each is readable where it lands
        # (except cta_text on the retention_survey rating buttons, where only white will do).
        light = {"background", "cta_text", "dark_text"}
        colors = {
            role: f"#{'f1f2' if role in light else '1a2b'}{i:02d}"
            for i, role in enumerate(template.default_tokens.colors)
        }
        assert not any(color in template.html for color in colors.values())
        tokens = DesignTokens(colors=colors, fonts={"body": BRAND_FONT})

        source = _assemble(source_registry, name, tokens, preoptimized=False)
        optimized = _assemble(registry, name, tokens, preoptimized=True)

        wanted = {value: source.count(value) for value in (BRAND_FONT, *colors.values())}
        assert wanted[BRAND_FONT] > 0, name
        for role, default in template.default_tokens.colors.items():
            if role not in {"background", "cta_text"}:  # these two share a default
                assert wanted[colors[role]] == template.html.count(default), (name, role)
        assert wanted[colors["heading"]] > 0, name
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


class _Text(NamedTuple):
    """An element with an inline text colour, and the background painted behind it."""

    tag: Tag
    color: str
    background: str

    @property
    def contrast(self) -> float:
        return contrast_ratio(relative_luminance(self.color), relative_luminance(self.background))


def _painted_background(tag: Tag) -> str:
    for element in (tag, *tag.parents):
        painted = _BACKGROUND_RE.search(str(element.get("style", "")))
        if painted:
            return painted.group(1).lower()
        if element.get("bgcolor"):
            return str(element["bgcolor"]).lower()
    return "#ffffff"


def _texts(html: str) -> list[_Text]:
    texts: list[_Text] = []
    for tag in BeautifulSoup(html, "html.parser").select("[style]"):
        color = _TEXT_COLOR_RE.search(str(tag["style"]))
        if color:
            texts.append(_Text(tag, color.group(1).lower(), _painted_background(tag)))
    return texts


def _rebranded(
    registry: TemplateRegistry, ds: DesignSystem
) -> Iterator[tuple[str, str, list[tuple[_Text, _Text]]]]:
    """Yield (template, stage, texts paired source to output) for every library template."""
    tokens = ScaffolderPipeline._design_pass_from_system(ds)
    names = registry.names()
    assert len(names) >= 15
    for name in names:
        template = registry.get(name)
        assert template is not None
        source = _texts(template.html)
        assembled = _assemble(registry, name, tokens, preoptimized=True)
        repaired = RepairPipeline(design_system=ds).run(assembled).html
        for stage, html in (("assembled", assembled), ("repaired", repaired)):
            output = _texts(html)
            assert len(output) == len(source), f"{name} ({stage}): coloured elements differ"
            yield name, stage, list(zip(source, output, strict=True))


def _unreadable(name: str, stage: str, pairs: list[tuple[_Text, _Text]]) -> list[str]:
    """Describe each text below 3:1, or below the template's own contrast when that is lower."""
    return [
        f"{name} ({stage}) <{after.tag.name}>: {before.color} became {after.color} "
        f"on {after.background}, {after.contrast:.2f}:1"
        for before, after in pairs
        if after.contrast < min(3.0, before.contrast)
    ]


@pytest.mark.parametrize(("background", "text"), [("#101010", "#ffffff"), ("#0b132b", "#f5f5f5")])
def test_dark_brand_keeps_heading_text_readable(
    registry: TemplateRegistry, background: str, text: str
) -> None:
    ds = DesignSystem(
        palette=BrandPalette(
            primary="#005544",
            secondary="#ffcc00",
            accent="#cc3300",
            background=background,
            text=text,
        )
    )
    failures: list[str] = []
    for name, stage, pairs in _rebranded(registry, ds):
        headings = [pair for pair in pairs if pair[0].color == "#1a1a1a"]
        assert headings, f"{name}: no heading text"
        failures += _unreadable(name, stage, headings)
    assert not failures, "\n".join(failures)


def test_brand_without_text_colors_keeps_unsubscribe_link_readable(
    registry: TemplateRegistry,
) -> None:
    ds = DesignSystem(
        palette=BrandPalette(primary="#005544", secondary="#ffcc00", accent="#cc3300")
    )
    failures: list[str] = []
    for name, stage, pairs in _rebranded(registry, ds):
        links = [
            pair
            for pair in pairs
            if pair[0].tag.name == "a"
            and "unsubscribe" in f"{pair[0].tag.get('href')} {pair[0].tag.get_text()}".lower()
        ]
        assert links, f"{name}: no unsubscribe link"
        failures += _unreadable(name, stage, links)
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize(
    ("template", "background", "palette", "colors"),
    [
        pytest.param(
            "retention_survey",
            "#ef5350",
            BrandPalette(
                primary="#ffd6e0",
                secondary="#ffef9f",
                accent="#c1fba4",
                text="#333333",
                link="#1a4fa0",
            ),
            {"cta_text": "#1a4fa0"},
            id="sweep-turns-red-button-pale",
        ),
        pytest.param(
            "announcement_company",
            "#f8f9fa",
            BrandPalette(
                primary="#4c0871",
                secondary="#a15985",
                accent="#bae604",
                background="#6ececd",
                text="#9ef4c1",
            ),
            {"heading": "#3f94f7"},
            id="brand-without-white-colours-pale-panel",
        ),
    ],
)
def test_text_is_judged_on_its_final_background(
    registry: TemplateRegistry,
    template: str,
    background: str,
    palette: BrandPalette,
    colors: dict[str, str],
) -> None:
    """The sweep and the repair repaint backgrounds that the palette replacement leaves."""
    ds = DesignSystem(palette=palette, colors=colors)
    failures: list[str] = []
    stages: set[str] = set()
    for name, stage, pairs in _rebranded(registry, ds):
        painted = [pair for pair in pairs if pair[0].background == background]
        if name == template and painted:
            stages.add(stage)
            failures += _unreadable(name, stage, painted)
    assert stages == {"assembled", "repaired"}
    assert not failures, "\n".join(failures)
