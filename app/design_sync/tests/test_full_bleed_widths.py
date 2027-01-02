# pyright: reportPrivateUsage=false
"""Full-bleed seed widths fit the box their section is placed in.

Some seeds hardcode a visible 600/640px table. In a band row the cell's side
padding makes the box narrower than that, so the email scrolls sideways; in a
wider container a 600px cap leaves the section short. Tests render the real
seeds through the public ``render_section`` / ``render_repeating_group`` paths.
"""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from app.design_sync.component_matcher import (
    ComponentMatch,
    SlotFill,
    _build_token_overrides,
    match_section,
)
from app.design_sync.component_renderer import _OUTLOOK_ONLY_BLOCK_RE, ComponentRenderer
from app.design_sync.converter_service import DesignConverterService
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import (
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
)
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedTokens,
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


def test_fluid_table_cap_follows_the_container() -> None:
    html = ComponentRenderer(container_width=700).render_section(_match("full-width-image")).html
    assert "max-width: 700px" in _visible_tables(html)[0]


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


# ── Widths the design sets, at container 640 ──


def test_design_card_keeps_its_width_as_the_cap() -> None:
    # 100% fits a padded band row; the cap and align keep 20px margins without one.
    section = EmailSection(
        section_type=EmailSectionType.CONTENT,
        node_id="card",
        node_name="mj-section",
        width=640,
        texts=[TextBlock("t", "Member 1234")],
        images=[ImagePlaceholder(f"i{w}", "logo", width=w, height=100) for w in (600, 560)],
        is_physical_card_surface=True,
        inner_bg="#FFFFFF",
    )
    match = match_section(section, 0, container_width=640)
    assert match.component_slug == "td"
    html = ComponentRenderer(container_width=640).render_section(match).html
    card = _visible_tables(html)[1]
    assert 'width="600" align="center"' in card
    assert "width:100%;max-width:600px;" in card
    assert "width:100%;max-width:560px;height:auto;" in html


def test_design_width_on_a_seed_card_is_the_cap() -> None:
    section = EmailSection(
        section_type=EmailSectionType.CONTENT,
        node_id="card",
        node_name="mj-section",
        width=640,
        inner_card_fixed_width=600,
    )
    match = replace(_match("article-card"), token_overrides=_build_token_overrides(section))
    html = ComponentRenderer(container_width=640).render_section(match).html
    card = next(tag for tag in _visible_tables(html) if "_inner" in tag)
    assert 'width="600"' in card
    assert "width:100%;max-width:600px;" in card


def _convert_stack(images: list[tuple[int, int, int]], padding: int = 0, email: int = 640) -> str:
    """Convert an email that stacks ``(x, width, height)`` images, then a text."""

    def frame(node_id: str, name: str, children: list[DesignNode], pad: int = 0) -> DesignNode:
        return DesignNode(
            id=node_id,
            name=name,
            type=DesignNodeType.FRAME,
            children=children,
            width=email,
            height=600,
            x=0,
            y=0,
            layout_mode="VERTICAL" if pad else None,
            padding_top=0 if pad else None,
            padding_bottom=0 if pad else None,
            padding_left=pad or None,
            padding_right=pad or None,
        )

    nodes = [
        DesignNode(
            id=f"img_{i}",
            name="mj-image",
            type=DesignNodeType.IMAGE,
            x=x,
            y=sum(img[2] for img in images[:i]),
            width=width,
            height=height,
            image_ref="ref",
        )
        for i, (x, width, height) in enumerate(images)
    ]
    column = frame("col", "mj-column", nodes)
    wrapper = frame("wrap", "mj-wrapper", [frame("sec", "mj-section", [column])], padding)
    copy = DesignNode(
        id="copy",
        name="mj-text",
        type=DesignNodeType.TEXT,
        width=email,
        height=40,
        text_content="Copy",
    )
    sections = [wrapper, replace(frame("body", "mj-wrapper", [copy]), y=600)]
    page = DesignNode("page", "Page", DesignNodeType.PAGE, [frame("root", "Email", sections)])
    structure = DesignFileStructure(file_name="stack", pages=[page])
    document = EmailDesignDocument.from_legacy(structure, ExtractedTokens())
    return DesignConverterService().convert_document(document).html


def _stack_table(html: str) -> str:
    """The stack's own table, from its start tag to its end."""
    visible = _OUTLOOK_ONLY_BLOCK_RE.sub("", html)
    first_image = visible.index("<img")
    return visible[
        visible.rindex("<table", 0, first_image) : visible.index("</table>", first_image)
    ]


@pytest.mark.parametrize(
    ("images", "padding"),
    [
        pytest.param([(20, 600, 300)] * 2, 0, id="centred-600"),
        pytest.param([(40, 560, 300)] * 2, 0, id="centred-560"),
        pytest.param([(24, 135, 40)] * 2, 0, id="left-badges"),
        pytest.param([(24, 135, 40)] * 2, 24, id="left-badges-padded"),
        pytest.param([(32, 64, 64), (32, 576, 300)], 32, id="padded-icon-first"),
    ],
)
def test_images_that_do_not_fill_their_section_keep_the_600_box(
    images: list[tuple[int, int, int]], padding: int
) -> None:
    # The converter does not know where they were drawn, so it must not move them.
    table = _stack_table(_convert_stack(images, padding))
    assert "max-width: 600px; margin: 0 auto;" in table
    assert "margin:0 auto" not in table


@pytest.mark.parametrize(
    ("padding", "first_height"),
    [
        pytest.param(32, 300, id="576"),
        pytest.param(32, 60, id="576-smaller-first"),
        pytest.param(68, 300, id="504"),
    ],
)
def test_padded_images_that_fill_their_section_share_its_padding(
    padding: int, first_height: int
) -> None:
    width = 640 - 2 * padding
    table = _stack_table(
        _convert_stack([(padding, width, first_height), (padding, width, 300)], padding)
    )
    assert "max-width: 640px" in table
    cells = re.findall(r"<td\b[^>]*>", table)
    assert [f"{padding}px" in cell for cell in cells] == [True, True]


def test_images_under_the_pin_stay_where_they_are_in_a_600_email() -> None:
    # Contract changed: section padding placed by structure, not first cell; the
    # section's 48px sides now sit on every row of the root, filled box or not.
    # The images still stay where they were: a 504px image in the 600 - 2x48 = 504
    # box sits at x = 48, as it did centred in the unpadded 600 row ((600-504)/2 = 48).
    table = _stack_table(_convert_stack([(48, 504, 300)] * 2, 48, email=600))
    assert "max-width: 600px; margin: 0 auto;" in table  # the centred 600 box is kept
    cells = re.findall(r"<td\b[^>]*>", table)
    assert ["48px" in cell for cell in cells] == [True, True]
