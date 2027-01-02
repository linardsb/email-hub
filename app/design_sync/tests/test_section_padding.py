"""Section padding is placed by the section's structure, not on the first cell.

A section's design padding (``EmailSection.padding_*``) used to land on the FIRST
cell of the template that carried a ``padding:`` (or the first styled ``<td>``).
In ``column-layout-3`` that is ``col_1`` only, so the first column sat lower; in a
text-block with an eyebrow, the heading took four-side padding and the eyebrow none.

The contract pinned here. The section root is the first visible ``<table>`` of the
rendered section (outside ``<!--[if mso]>`` blocks), its direct ``<tr>`` rows and
each row's direct ``<td>`` cells:

- one row, one cell (column seeds): every given side sits on that cell; the column
  cells keep ``padding: 0``; the ghost widths shrink by the side padding;
- several rows: top on the first row, bottom on the last row, left on each row's
  first cell, right on each row's last cell; a given side replaces the cell's own
  value, a missing side (``None``) keeps it; one exception: a bottom of 0 is not
  applied, so the last row keeps its own bottom (case 6, Linards's decision);
- text-block gaps between rows come from ``EmailSection.content_rows``, falling back
  to today's values without them.

Every assertion reads EFFECTIVE padding (shorthand expanded, later longhands
applied), never the CSS string, so the tests do not depend on how the fix writes it.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, Tag

from app.design_sync.component_matcher import (
    ComponentMatch,
    SlotFill,
    TokenOverride,
    match_section,
)
from app.design_sync.component_renderer import ComponentRenderer
from app.design_sync.figma.layout_analyzer import (
    ButtonElement,
    ColumnGroup,
    ColumnLayout,
    ContentRow,
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
)
from app.design_sync.tests.regression_runner import run_case_conversion

Padding = tuple[float, float, float, float]  # top, right, bottom, left

_SIDES = ("top", "right", "bottom", "left")
_LENGTH_RE = re.compile(r"^(-?\d+(?:\.\d+)?)(px)?$")
_GHOST_TD_RE = re.compile(r'<td width="(\d+)" valign="top">')
_COLUMN_DIV_RE = re.compile(r'<div class="column"[^>]*max-width:\s*(\d+)px')
_GHOST_TABLE_RE = re.compile(r'<table role="presentation" width="(\d+)" align="center"')

_BUTTON_LABEL = "Shop now"


# ── helpers ──


def _length_px(value: str) -> float:
    """A CSS length in px: ``0``, ``0px`` or ``Npx``. Anything else is a test error."""
    m = _LENGTH_RE.match(value.strip())
    if m is None or (m.group(2) is None and float(m.group(1)) != 0):
        raise AssertionError(f"unsupported padding length {value!r}")
    return float(m.group(1))


def effective_padding(style: str) -> Padding:
    """A style's effective (top, right, bottom, left) padding in px.

    Declarations apply in order, as in CSS: the ``padding`` shorthand (1-4 values)
    sets all four sides, a ``padding-<side>`` longhand sets one, the later wins.
    No padding declared means 0 on every side.
    """
    sides: dict[str, float] = dict.fromkeys(_SIDES, 0.0)
    for decl in style.split(";"):
        if ":" not in decl:
            continue
        prop, _, value = decl.partition(":")
        prop = prop.strip().lower()
        if prop == "padding":
            parts = [_length_px(v) for v in value.split()]
            if not 1 <= len(parts) <= 4:
                raise AssertionError(f"bad padding shorthand {value!r}")
            top = parts[0]
            right = parts[1] if len(parts) > 1 else top
            bottom = parts[2] if len(parts) > 2 else top
            left = parts[3] if len(parts) > 3 else right
            sides.update(top=top, right=right, bottom=bottom, left=left)
        elif prop.startswith("padding-") and prop[len("padding-") :] in sides:
            sides[prop[len("padding-") :]] = _length_px(value)
    return (sides["top"], sides["right"], sides["bottom"], sides["left"])


def cell_padding(cell: Tag) -> Padding:
    """Effective padding of one ``<td>``."""
    style = cell.get("style", "")
    assert isinstance(style, str)
    return effective_padding(style)


def section_root(html_str: str) -> Tag:
    """The first visible ``<table>`` (``html.parser`` keeps MSO blocks as comments)."""
    root = BeautifulSoup(html_str, "html.parser").find("table")
    assert isinstance(root, Tag), "rendered section has no visible <table>"
    return root


def root_rows(root: Tag) -> list[list[Tag]]:
    """The root table's direct rows, each as its list of direct ``<td>`` cells."""
    rows = list(root.find_all("tr", recursive=False))
    for body in root.find_all("tbody", recursive=False):
        rows.extend(body.find_all("tr", recursive=False))
    return [list(tr.find_all("td", recursive=False)) for tr in rows]


