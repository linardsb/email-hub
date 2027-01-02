"""Design styles follow their text into the template (#431, CE-13).

Written from the plan (``.agents/plans/ce-13-style-follows-text.md``, Tests
T1-T10), not from the change: minimal Figma-side sections go through the real
``match_section`` and ``ComponentRenderer.render_section``, and each assertion
reads the value off the element the row names.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import lxml.html
import pytest
from lxml.html import HtmlElement

from app.design_sync.component_matcher import match_section
from app.design_sync.component_renderer import ComponentRenderer
from app.design_sync.figma.layout_analyzer import (
    ButtonElement,
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
)
from app.design_sync.frame_rules import CornerRadiusSpec
from app.design_sync.tests.regression_runner import discover_cases
from app.design_sync.tests.test_section_padding import effective_padding

_CORNERS = (
    "border-top-left-radius",
    "border-top-right-radius",
    "border-bottom-right-radius",
    "border-bottom-left-radius",
)
_BORDER_STYLES = {"none", "hidden", "solid", "dashed", "dotted", "double"}


# ── Rendering and reading ────────────────────────────────────────


def _render(section: EmailSection, slug: str) -> HtmlElement:
    match = match_section(section, 0)
    assert match.component_slug == slug, f"precondition: routed to {match.component_slug}"
    html = ComponentRenderer().render_section(match).html
    bare = re.sub(r"<!--.*?-->", "", html, flags=re.DOTALL)
    return lxml.html.fragment_fromstring(bare, create_parent="div")


def _norm(value: str) -> str:
    value = re.sub(r"\s+", " ", value.strip().lower())
    return re.sub(r"(\d)\.0(?=\D|$)", r"\1", value)


def _decls(el: HtmlElement) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in (el.get("style") or "").split(";"):
        prop, sep, value = part.partition(":")
        if sep:
            out.append((prop.strip().lower(), _norm(value)))
    return out


def _style(el: HtmlElement) -> dict[str, str]:
    """Inline declarations, the last one winning as in CSS."""
    return dict(_decls(el))


def _classes(el: HtmlElement) -> set[str]:
    return set((el.get("class") or "").split())


def _depth(el: HtmlElement) -> int:
    return sum(1 for _ in el.iterancestors())


def _cell(root: HtmlElement, content: str) -> HtmlElement | None:
    """The innermost ``<td>`` whose text contains ``content``."""
    cells = [td for td in root.iter("td") if content in td.text_content()]
    return max(cells, key=_depth) if cells else None


def _by_class(root: HtmlElement, tag: str, cls: str) -> HtmlElement | None:
    found = root.xpath(f".//{tag}[contains(concat(' ', normalize-space(@class), ' '), ' {cls} ')]")
    return found[0] if found else None


def _cta_link(root: HtmlElement) -> HtmlElement | None:
    found = root.xpath('.//a[@data-slot="cta_url"]')
    return found[0] if found else None


def _border(el: HtmlElement) -> tuple[str | None, str | None, str | None]:
    """Effective (width, style, colour) of a border, from shorthand and longhands."""
    width: str | None = None
    style: str | None = None
    colour: str | None = None
    for prop, value in _decls(el):
        if prop == "border":
            width = style = colour = None
            for token in value.split():
                if token in _BORDER_STYLES:
                    style = token
                elif token[0].isdigit():
                    width = token
                else:
                    colour = token
        elif prop == "border-width":
            width = value
        elif prop == "border-style":
            style = value
        elif prop == "border-color":
            colour = value
    return width, style, colour


def _typography(el: HtmlElement | None) -> tuple[str | None, str | None, str | None]:
    if el is None:
        return None, None, None
    style = _style(el)
    return style.get("font-size"), style.get("font-weight"), style.get("color")


# ── Figma-side sections ─────────────────────────────────────────


def _text(
    node_id: str, content: str, size: int, weight: int, colour: str, *, heading: bool = False
) -> TextBlock:
    return TextBlock(
        node_id,
        content,
        font_size=size,
        is_heading=heading,
        font_weight=weight,
        text_color=colour,
    )


_NAME = _text("t-name", "Design Summit", 30, 800, "#112233", heading=True)
_DATE = _text("t-date", "June 12", 17, 600, "#445566")
_LOCATION = _text("t-loc", "Venue: Riga Hall", 13, 300, "#778899")
_EXTRA_A = _text("t-extra-a", "Talks and workshops all day.", 19, 500, "#aabbcc")
_EXTRA_B = _text("t-extra-b", "Bring your own laptop.", 11, 200, "#ddeeff")


def _event_card(
    *extras: TextBlock,
    buttons: list[ButtonElement] | None = None,
    container_bg: str | None = None,
    inner_bg: str | None = None,
) -> EmailSection:
    return EmailSection(
        EmailSectionType.CONTENT,
        "s-event",
        "Event",
        texts=[_NAME, _DATE, _LOCATION, *extras],
        buttons=buttons or [],
        container_bg=container_bg,
        inner_bg=inner_bg,
    )


_BODY = _text("t-body", "The task: test the limit.", 20, 600, "#f9f9f9")


def _col_icon() -> EmailSection:
    """Case 9's col-icon: body text in a heading slot, on a dark band, 22px padding."""
    return EmailSection(
        EmailSectionType.CONTENT,
        "s-icon",
        "Icon",
        texts=[_BODY],
        images=[ImagePlaceholder("i-icon", "Icon", width=40, height=40)],
        container_bg="#2B2B2B",
        padding_top=22,
        padding_right=22,
        padding_bottom=22,
        padding_left=22,
    )


