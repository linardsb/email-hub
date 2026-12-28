# pyright: reportPrivateUsage=false
"""Full-bleed seed widths fit the box their section is placed in.

Some seeds hardcode a visible 600/640px table. In a band row the cell's side
padding makes the box narrower than that, so the email scrolls sideways; in a
wider container a 600px cap leaves the section short. Tests render the real
seeds through the public ``render_section`` / ``render_repeating_group`` paths.
"""

from __future__ import annotations

import re

import pytest

from app.design_sync.component_matcher import ComponentMatch, SlotFill, match_section
from app.design_sync.component_renderer import _OUTLOOK_ONLY_BLOCK_RE, ComponentRenderer
from app.design_sync.figma.layout_analyzer import (
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
)
from app.design_sync.sibling_detector import RepeatingGroup

# ``width`` as an attribute or a style; the lookbehind leaves ``max-width`` out.
_FIXED_FULL_BLEED_RE = re.compile(r'(?<![\w-])width(?:="|:\s*)(?:600|640)(?!\d)')


def _match(slug: str, idx: int = 0, fills: list[SlotFill] | None = None) -> ComponentMatch:
    section = EmailSection(
        section_type=EmailSectionType.CONTENT, node_id=f"sec_{idx}", node_name=f"Section {idx}"
    )
    return ComponentMatch(
        section_idx=idx,
        section=section,
        component_slug=slug,
        slot_fills=fills or [],
        token_overrides=[],
    )


def _visible_tables(html: str) -> list[str]:
    """``<table>`` start tags a non-Outlook client sees."""
    return re.findall(r"<table\b[^>]*>", _OUTLOOK_ONLY_BLOCK_RE.sub("", html))


def test_band_members_fit_the_padded_row() -> None:
    matches = [_match("col-icon", 0), _match("col-icon", 1)]
    group = RepeatingGroup(sections=[m.section for m in matches])
    html = ComponentRenderer(container_width=640).render_repeating_group(group, matches).html
    # Pre-condition: 24px each side, so a member's box is 592px, not 640px.
    assert 'style="padding:20px 24px 0"' in html
    assert 'style="padding:16px 24px 0"' in html

    assert [t for t in _visible_tables(html) if _FIXED_FULL_BLEED_RE.search(t)] == []
    members = html.split("<!-- section:")[1:]
    assert len(members) == 2
    for member in members:
        assert 'width="100%"' in _visible_tables(member)[0]


@pytest.mark.parametrize("container", [640, 700])
def test_fluid_table_cap_follows_the_container(container: int) -> None:
    renderer = ComponentRenderer(container_width=container)
    html = renderer.render_section(_match("full-width-image")).html
    ghost = "".join(_OUTLOOK_ONLY_BLOCK_RE.findall(html))
    assert f'width="{container}"' in ghost
    assert f"max-width: {container}px" in _visible_tables(html)[0]


def test_fixed_table_is_fluid_in_a_600_container() -> None:
    html = ComponentRenderer(container_width=600).render_section(_match("col-icon")).html
    assert 'width="100%"' in _visible_tables(html)[0]


def test_image_keeps_its_design_width() -> None:
    # 640 is a full-bleed literal, so a pass that also rewrote <img> would give 700.
    fill = SlotFill("image_url", "/img/a.png", slot_type="image", attr_overrides={"width": "640"})
    renderer = ComponentRenderer(container_width=700)
    html = renderer.render_section(_match("full-width-image", fills=[fill])).html
    img = re.search(r"<img\b[^>]*>", html)
    assert img is not None
    assert "max-width: 640px" in img.group(0)


def test_stacked_image_is_capped_at_its_design_width() -> None:
    section = EmailSection(
        section_type=EmailSectionType.HERO,
        node_id="sec_0",
        node_name="Stacked banners",
        images=[
            ImagePlaceholder("img_1", "Banner 1", width=640, height=320),
            ImagePlaceholder("img_2", "Banner 2", width=640, height=300),
            ImagePlaceholder("img_3", "Banner 3", width=560, height=280),
        ],
    )
    match = match_section(section, 0, container_width=640)
    assert match.component_slug == "full-width-image"
    html = ComponentRenderer(container_width=640).render_section(match).html
    caps = [re.findall(r"max-width:\s*(\d+)px", img) for img in re.findall(r"<img\b[^>]*>", html)]
    assert caps == [["640"], ["640"], ["560"]]