def slot_cell(html_str: str, slot: str) -> Tag:
    """The single ``<td data-slot=...>`` in the visible HTML."""
    cells = BeautifulSoup(html_str, "html.parser").find_all("td", attrs={"data-slot": slot})
    assert len(cells) == 1, f"expected one data-slot={slot!r} cell, found {len(cells)}"
    cell = cells[0]
    assert isinstance(cell, Tag)
    return cell


def _render(section: EmailSection, slug: str) -> str:
    renderer = ComponentRenderer(container_width=600)
    renderer.load()
    match = match_section(section, 0)
    assert match.component_slug == slug, match.component_slug  # precondition
    return renderer.render_section(match).html


def _ghost_widths(html_str: str) -> tuple[list[int], list[int], list[int]]:
    """(ghost td widths, column div max-widths, ghost table widths)."""
    return (
        [int(w) for w in _GHOST_TD_RE.findall(html_str)],
        [int(w) for w in _COLUMN_DIV_RE.findall(html_str)],
        [int(w) for w in _GHOST_TABLE_RE.findall(html_str)],
    )


def _assert_column_budget(html_str: str, total: int) -> None:
    tds, divs, tables = _ghost_widths(html_str)
    assert len(tds) == 3 and len(divs) == 3, (tds, divs)
    assert tds == divs, f"ghost td widths {tds} and div max-widths {divs} diverge"
    assert sum(tds) == total, f"ghost td widths {tds} sum to {sum(tds)}, expected {total}"
    assert sum(divs) == total, f"div max-widths {divs} sum to {sum(divs)}, expected {total}"
    assert tables == [total], f"ghost table width {tables}, expected [{total}]"


# ── builders ──


def _column_section(
    *,
    padding: tuple[float | None, float | None, float | None, float | None],
    inner_bg: str | None = None,
) -> EmailSection:
    """Three columns of one text each (column-layout-3); ``column_idx`` is 1-based."""
    groups = [
        ColumnGroup(
            column_idx=i,
            node_id=f"col{i}",
            node_name=f"Column {i}",
            texts=[TextBlock(node_id=f"col{i}_t", content=f"Column {i} text", font_size=16.0)],
            width=200.0,
        )
        for i in (1, 2, 3)
    ]
    top, right, bottom, left = padding
    return EmailSection(
        section_type=EmailSectionType.CONTENT,
        node_id="cols",
        node_name="Columns",
        width=600.0,
        column_layout=ColumnLayout.THREE_COLUMN,
        column_count=3,
        column_groups=groups,
        texts=[t for g in groups for t in g.texts],
        padding_top=top,
        padding_right=right,
        padding_bottom=bottom,
        padding_left=left,
        inner_bg=inner_bg,
    )


_EYEBROW = TextBlock(node_id="eb", content="NEW IN", font_size=12.0, line_height=16.0)
_HEADING = TextBlock(
    node_id="hd", content="The big heading", font_size=28.0, is_heading=True, line_height=34.0
)
_BODY = TextBlock(node_id="bd", content="Body copy for the section.", font_size=16.0)
_BUTTON = ButtonElement(
    node_id="bt", text=_BUTTON_LABEL, width=160.0, height=44.0, fill_color="#000000"
)
# Design gaps: eyebrow→heading 24-0-16 = 8, heading→body 82-24-34 = 24,
# body→button 170-82-48 = 40 (lower.y - upper.y - upper.height).
_ROWS = (
    ContentRow(("eb",), 0.0, 16.0),
    ContentRow(("hd",), 24.0, 34.0),
    ContentRow(("bd",), 82.0, 48.0),
    ContentRow(("bt",), 170.0, 44.0),
)