def _cta_section(*buttons: ButtonElement) -> EmailSection:
    return EmailSection(EmailSectionType.CTA, "s-cta", "CTA", buttons=list(buttons))


_UNEQUAL = CornerRadiusSpec(scalar=None, per_corner=(0.0, 12.0, 12.0, 0.0))
_UNEQUAL_CSS = dict(zip(_CORNERS, ("0px", "12px", "12px", "0px"), strict=True))


# ── T1-T4: text styles land on the cell holding the text ────────


@pytest.mark.parametrize("text", [_NAME, _DATE, _LOCATION, _EXTRA_A], ids=lambda t: t.node_id)
def test_event_card_texts_carry_their_own_styles(text: TextBlock) -> None:
    """T1: name, date, location and one more text, each on its own cell."""
    root = _render(_event_card(_EXTRA_A), "event-card")
    wanted = (f"{text.font_size}px", str(text.font_weight), (text.text_color or "").lower())
    got = _typography(_cell(root, text.content))
    assert got == wanted, f"{text.node_id} cell has {got}, wants {wanted}"


def test_event_card_two_extra_texts_get_a_cell_each() -> None:
    """T2: two leftover texts render as two styled ``dark-text`` cells."""
    root = _render(_event_card(_EXTRA_A, _EXTRA_B), "event-card")
    cell_a, cell_b = _cell(root, _EXTRA_A.content), _cell(root, _EXTRA_B.content)
    assert cell_a is not None and cell_b is not None
    assert cell_a is not cell_b, "both extra texts share one cell"
    for text, cell in ((_EXTRA_A, cell_a), (_EXTRA_B, cell_b)):
        assert cell.get("data-node-id") == text.node_id, f"{text.node_id} cell has no node id"
        assert "dark-text" in _classes(cell), f"{text.node_id} cell lacks dark-text"
        wanted = (f"{text.font_size}px", str(text.font_weight), (text.text_color or "").lower())
        assert _typography(cell) == wanted, f"{text.node_id} cell has {_typography(cell)}"


def test_event_card_surface_follows_band_then_card_fill() -> None:
    """T3: no card fill paints the card in the band colour; a card fill wins over it."""
    root = _render(_event_card(container_bg="#AA1733"), "event-card")
    card = _by_class(root, "table", "_inner")
    assert card is not None
    found = _style(card).get("background-color")
    assert found == "#aa1733", f"card on the band is {found}, wants the band #aa1733"

    # Guard (passes on the old code too): the card's own fill still wins.
    root = _render(_event_card(container_bg="#AA1733", inner_bg="#F7F0E4"), "event-card")
    card = _by_class(root, "table", "_inner")
    assert card is not None
    found = _style(card).get("background-color")
    assert found == "#f7f0e4", f"card with a fill is {found}, wants #f7f0e4"


def test_col_icon_text_band_and_padding() -> None:
    """T4: text style on the heading_1 cell, band colour and padding on the outer table."""
    root = _render(_col_icon(), "col-icon")
    cell = _cell(root, _BODY.content)
    assert cell is not None and cell.get("data-slot") == "heading_1"
    got = _typography(cell)
    assert got == ("20px", "600", "#f9f9f9"), f"heading_1 cell has {got}"

    outer = next(root.iter("table"))
    found = (_style(outer).get("background-color"), (outer.get("bgcolor") or "").lower())
    assert found == ("#2b2b2b", "#2b2b2b"), f"outer table (style, bgcolor) is {found}"
    outer_cells = outer.xpath("./tr/td | ./tbody/tr/td")
    assert outer_cells, "outer table has no cell"
    # Contract changed: section padding placed by structure, not first cell; the
    # one-row one-cell root takes every side (effective values, not the string).
    padding = effective_padding(outer_cells[0].get("style") or "")
    assert padding == (22.0, 22.0, 22.0, 22.0), f"outer cell padding is {padding}"


# ── T5-T8: button borders and corners ───────────────────────────