def _text_section(
    *,
    padding: tuple[float | None, float | None, float | None, float | None],
    rows: tuple[ContentRow, ...] = _ROWS,
) -> EmailSection:
    """Eyebrow above a heading, one body text, one button under everything."""
    top, right, bottom, left = padding
    return EmailSection(
        section_type=EmailSectionType.CONTENT,
        node_id="txt",
        node_name="Text",
        width=600.0,
        texts=[_EYEBROW, _HEADING, _BODY],
        buttons=[_BUTTON],
        content_rows=rows,
        padding_top=top,
        padding_right=right,
        padding_bottom=bottom,
        padding_left=left,
    )


class _TextCells:
    """The text-block root's four rows, found by what they hold."""

    def __init__(self, html_str: str) -> None:
        rows = root_rows(section_root(html_str))
        assert all(len(r) == 1 for r in rows), [len(r) for r in rows]
        cells = [r[0] for r in rows]
        self.rows = cells

        def _one(pred_name: str, found: list[Tag]) -> Tag:
            assert len(found) == 1, f"expected one {pred_name} row, found {len(found)}"
            return found[0]

        self.eyebrow = _one("eyebrow", [c for c in cells if c.get("data-node-id") == "eb"])
        self.heading = _one("heading", [c for c in cells if c.get("data-slot") == "heading"])
        self.body = _one("body", [c for c in cells if c.get("data-slot") == "body"])
        self.cta = _one(
            "CTA",
            [
                c
                for c in cells
                if any(a.get_text(strip=True) == _BUTTON_LABEL for a in c.find_all("a"))
            ],
        )
        # The button is the composite CTA row, not a row inside the body.
        assert not self.body.find_all("a"), "button rendered inside the body cell"
        assert cells == [self.eyebrow, self.heading, self.body, self.cta], "row order"


def _html_for_text(
    padding: tuple[float | None, float | None, float | None, float | None],
    rows: tuple[ContentRow, ...] = _ROWS,
) -> str:
    return _render(_text_section(padding=padding, rows=rows), "text-block")


def _stacked_images_section(
    *, left: float, right: float, top: float | None, bottom: float | None
) -> EmailSection:
    """Three images as wide as the container: they fill the section box."""
    return EmailSection(
        section_type=EmailSectionType.HERO,  # CONTENT with 3 images → image-gallery
        node_id="imgs",
        node_name="Images",
        width=600.0,
        images=[
            ImagePlaceholder(node_id=f"im{i}", node_name=f"Banner {i}", width=600.0, height=300.0)
            for i in range(3)
        ],
        padding_top=top,
        padding_right=right,
        padding_bottom=bottom,
        padding_left=left,
    )


# ── T1: column row ──


class TestColumnRowPadding:
    def test_full_padding_sits_on_root_cell_and_shrinks_ghosts(self) -> None:
        html_str = _render(_column_section(padding=(24.0, 16.0, 24.0, 16.0)), "column-layout-3")
        rows = root_rows(section_root(html_str))
        assert len(rows) == 1 and len(rows[0]) == 1, "column root is one row, one cell"
        root_cell = rows[0][0]
        assert "col3-bg" in str(root_cell.get("class")), root_cell.get("class")
        assert cell_padding(root_cell) == (24.0, 16.0, 24.0, 16.0)
        for n in (1, 2, 3):
            assert cell_padding(slot_cell(html_str, f"col_{n}")) == (0.0, 0.0, 0.0, 0.0), n
        # 600 - 16 - 16 = 568
        _assert_column_budget(html_str, 568)

    def test_partial_padding_top_and_left(self) -> None:
        html_str = _render(_column_section(padding=(24.0, None, None, 16.0)), "column-layout-3")
        (row,) = root_rows(section_root(html_str))
        (root_cell,) = row
        assert "col3-bg" in str(root_cell.get("class")), root_cell.get("class")
        # Right and bottom not given: the seed's col3-bg has no padding, so they stay 0.
        assert cell_padding(root_cell) == (24.0, 0.0, 0.0, 16.0)
        for n in (1, 2, 3):
            assert cell_padding(slot_cell(html_str, f"col_{n}")) == (0.0, 0.0, 0.0, 0.0), n
        # 600 - 16 (left only) = 584
        _assert_column_budget(html_str, 584)


# ── T2: text-block with an eyebrow, design gaps from content_rows ──


class TestTextBlockEyebrowPadding:
    def test_full_padding_by_structure_and_design_gaps(self) -> None:
        cells = _TextCells(_html_for_text((40.0, 48.0, 40.0, 48.0)))
        # First row: section top + sides, bottom = design gap eyebrow→heading.
        assert cell_padding(cells.eyebrow) == (40.0, 48.0, 8.0, 48.0)
        # Heading: no top under an eyebrow; bottom = design gap heading→body.
        assert cell_padding(cells.heading) == (0.0, 48.0, 24.0, 48.0)
        # Body: template's bottom 24, section sides.
        assert cell_padding(cells.body) == (0.0, 48.0, 24.0, 48.0)
        # CTA (last row): top = gap body→button 40 - body bottom 24 = 16;
        # bottom = section bottom; section sides.
        assert cell_padding(cells.cta) == (16.0, 48.0, 40.0, 48.0)
        # Never twice: the section top and bottom each sit on exactly one row.
        tops = [cell_padding(c)[0] for c in cells.rows]
        bottoms = [cell_padding(c)[2] for c in cells.rows]
        assert tops.count(40.0) == 1, tops
        assert bottoms.count(40.0) == 1, bottoms

    def test_partial_padding_keeps_template_sides(self) -> None:
        # padding_top=16, padding_left=24; right/bottom not given.
        cells = _TextCells(_html_for_text((16.0, None, None, 24.0)))
        eyebrow = cell_padding(cells.eyebrow)
        assert eyebrow[0] == 16.0  # section top on the first row
        assert eyebrow[3] == 24.0  # section left on the first cell
        assert eyebrow[1] == 0.0  # the eyebrow row's own right is 0
        assert eyebrow[2] == 8.0  # design gap eyebrow→heading
        assert cell_padding(cells.heading)[0] == 0.0  # no top under an eyebrow
        for name, cell in (("heading", cells.heading), ("body", cells.body), ("cta", cells.cta)):
            pad = cell_padding(cell)
            assert pad[3] == 24.0, (name, pad)  # section left
            assert pad[1] == 24.0, (name, pad)  # template right kept


# ── T3: stacked full-width images ──


class TestStackedImagePadding:
    def test_bottom_on_last_row_only(self) -> None:
        html_str = _render(
            _stacked_images_section(left=32.0, right=32.0, top=None, bottom=20.0),
            "full-width-image",
        )
        rows = root_rows(section_root(html_str))
        assert len(rows) == 3, len(rows)
        pads = [cell_padding(row[0]) for row in rows]
        assert [p[2] for p in pads] == [0.0, 0.0, 20.0], pads
        for i, pad in enumerate(pads):
            assert (pad[1], pad[3]) == (32.0, 32.0), (i, pad)


# ── T4: RC-F7 card wrapper (guard) ──


class TestCardWrappedColumnRow:
    def test_card_wrapper_carries_padding(self) -> None:
        html_str = _render(
            _column_section(padding=(24.0, 16.0, 24.0, 16.0), inner_bg="#f0f0f0"),
            "column-layout-3",
        )
        soup = BeautifulSoup(html_str, "html.parser")
        wrapper = soup.find("table", class_="product-card")
        assert isinstance(wrapper, Tag), "RC-F7 card wrapper missing"
        assert "_inner" in str(wrapper.get("class"))
        wrapper_cell = wrapper.find("td")
        assert isinstance(wrapper_cell, Tag)
        assert cell_padding(wrapper_cell) == (24.0, 16.0, 24.0, 16.0)
        (row,) = root_rows(section_root(html_str))
        (root_cell,) = row
        # The padding is on the wrapper, not also on the col3-bg cell around it.
        assert cell_padding(root_cell) == (0.0, 0.0, 0.0, 0.0)
        for n in (1, 2, 3):
            assert cell_padding(slot_cell(html_str, f"col_{n}")) == (0.0, 0.0, 0.0, 0.0), n
        _assert_column_budget(html_str, 568)