def test_cta_button_corners_on_the_button_table() -> None:
    """T5: corners 0/12/12/0 on the ``cta-btn`` table, none on the link."""
    button = ButtonElement(
        "b-1", "Shop", fill_color="#FFBAF3", border_radius=0.0, corner_radius_spec=_UNEQUAL
    )
    root = _render(_cta_section(button), "cta-button")
    table, link = _by_class(root, "table", "cta-btn"), _cta_link(root)
    assert table is not None and link is not None
    corners = {p: _style(table).get(p) for p in _CORNERS}
    assert corners == _UNEQUAL_CSS, f"cta-btn table corners are {corners}"

    # Guard (passes on the old code too): the link carries no corner.
    on_link = {p for p in _CORNERS if p in _style(link)}
    assert not on_link, f"link carries {on_link}"


_STROKE = ButtonElement(
    "b-1", "Shop", url="https://shop.test/", stroke_color="#FE5219", stroke_weight=2.0
)
_ARTICLE = EmailSection(
    EmailSectionType.CONTENT,
    "s-article",
    "Article",
    texts=[
        _text("t-h", "Hot trip, cool gear.", 36, 700, "#111111", heading=True),
        _text("t-b", "Gear up for the season ahead.", 16, 400, "#222222"),
    ],
    images=[ImagePlaceholder("i-photo", "Photo", width=280, height=200)],
    buttons=[_STROKE],
)


@pytest.mark.parametrize(
    ("slug", "section"),
    [("article-card", _ARTICLE), ("event-card", _event_card(buttons=[_STROKE]))],
    ids=["article-card", "event-card"],
)
def test_stroke_lands_on_the_link(slug: str, section: EmailSection) -> None:
    """T6: article-card and event-card links get a solid 2px border in the stroke colour."""
    link = _cta_link(_render(section, slug))
    assert link is not None
    border = _border(link)
    assert border == ("2px", "solid", "#fe5219"), f"{slug} link border is {border}"


def test_stroke_colour_alone_is_one_pixel_and_weight_alone_is_nothing() -> None:
    """T7: a colour without a weight gives 1px; a weight without a colour gives no border."""
    colour_only = ButtonElement("b-1", "Shop", fill_color="#0066CC", stroke_color="#F7F0E4")
    table = _by_class(_render(_cta_section(colour_only), "cta-button"), "table", "cta-btn")
    assert table is not None
    border = _border(table)
    assert border == ("1px", "solid", "#f7f0e4"), f"colour-only border is {border}"

    # Guard (passes on the old code too): a weight alone draws no border.
    weight_only = ButtonElement("b-1", "Shop", fill_color="#0066CC", stroke_weight=2.0)
    table = _by_class(_render(_cta_section(weight_only), "cta-button"), "table", "cta-btn")
    assert table is not None
    border = _border(table)
    assert border == (None, None, None), f"weight-only border is {border}"


def test_cta_pair_corners_on_the_primary_table_only() -> None:
    """T8: the primary's unequal corners reach its table and nothing else."""
    primary = ButtonElement(
        "b-p", "Primary", fill_color="#FFBAF3", border_radius=0.0, corner_radius_spec=_UNEQUAL
    )
    secondary = ButtonElement("b-s", "Secondary", border_radius=25.0)
    root = _render(_cta_section(primary, secondary), "cta-pair")
    first, second = (
        _by_class(root, "table", "cta-primary"),
        _by_class(root, "table", "cta-secondary"),
    )
    assert first is not None and second is not None
    corners = {p: _style(first).get(p) for p in _CORNERS}
    assert corners == _UNEQUAL_CSS, f"primary table corners are {corners}"

    # Guard (passes on the old code too): no corner reaches the secondary or a link.
    for el in (second, *root.iter("a")):
        on_el = {p for p in _CORNERS if p in _style(el)}
        assert not on_el, f"{el.get('class')} carries {on_el}"


# ── T9: census over every committed case ────────────────────────