# ── T5: text-block without content_rows (fallback gaps) ──


class TestTextBlockFallbackGaps:
    """No ``content_rows``: the gaps fall back to today's values; placement is new."""

    def test_section_padding_placed_by_structure(self) -> None:
        cells = _TextCells(_html_for_text((40.0, 48.0, 40.0, 48.0), rows=()))
        # Eyebrow bottom 16: _paragraph_gap falls back to the label's line height (16).
        assert cell_padding(cells.eyebrow) == (40.0, 48.0, 16.0, 48.0)
        # Heading bottom 12: the heading's fallback gap.
        assert cell_padding(cells.heading) == (0.0, 48.0, 12.0, 48.0)
        assert cell_padding(cells.body) == (0.0, 48.0, 24.0, 48.0)
        # Button row top 0: no design gap falls back to 24, less the body's own
        # bottom 24 → max(0, 24 - 24) = 0.
        assert cell_padding(cells.cta) == (0.0, 48.0, 40.0, 48.0)


# ── Column shrink beyond column-layout: card-grid-3 ──

# The fixed-width MSO ghost table whose first cell is a column cell.
_FIRST_GHOST_TABLE_RE = re.compile(
    r'<table\b[^>]*\bwidth="(\d+)"[^>]*>\s*<tr>\s*<td width="\d+" valign="top"'
)
_CARD_GRID_SEED = Path("email-templates/components/card-grid-3.html")


class TestCardGridColumnShrink:
    """The side-padding shrink is structural: any seed with a fixed ghost table."""

    def test_side_padding_shrinks_card_grid_columns(self) -> None:
        seed = _CARD_GRID_SEED.read_text(encoding="utf-8")
        seed_tds = [int(w) for w in _GHOST_TD_RE.findall(seed)]
        seed_tables = [int(w) for w in _FIRST_GHOST_TABLE_RE.findall(seed)]
        assert len(seed_tds) == 3 and seed_tables == [sum(seed_tds)], "precondition"
        target = sum(seed_tds) - 24 - 24  # seed total (3 x 200 = 600) - left - right = 552

        section = EmailSection(
            section_type=EmailSectionType.CONTENT,
            node_id="cg3",
            node_name="Cards",
            width=600.0,
            padding_top=16.0,
            padding_right=24.0,
            padding_bottom=16.0,
            padding_left=24.0,
        )
        match = ComponentMatch(
            section_idx=0,
            section=section,
            component_slug="card-grid-3",
            slot_fills=[],
            token_overrides=[
                TokenOverride("padding-top", "_cell", "16px"),
                TokenOverride("padding-right", "_cell", "24px"),
                TokenOverride("padding-bottom", "_cell", "16px"),
                TokenOverride("padding-left", "_cell", "24px"),
            ],
        )
        renderer = ComponentRenderer(container_width=600)
        renderer.load()
        html_str = renderer.render_section(match).html

        ((root_cell,),) = root_rows(section_root(html_str))  # one row, one cell
        assert cell_padding(root_cell) == (16.0, 24.0, 16.0, 24.0)
        tds = [int(w) for w in _GHOST_TD_RE.findall(html_str)]
        divs = [int(w) for w in _COLUMN_DIV_RE.findall(html_str)]
        assert len(tds) == 3 and len(divs) == 3, (tds, divs)
        assert tds == divs, f"ghost td widths {tds} and div max-widths {divs} diverge"
        assert sum(tds) == target, f"ghost td widths {tds} sum to {sum(tds)}, expected {target}"
        assert sum(divs) == target, f"div max-widths {divs} sum to {sum(divs)}, expected {target}"
        tables = [int(w) for w in _FIRST_GHOST_TABLE_RE.findall(html_str)]
        assert tables == [target], f"ghost table width {tables}, expected [{target}]"


# ── <th> root cells: article-2 ──


def _root_row_cells(root: Tag) -> list[list[Tag]]:
    """Like ``root_rows`` but counting ``<th>`` cells too."""
    return [
        list(tr.find_all(["td", "th"], recursive=False))
        for tr in root.find_all("tr", recursive=False)
    ]


def test_th_root_cells_take_section_padding() -> None:
    seed = Path("email-templates/components/article-2.html").read_text(encoding="utf-8")
    renderer = ComponentRenderer(container_width=600)
    renderer.load()
    out = renderer._apply_token_overrides(
        seed,
        [
            TokenOverride("padding-top", "_cell", "40px"),
            TokenOverride("padding-left", "_cell", "30px"),
        ],
    )
    rows = _root_row_cells(section_root(out))
    assert len(rows) == 1, len(rows)
    (first, second) = rows[0]
    assert (first.name, second.name) == ("th", "th"), "precondition: article-2 root row is two <th>"
    # One row: top on every cell; left on the row's first cell only.
    assert cell_padding(first) == (40.0, 0.0, 0.0, 30.0)
    assert cell_padding(second) == (40.0, 0.0, 0.0, 0.0)


# ── Fixed-width inner tables under side padding: cta-pair, hero-text ──

_SEED_TABLE_WIDTH = 520  # cta-pair and hero-text: width="520" style="width:520px;"
_CSS_WIDTH_RE = re.compile(r"(?<![-\w])width\s*:\s*([^;]+)")
_CSS_MAX_WIDTH_RE = re.compile(r"(?<![-\w])max-width\s*:\s*([^;]+)")
# A converter image src is relative (_resolve_image_url); an absolute one is a seed
# placeholder the renderer drops.
_HERO_IMAGE_URL = "/api/v1/design-sync/assets/hi.png"
# In the design the image sits inside the section's 48px sides: 600 - 48 - 48 = 504.
_HERO_IMAGE = ImagePlaceholder(node_id="hi", node_name="Hero", width=504.0, height=300.0)


def _padded_match(slug: str, sides: float | None) -> ComponentMatch:
    """A built section routed by ``match_section`` to ``slug``, top and bottom 40.

    ``match_section`` emits the ``_cell`` overrides as ``_build_token_overrides``
    does: one longhand per side the design gives, ``f"{int(v)}px"``. ``sides=None``
    gives no left or right. For hero-text the converter fills ``hero_image``, a slot
    the seed does not have, so the test fills the seed's ``image_url`` slot the way
    the other image builders do (design width and height as attributes).
    """
    cta = slug == "cta-pair"
    section = EmailSection(
        section_type=EmailSectionType.CTA if cta else EmailSectionType.HERO,
        node_id=slug,
        node_name=slug,
        width=600.0,
        buttons=[
            ButtonElement(
                node_id="b1", text="Book now", width=160.0, height=44.0, fill_color="#000000"
            ),
            ButtonElement(node_id="b2", text="Learn more", width=160.0, height=44.0),
        ]
        if cta
        else [],
        images=[] if cta else [_HERO_IMAGE],
        texts=[]
        if cta
        else [
            TextBlock(node_id="h1", content="Spring edit", font_size=14.0, is_heading=True),
            TextBlock(node_id="h2", content="The big heading", font_size=28.0, is_heading=True),
            TextBlock(node_id="bd", content="Body copy.", font_size=16.0),
        ],
        padding_top=40.0,
        padding_right=sides,
        padding_bottom=40.0,
        padding_left=sides,
    )
    match = match_section(section, 0, image_urls={_HERO_IMAGE.node_id: _HERO_IMAGE_URL})
    assert match.component_slug == slug, match.component_slug  # precondition
    if slug == "hero-text":
        image = SlotFill(
            "image_url",
            _HERO_IMAGE_URL,
            slot_type="image",
            attr_overrides={"width": "504", "height": "300"},
        )
        match = replace(match, slot_fills=[*match.slot_fills, image])
    return match