def _census_script() -> Any:
    path = Path(__file__).resolve().parents[3] / "scripts" / "style_override_census.py"
    spec = importlib.util.spec_from_file_location("style_override_census", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the module defines dataclasses
    spec.loader.exec_module(module)
    return module


def _builder(row: Any, census: Any) -> str:
    """The matcher builder that wrote the lost row's HTML (census doc section 5, G6-G8).

    The census attributes a row to a template and a target, not a builder; this
    maps the three groups the doc places in matcher-built HTML. Anything else
    keeps its ``template target property`` so a failure names it.
    """
    slug, target, prop = row.slug, census._target(row), row.override.css_property
    if target == "_image_*" and prop in census.CORNERS:
        if slug.startswith("column-layout-"):
            return "_column_image_row"
        if slug == "td":
            return "_card_image_row"
    if (slug, target, prop) == ("td", "_body", "line-height"):
        return "_card_text_row"
    return f"{slug} {target} {prop}"


def test_census_loses_only_matcher_built_rows() -> None:
    """T9: the lost rows are the 23 in HTML the matcher builds, plus one outside it.

    The one outside matcher-built HTML is case 6's 0px section bottom on ``2833:1445``
    (``text-block _cell padding-bottom``): the matcher emits it, and on a section with
    several rows it is left unapplied by Linards's decision, so the "Peek at" button
    row keeps ``main``'s 24px. 24 in all.
    """
    census = _census_script()
    lost: Counter[str] = Counter()
    for path in discover_cases():
        recorded, _ = census.census_case(path.name)
        lost.update(_builder(r, census) for r in recorded.rows if r.status in census.LOST)
    wanted = {
        "text-block _cell padding-bottom": 1,
        "_column_image_row": 16,
        "_card_image_row": 6,
        "_card_text_row": 1,
    }
    assert dict(lost) == wanted, f"lost rows {sum(lost.values())}: {dict(lost)}"


# ── T10: col-icon has one copy, visible on phones ───────────────


def test_col_icon_has_no_hidden_mobile_copy() -> None:
    """T10: no ``show`` block; the tables holding the text carry ``wf``, never ``hide``."""
    root = _render(_col_icon(), "col-icon")
    shows = [el.tag for el in root.iter() if "show" in _classes(el)]
    assert not shows, f"hidden mobile copy still rendered: {shows}"
    resptab = [el.tag for el in root.iter() if "resptab" in _classes(el)]
    assert not resptab, f"resptab still on {resptab}"

    cell = _cell(root, _BODY.content)
    assert cell is not None
    tables = list(cell.iterancestors("table"))[:-1]  # all but the outermost
    assert tables, "text sits in no content table"
    for table in tables:
        classes = _classes(table)
        assert "wf" in classes and "hide" not in classes, f"content table class is {classes}"


# ── T11: a padded col-icon fits its container ───────────────────


def _px(value: str | None) -> int | None:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:px)?", (value or "").strip())
    return round(float(m.group(1))) if m else None


def _fixed_width(el: HtmlElement) -> int:
    """A ``width="N"`` attribute or ``width:Npx`` style; 0 for fluid or none."""
    return max(_px(el.get("width")) or 0, _px(_style(el).get("width")) or 0)


def _side_padding(el: HtmlElement) -> int:
    left = right = 0
    for prop, value in _decls(el):
        if prop == "padding":
            parts = [_px(p) or 0 for p in value.split()]
            if parts:
                right = parts[1] if len(parts) > 1 else parts[0]
                left = parts[3] if len(parts) > 3 else right
        elif prop == "padding-left":
            left = _px(value) or 0
        elif prop == "padding-right":
            right = _px(value) or 0
    return left + right


def _min_width(el: HtmlElement) -> int:
    """The narrowest width a table or cell can take: its fixed widths, summed
    across each row's cells, plus a cell's side padding. Images are left out.
    """
    if el.tag == "table":
        rows = el.xpath("./tr | ./tbody/tr | ./thead/tr")
        content = max(
            (sum(_min_width(c) for c in row.xpath("./td | ./th")) for row in rows), default=0
        )
    else:
        nested = [t for t in el.iter("table") if next(t.iterancestors("td", "th"), None) is el]
        content = max((_min_width(t) for t in nested), default=0) + _side_padding(el)
    return max(_fixed_width(el), content)


def test_padded_col_icon_fits_its_container() -> None:
    """T11: the section's padding plus its fixed-width content fit the container.

    Case 9's col-icon sits in a 552px band cell (24px sides in a 600px
    container) with 22px padding: 552 - 2 * 22 = 508 < the seed's 520px
    content, so the email scrolls sideways at 600px. ``.wf`` only applies
    under 600px, so at 600px the fixed widths hold.
    """
    width = 552
    section = EmailSection(
        EmailSectionType.CONTENT,
        "s-icon",
        "Icon",
        texts=[_text("t-one", "Fast setup.", 16, 600, "#f9f9f9")],
        images=[ImagePlaceholder("i-icon", "Icon", width=40, height=40)],
        container_bg="#2B2B2B",
        padding_top=22,
        padding_right=22,
        padding_bottom=22,
        padding_left=22,
    )
    match = match_section(section, 0, container_width=width)
    assert match.component_slug == "col-icon", f"precondition: routed to {match.component_slug}"
    html = ComponentRenderer(container_width=width).render_section(match).html
    bare = re.sub(r"<!--.*?-->", "", html, flags=re.DOTALL)
    outer = next(lxml.html.fragment_fromstring(bare, create_parent="div").iter("table"))
    needed = _min_width(outer)
    assert needed <= width, f"col-icon needs {needed}px in a {width}px container"