def _render_match(match: ComponentMatch) -> str:
    renderer = ComponentRenderer(container_width=600)
    renderer.load()
    return renderer.render_section(match).html


def _padded_cell(html_str: str, slug: str) -> Tag:
    """The root cell that holds the 520 table: cta-pair row 1, hero-text row 2."""
    rows = root_rows(section_root(html_str))
    return rows[0][0] if slug == "cta-pair" else rows[1][0]


def _inner_table(cell: Tag) -> Tag:
    table = cell.find("table", recursive=False)
    assert isinstance(table, Tag), "no table directly in the padded cell"
    return table


def _css(tag: Tag, pattern: re.Pattern[str]) -> str | None:
    style = tag.get("style", "")
    assert isinstance(style, str)
    found = pattern.findall(style)
    return found[-1].strip() if found else None


def _fixed_px(value: str) -> float | None:
    """``520`` or ``520px`` as a number; ``None`` for a percentage, ``auto`` and the like."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(px)?", value.strip())
    return float(m.group(1)) if m else None


def _overflowing_tables(html_str: str, box: float) -> list[str]:
    """Visible tables (outside ``<!--[if mso]>``) whose width exceeds ``box``.

    A ``width`` attribute must be a percentage or a px value no greater than
    ``box``; an inline ``width`` must not be a fixed px value greater than ``box``.
    A table that declares no width is not a problem.
    """
    problems: list[str] = []
    for i, table in enumerate(BeautifulSoup(html_str, "html.parser").find_all("table")):
        attr = table.get("width")
        if attr is not None:
            attr_px = _fixed_px(str(attr))
            if not str(attr).strip().endswith("%") and (attr_px is None or attr_px > box):
                problems.append(f"table {i}: width={attr!r} > box {box:g}")
        css = _css(table, _CSS_WIDTH_RE)
        css_px = None if css is None else _fixed_px(css.removesuffix("!important").strip())
        if css_px is not None and css_px > box:
            problems.append(f"table {i}: style width:{css} > box {box:g}")
    return problems


def _not_fluid_capped(table: Tag, cap: float) -> list[str]:
    """What keeps ``table`` from being fluid with a px cap of ``cap``."""
    problems: list[str] = []
    css = _css(table, _CSS_WIDTH_RE)
    if css is None or not css.endswith("%"):
        problems.append(f"inline width {css!r}, want a percentage")
    max_width = _css(table, _CSS_MAX_WIDTH_RE)
    max_px = None if max_width is None else _fixed_px(max_width)
    if max_px is None or max_px > cap:
        problems.append(f"max-width {max_width!r}, want a px value <= {cap:g}")
    attr = table.get("width")
    attr_px = None if attr is None else _fixed_px(str(attr))
    if attr_px is None or attr_px > cap:
        problems.append(f"width attribute {attr!r}, want a px value <= {cap:g}")
    return problems


class TestFixedInnerTableUnderSidePadding:
    """Finding on PR #666: section side padding now reaches cta-pair and hero-text.

    Their inner table is fixed at ``width="520"`` / ``width:520px``. With 48px sides
    in a 600px container the padded cell's content box is 504px, so the table pushes
    the email to 616px on desktop and on a phone (``main`` rendered 520px there).
    With any side padding, a fixed-px table directly in a cell that takes the
    section's left and right padding becomes fluid with a cap: inline ``width`` a
    percentage, ``max-width`` and the ``width`` attribute no greater than
    min(520, container - left - right). The padding stays on the cell. With no side
    padding the seed table is unchanged.
    """

    @pytest.mark.parametrize(
        ("slug", "sides"),
        [("cta-pair", 48.0), ("cta-pair", 24.0), ("hero-text", 48.0)],
        ids=["cta-pair-48", "cta-pair-24", "hero-text-48"],
    )
    def test_inner_table_fluid_and_capped(self, slug: str, sides: float) -> None:
        html_str = _render_match(_padded_match(slug, sides))
        cell = _padded_cell(html_str, slug)
        pad = cell_padding(cell)
        assert (pad[1], pad[3]) == (sides, sides), f"padding left the cell: {pad}"
        box = 600 - sides - sides
        cap = min(_SEED_TABLE_WIDTH, box)
        table = _inner_table(cell)
        problems = _not_fluid_capped(table, cap) + _overflowing_tables(html_str, box)
        assert not problems, f"{slug}, sides {sides:g} (box {box:g}, cap {cap:g}): {problems}"

    @pytest.mark.parametrize("slug", ["cta-pair", "hero-text"])
    def test_no_side_padding_keeps_seed_table(self, slug: str) -> None:
        html_str = _render_match(_padded_match(slug, None))
        table = _inner_table(_padded_cell(html_str, slug))
        assert (table.get("width"), table.get("style")) == ("520", "width:520px;")

    def test_hero_image_fits_padded_box(self) -> None:
        html_str = _render_match(_padded_match("hero-text", 48.0))
        image_cell = root_rows(section_root(html_str))[0][0]
        pad = cell_padding(image_cell)
        assert (pad[1], pad[3]) == (48.0, 48.0), f"precondition: image row sides {pad}"
        images = image_cell.find_all("img")  # html.parser keeps MSO blocks as comments
        assert any(img.get("src") == _HERO_IMAGE_URL for img in images), "image slot not filled"
        box = 600 - 48 - 48
        problems: list[str] = []
        for img in images:
            attr = img.get("width")
            attr_px = None if attr is None else _fixed_px(str(attr))
            if attr_px is not None and attr_px > box:
                problems.append(f"{img.get('src')}: width={attr!r}")
            css = _css(img, _CSS_WIDTH_RE)
            css_px = None if css is None else _fixed_px(css)
            if css_px is not None and css_px > box:
                problems.append(f"{img.get('src')}: style width:{css}")
        assert not problems, f"images wider than the padded box {box}: {problems}"


# ── Case 6: a section bottom of 0 on a several-row root is not applied ──

_DEBUG_DIR = Path(__file__).resolve().parents[3] / "data" / "debug"


def test_case6_peek_button_row_keeps_main_bottom_padding() -> None:
    """Finding on PR #666: in case 6, section ``2833:1445`` (a text block in a
    side-by-side row, cells ``2833:1447`` heading and ``2833:1449`` body) has its
    "Peek at what's coming" button row last. The design's section bottom is 0 and
    the PR applied it, so on phones the button touches the green band below;
    ``main`` left 24px there.

    Linards's decision: "Restore main's 24px". On a section root with several rows a
    section bottom of 0 is not applied, so the last row keeps its own bottom (the
    text block's button row: 24px). Ingest fills every side the design does not give
    with 0, so this drops the design's real 0 here; Linards accepted that.
    """
    result = run_case_conversion(_DEBUG_DIR / "6")
    if result is None:
        pytest.skip("case 6: missing structure.json/tokens.json")
    soup = BeautifulSoup(result.html, "html.parser")
    heading = soup.find("td", attrs={"data-node-id": "2833:1447"})
    assert isinstance(heading, Tag), "case 6 heading cell 2833:1447 missing"
    block = heading.find_parent("table")
    while isinstance(block, Tag) and not any(
        a.get_text(strip=True).startswith("Peek at") for a in block.find_all("a")
    ):
        block = block.find_parent("table")
    assert isinstance(block, Tag), "no table holds both the heading and the button"
    assert block.find("td", attrs={"data-node-id": "2833:1449"}), "body cell 2833:1449 missing"
    buttons = [a for a in block.find_all("a") if a.get_text(strip=True).startswith("Peek at")]
    assert len(buttons) == 1, f"expected one 'Peek at' button, found {len(buttons)}"
    row = buttons[0].find_parent("td")
    assert isinstance(row, Tag)
    pad = cell_padding(row)
    assert pad[2] == 24.0, f"button row bottom padding {pad[2]:g}px, want main's 24; {pad}"
