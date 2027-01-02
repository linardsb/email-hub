"""Figma style runs on every design text (#432, CE-14).

Written from the plan (``.agents/plans/ce-14-style-runs.md``, Tests T1-T12),
not from the change. Input is a raw Figma text through the real parser, or a
design-side section; each assertion reads the element that holds the run's
characters, or the cell around it.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Callable, Iterator, Mapping
from typing import Any, cast

import lxml.html
import pytest
from lxml.html import HtmlElement

from app.design_sync.component_matcher import match_section
from app.design_sync.component_renderer import ComponentRenderer
from app.design_sync.converter_service import DesignConverterService
from app.design_sync.diagnose.report import load_structure_from_json, load_tokens_from_json
from app.design_sync.dsl.nodes import TextNode
from app.design_sync.dsl.tests.test_builder import find
from app.design_sync.dsl.tests.test_compiler import compiled, only, words
from app.design_sync.email_design_document import DocumentStyleRun, EmailDesignDocument
from app.design_sync.figma.layout_analyzer import (
    ButtonElement,
    ColumnGroup,
    ColumnLayout,
    ContentGroup,
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
)
from app.design_sync.figma.raw_types import RawFigmaNode
from app.design_sync.figma.service import FigmaDesignSyncService
from app.design_sync.html_formatter import format_email_html
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedTokens,
    StyleRun,
)
from app.design_sync.tests.regression_runner import discover_cases, run_case_conversion
from app.design_sync.tests.test_style_follows_text import _style
from app.design_sync.tree_bridge import _match_to_tree_section

_LINK = "https://example.com/offer"

# ── Reading the output ──────────────────────────────────────────

# Layout whitespace and the separators that render as a break. U+00A0 is
# content: some designs style a single non-breaking space.
_LAYOUT_WS = re.compile("[ \t\r\n\f\v\u2028\u2029]+")


def _squash(text: str) -> str:
    return _LAYOUT_WS.sub("", text)


def _parse(html: str) -> HtmlElement:
    bare = re.sub(r"<!--.*?-->", "", html, flags=re.DOTALL)
    return lxml.html.fragment_fromstring(bare, create_parent="div")


def _cells(root: HtmlElement, content: str) -> list[HtmlElement]:
    """The innermost cells whose text contains ``content``."""
    want = _squash(content)
    found = [td for td in root.iter("td") if want in _squash(td.text_content())]
    return [td for td in found if not any(td in other.iterancestors() for other in found)]


def _cell(root: HtmlElement, content: str) -> HtmlElement:
    cells = _cells(root, content)
    assert len(cells) == 1, f"precondition: {len(cells)} cells hold {content!r}"
    return cells[0]


def _chars_before(el: HtmlElement) -> int:
    return len(_squash("".join(el.xpath("preceding::text()"))))


def _carriers(cell: HtmlElement, content: str, start: int, end: int) -> list[HtmlElement]:
    """The spans and links in ``cell`` that hold exactly ``content[start:end]``."""
    at = _chars_before(cell) + _squash(cell.text_content()).index(_squash(content))
    at += len(_squash(content[:start]))
    chars = _squash(content[start:end])
    return [
        el
        for el in cell.iter("span", "a")
        if _squash(el.text_content()) == chars and _chars_before(el) == at
    ]


def _run_el(cell: HtmlElement, content: str, chars: str) -> HtmlElement:
    """The one span or link holding ``chars``, a slot's own span left out."""
    start = content.index(chars)
    found = [
        el
        for el in _carriers(cell, content, start, start + len(chars))
        if el.get("data-slot") is None
    ]
    assert len(found) == 1, f"{len(found)} elements hold exactly {chars!r}"
    return found[0]


def _breaks(el: HtmlElement) -> int:
    return sum(1 for _ in el.iter("br"))


# ── Raw Figma input, converted in a column ──────────────────────


def _fills(colour: str) -> list[dict[str, Any]]:
    r, g, b = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return [{"type": "SOLID", "color": {"r": r, "g": g, "b": b, "a": 1}}]


def _raw_text(
    chars: str,
    *overrides: tuple[int, int, dict[str, Any]],
    style: Mapping[str, Any],
    colour: str = "#000000",
) -> dict[str, Any]:
    """A Figma TEXT node; each override is (start, end, Figma style)."""
    ids = [0] * max((end for _, end, _ in overrides), default=0)
    for n, (start, end, _) in enumerate(overrides, 1):
        ids[start:end] = [n] * (end - start)
    return {
        "id": "t-run",
        "name": "Text",
        "type": "TEXT",
        "characters": chars,
        "style": style,
        "fills": _fills(colour),
        "characterStyleOverrides": ids,
        "styleOverrideTable": {str(n): o for n, (_, _, o) in enumerate(overrides, 1)},
        "absoluteBoundingBox": {"x": 0, "y": 330, "width": 260, "height": 40},
    }


def _raw_frame(
    node_id: str, name: str, box: tuple[int, int, int, int], *children: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    x, y, width, height = box
    return {
        "id": node_id,
        "name": name,
        "type": "FRAME",
        "layoutMode": "VERTICAL",
        "absoluteBoundingBox": {"x": x, "y": y, "width": width, "height": height},
        "children": list(children),
        **extra,
    }


def _raw_photo(node_id: str, x: int) -> dict[str, Any]:
    box = {"x": x, "y": 200, "width": 260, "height": 120}
    image = [{"type": "IMAGE", "imageRef": node_id}]
    return {
        "id": node_id,
        "name": "Photo",
        "type": "RECTANGLE",
        "fills": image,
        "absoluteBoundingBox": box,
    }


def _parse_figma(raw: dict[str, Any]) -> DesignNode:
    return FigmaDesignSyncService()._parse_node(cast(RawFigmaNode, raw), 0, None)


def _from_frames(*frames: dict[str, Any], with_body: bool = False) -> EmailDesignDocument:
    children = [_parse_figma(frame) for frame in frames]
    page = DesignNode(id="page", name="Page", type=DesignNodeType.PAGE, children=children)
    structure = DesignFileStructure(file_name="runs.fig", pages=[page])
    return EmailDesignDocument.from_legacy(structure, ExtractedTokens(), with_body=with_body)


def _document(child: dict[str, Any], *, with_body: bool = False) -> EmailDesignDocument:
    """An intro over a two-column row whose first column holds ``child``."""
    plain = {"fontFamily": "Arial", "fontSize": 14, "fontWeight": 400}
    intro = _raw_text("Welcome back", style={**plain, "fontSize": 32})
    other = _raw_text("Second column", style=plain)
    row = _raw_frame(
        "row",
        "Row",
        (0, 200, 600, 200),
        _raw_frame("col-1", "Column 1", (0, 200, 260, 200), _raw_photo("p-1", 0), child),
        _raw_frame(
            "col-2", "Column 2", (300, 200, 260, 200), _raw_photo("p-2", 300), {**other, "id": "t2"}
        ),
        layoutMode="HORIZONTAL",
    )
    hero = _raw_frame("hero", "Hero", (0, 0, 600, 200), {**intro, "id": "t0"})
    return _from_frames(hero, row, with_body=with_body)


def _convert(document: EmailDesignDocument) -> str:
    return DesignConverterService().convert_document(document).html


def _through_json(document: EmailDesignDocument) -> EmailDesignDocument:
    """Stored and read back; ``from_json`` validates against the version's schema."""
    return EmailDesignDocument.from_json(json.loads(json.dumps(document.to_json())))


def _column_cell(child: dict[str, Any]) -> HtmlElement:
    return _cell(_parse(_convert(_document(child))), child["characters"])


# ── T1-T6: from Figma's overrides to the run's element ──────────

_BIG = {"fontFamily": "Arial", "fontSize": 50, "fontWeight": 700, "lineHeightPx": 60}


def test_small_unit_in_a_large_number() -> None:
    """T1: the unit's span has its size and a line that fits it, no more; the cell keeps its own."""
    cell = _column_cell(_raw_text("450 mph", (4, 7, {"fontSize": 12}), style=_BIG))
    unit = _run_el(cell, "450 mph", "mph")
    assert (unit.tag, _style(unit)) == ("span", {"font-size": "12px", "line-height": "1"})
    assert (_style(cell)["font-size"], _style(cell)["line-height"]) == ("50px", "60px")


@pytest.mark.parametrize("stored", [False, True], ids=["fresh", "through-json"])
def test_runs_covering_a_text_bring_their_colour_size_and_line(stored: bool) -> None:
    """T2: two larger light runs over a small black text; the line grows with them."""
    content = "The Place:\u2028The desert."
    raw = _raw_text(
        content,
        (0, 11, {"fontSize": 20, "fills": _fills("#F9F9F9")}),
        (11, 22, {"fontSize": 20, "fills": _fills("#CFCFCF")}),
        style={"fontFamily": "Arial", "fontSize": 12, "fontWeight": 400, "lineHeightPx": 14.4},
    )
    document = _document(raw)
    cell = _cell(_parse(_convert(_through_json(document) if stored else document)), content)
    for chars, colour in (("The Place:", "#f9f9f9"), ("The desert.", "#cfcfcf")):
        style = _style(_run_el(cell, content, chars))
        assert style == {"color": colour, "font-size": "20px", "line-height": "1"}
    assert _style(cell)["line-height"] == "24px"


@pytest.mark.parametrize("version", ["1.0", "2.0"])
def test_weight_family_and_letter_spacing_survive_to_the_span(version: str) -> None:
    """T3: a 400 serif run with no tracking on a bold, tracked text."""
    override = {"fontWeight": 400, "fontFamily": "Georgia", "letterSpacing": 0}
    raw = _raw_text("Now Lighter", (4, 11, override), style={**_BIG, "letterSpacing": 2})
    document = _document(raw, with_body=version == "2.0")
    assert document.version == version
    assert EmailDesignDocument.validate(document.to_json()) == []
    cell = _cell(_parse(_convert(_through_json(document))), "Now Lighter")
    style = _style(_run_el(cell, "Now Lighter", "Lighter"))
    assert style.get("font-weight") == "400"
    assert style.get("font-family") == "georgia, 'times new roman', serif"
    assert style.get("letter-spacing") == "0.00px"


@pytest.mark.parametrize(
    ("override", "spacing"),
    [({}, "5.00px"), ({"fontSize": 20}, "2.00px")],
    ids=["node-size", "run-size"],
)
def test_percent_letter_spacing_uses_the_size_in_force(
    override: dict[str, Any], spacing: str
) -> None:
    """T5: 10% of the override's size, else of the node's."""
    override = {**override, "letterSpacing": {"unit": "PERCENT", "value": 10}}
    cell = _column_cell(_raw_text("Wide open", (5, 9, override), style=_BIG))
    assert _style(_run_el(cell, "Wide open", "open")).get("letter-spacing") == spacing


def test_runs_hold_the_characters_they_hold_in_figma() -> None:
    """T6: stripped leading whitespace shifts a run; one past the end stops at the end."""
    chars = "\n  Grab it now  "
    red, blue = {"fills": _fills("#AA0000")}, {"fills": _fills("#0000AA")}
    raw = _raw_text(chars, (0, 3, blue), (3, 7, red), (11, 16, blue), style=_BIG)
    node = _parse_figma(raw)
    content = node.text_content or ""
    assert [(content[r.start : r.end], r.end <= len(content)) for r in node.style_runs] == [
        ("Grab", True),
        ("now", True),
    ]
    cell = _column_cell(raw)
    spans = [(el.text_content(), _style(el).get("color")) for el in cell.iter("span")]
    assert spans == [("Grab", "#aa0000"), ("now", "#0000aa")]


@pytest.mark.parametrize(
    ("below", "colour"),
    [([], {}), (_fills("#0000AA"), {"color": "#0000aa"})],
    ids=["hidden-only", "visible-below"],
)
def test_hidden_fill_gives_a_run_no_colour(
    below: list[dict[str, Any]], colour: dict[str, str]
) -> None:
    """A fill switched off in Figma is skipped; the topmost visible one counts."""
    hidden = {**_fills("#AA0000")[0], "visible": False}
    override = {"fontSize": 12, "fills": [*below, hidden]}
    cell = _column_cell(_raw_text("450 mph", (4, 7, override), style=_BIG))
    want = {"font-size": "12px", "line-height": "1", **colour}
    assert _style(_run_el(cell, "450 mph", "mph")) == want


# ── T7: every slot filler ───────────────────────────────────────

_COPY = "Alpha bright\nsecond"  # under 20 characters, as category-nav needs
_HEADING = TextBlock("t-h", "Some other heading", font_size=30, is_heading=True)
_BODY = TextBlock("t-b", "Some other copy for the reader.", font_size=16)
_DATE = TextBlock("t-d", "Date: June 12", font_size=14)


def _section(*texts: TextBlock, kind: str = "content", **extra: Any) -> EmailSection:
    return EmailSection(EmailSectionType(kind), "s-1", "Section", texts=list(texts), **extra)


def _grouped(*texts: TextBlock, kind: str = "content", **extra: Any) -> EmailSection:
    groups = [ContentGroup("g-1", "Group", texts=list(texts))]
    return _section(*texts, kind=kind, child_content_groups=groups, **extra)


def _image(node_id: str, width: int) -> ImagePlaceholder:
    return ImagePlaceholder(node_id, "Picture", width=width, height=width)


def _columns(*texts: TextBlock, images: int = 0, width: int = 200) -> list[ColumnGroup]:
    """Two columns; the first holds ``texts``, each after an image when asked."""
    pictures = [_image(f"i-{n}", width) for n in range(images)]
    order = [p.node_id for p in pictures]
    for n, text in enumerate(texts):
        order.insert(2 * n + 1, text.node_id)
    first = ColumnGroup(
        1, "c-1", "One", texts=list(texts), images=pictures, content_order=tuple(order)
    )
    return [
        first,
        ColumnGroup(2, "c-2", "Two", texts=[_BODY], images=[_image("i-z", width)]),
    ]


def _two_columns(*texts: TextBlock, **extra: Any) -> EmailSection:
    groups = _columns(*texts, **extra)
    return _section(column_layout=ColumnLayout.TWO_COLUMN, column_count=2, column_groups=groups)


def _article(*texts: TextBlock, grouped: bool = False) -> EmailSection:
    build = _grouped if grouped else _section
    return build(*texts, images=[_image("i-1", 280)])


def _event(*texts: TextBlock) -> EmailSection:
    return _section(_HEADING, *texts)


def _products(text: TextBlock) -> EmailSection:
    columns = _columns(text, images=1)
    pictures = [image for column in columns for image in column.images]
    return _section(text, _BODY, images=pictures, column_groups=columns)


def _icon_tile(text: TextBlock) -> EmailSection:
    return _section(text, images=[_image("i-1", 40)], peel_row_id="row", height=100.0)


def _card(text: TextBlock) -> EmailSection:
    return _section(
        text, images=[_image("i-1", 440)], is_physical_card_surface=True, inner_bg="#FFFFFF"
    )


@dataclasses.dataclass(frozen=True)
class _Filler:
    slug: str
    build: Callable[[TextBlock], EmailSection]
    heading: bool = False
    content: str = _COPY
    line: bool = True  # the cell carries the design's line height


_FILLERS: dict[str, _Filler] = {
    "preheader": _Filler("preheader", lambda t: _section(t, kind="preheader"), line=False),
    "hero-headline": _Filler("hero-block", lambda t: _section(t, _BODY, kind="hero"), True),
    "hero-subtext": _Filler("hero-block", lambda t: _section(_HEADING, t, kind="hero")),
    "hero-headline-grouped": _Filler("hero-block", lambda t: _grouped(t, _BODY, kind="hero"), True),
    "hero-subtext-grouped": _Filler("hero-block", lambda t: _grouped(_HEADING, t, kind="hero")),
    "text-heading": _Filler("text-block", lambda t: _section(t, _BODY), True),
    "text-heading-grouped": _Filler("text-block", lambda t: _grouped(t, _BODY), True),
    "text-body": _Filler("text-block", lambda t: _section(_HEADING, t)),
    "text-body-of-two": _Filler("text-block", lambda t: _section(_HEADING, t, _BODY)),
    "pre-heading": _Filler("text-block", lambda t: _section(t, _HEADING, _BODY)),
    "article-heading": _Filler("article-card", lambda t: _article(t, _BODY), True),
    "article-heading-grouped": _Filler(
        "article-card", lambda t: _article(t, _BODY, grouped=True), True
    ),
    "article-body": _Filler("article-card", lambda t: _article(_HEADING, t)),
    "article-body-grouped": _Filler("article-card", lambda t: _article(_HEADING, t, grouped=True)),
    "product-title": _Filler("product-grid", _products, True, line=False),
    "product-desc": _Filler("product-grid", _products, line=False),
    "category-nav": _Filler(
        "category-nav",
        lambda t: _section(t, TextBlock("t-2", "Women"), TextBlock("t-3", "Kids")),
        line=False,
    ),
    "col-icon": _Filler("col-icon", lambda t: _section(t, images=[_image("i-1", 40)])),
    "event-name": _Filler("event-card", lambda t: _section(t, _DATE), True),
    "event-date": _Filler("event-card", _event, content="Date: June 12 bright\nsecond"),
    "event-location": _Filler(
        "event-card", lambda t: _event(_DATE, t), content="Venue: bright\nsecond"
    ),
    "event-description": _Filler("event-card", lambda t: _event(_DATE, t)),
    "event-description-of-two": _Filler("event-card", lambda t: _event(_DATE, t, _BODY)),
    "column-text": _Filler("column-layout-2", _two_columns),
    "spec-label": _Filler(
        "column-layout-2",
        lambda t: _two_columns(t, TextBlock("t-2", "Other"), images=2, width=24),
    ),
    "icon-tile": _Filler("td", _icon_tile),
    "card-text": _Filler("td", _card),
    "footer": _Filler("email-footer", lambda t: _section(t, kind="footer")),
}


def _render(section: EmailSection, slug: str) -> str:
    match = match_section(section, 0)
    assert match.component_slug == slug, f"precondition: routed to {match.component_slug}"
    return ComponentRenderer().render_section(match).html


def _filled(name: str, **run: Any) -> tuple[HtmlElement, HtmlElement, str]:
    """(root, cell, content) of a filler's text with ``run`` on the word "bright"."""
    filler = _FILLERS[name]
    start = filler.content.index("bright")
    text = TextBlock(
        "t-run",
        filler.content,
        font_size=12,
        is_heading=filler.heading,
        line_height=14.4,
        text_color="#000000",
        style_runs=(StyleRun(start, start + len("bright"), **run),),
    )
    root = _parse(_render(filler.build(text), filler.slug))
    return root, _cell(root, filler.content), filler.content


@pytest.mark.parametrize("name", _FILLERS)
def test_every_filler_writes_runs_and_line_breaks(name: str) -> None:
    """T7: the coloured word is a marked span and the typed break is one ``<br>``."""
    _, cell, content = _filled(name, color_hex="#12AB34")
    assert _breaks(cell) == 1, f"{_breaks(cell)} breaks in the cell"
    span = _run_el(cell, content, "bright")
    assert (span.tag, span.get("class")) == ("span", "text-run")
    assert _style(span) == {"color": "#12ab34"}


@pytest.mark.parametrize("name", [n for n, filler in _FILLERS.items() if filler.line])
def test_line_height_grows_with_the_largest_run(name: str) -> None:
    """D3: 14.4px at 12px becomes 24px under a 20px run, in every cell that sets a line."""
    _, cell, _ = _filled(name, font_size=20)
    assert _style(cell).get("line-height") == "24px"


@pytest.mark.parametrize(
    ("name", "prop", "value"),
    [
        ("pre-heading", "padding-bottom", "24px"),
        ("text-body-of-two", "padding", "0 0 24px 0"),
        ("icon-tile", "padding", "36px 0 0"),
    ],
    ids=["pre-heading", "text-body-of-two", "icon-tile"],
)
def test_gaps_follow_the_grown_line(name: str, prop: str, value: str) -> None:
    """D3: a gap of one line is the grown line; the icon's gap is the height it leaves."""
    _, cell, _ = _filled(name, font_size=20)
    assert _style(cell)[prop] == value


def test_dsl_line_height_grows_with_the_largest_run() -> None:
    """D3 in the DSL path, which writes its own text attributes; the run's line is its own."""
    run = DocumentStyleRun(0, 5, font_size=20.0, link_url=_LINK)
    text = words("Hello you", font_size=12.0, line_height=14.4, style_runs=(run,))
    mjml = compiled(text).mjml
    assert only(mjml, "mj-text").get("line-height") == "24px"
    [link] = _parse(mjml).iter("a")
    assert (_style(link)["font-size"], _style(link).get("line-height")) == ("20px", "1")


def test_own_opacity_reaches_the_dsl_tree_once() -> None:
    """Black and red at 50% over white: the parser blends them, the builder leaves them."""
    raw = _raw_text("Hello you", (0, 5, {"fills": _fills("#FF0000")}), style={"fontSize": 14})
    document = _document({**raw, "opacity": 0.5}, with_body=True)
    text = find(document.body, TextNode, "t-run").text
    assert (text.color, [run.color_hex for run in text.style_runs]) == ("#808080", ["#ff8080"])


@pytest.mark.parametrize(
    ("size", "line", "want"),
    [(12, None, "1.5"), (None, 14.4, "14px")],
    ids=["no-line", "no-size"],
)
def test_line_height_without_a_larger_run_stays(
    size: float | None, line: float | None, want: str
) -> None:
    """D3 guard: nothing to scale, or nothing to scale by, leaves the design's line."""
    text = TextBlock(
        "t-run",
        _COPY,
        font_size=size,
        line_height=line,
        style_runs=(StyleRun(6, 12, font_size=20),),
    )
    cell = _cell(_parse(_render(_two_columns(text), "column-layout-2")), _COPY)
    assert _style(cell)["line-height"] == want


@pytest.mark.parametrize("gap", ["\n", "   "], ids=["break", "spaces"])
def test_run_without_visible_characters_leaves_the_line(gap: str) -> None:
    """A large run on a break or on spaces draws nothing, so the line stays."""
    content = f"One{gap}Two"
    run = StyleRun(3, 3 + len(gap), font_size=40)
    text = TextBlock("t-run", content, font_size=14, line_height=20, style_runs=(run,))
    cell = _cell(_parse(_render(_two_columns(text), "column-layout-2")), content)
    assert _style(cell)["line-height"] == "20px"


@pytest.mark.parametrize(
    ("later", "want"),
    [
        (
            TextBlock(
                "t-2",
                "Only 50 left",
                font_size=16,
                line_height=20,
                style_runs=(StyleRun(5, 7, font_size=40),),
            ),
            "50px",
        ),
        (TextBlock("t-2", "Only 50 left", font_size=16, line_height=30), "20px"),
    ],
    ids=["large-run", "own-line"],
)
def test_joined_bodies_fit_a_large_run_in_a_later_one(later: TextBlock, want: str) -> None:
    """Article bodies share a cell: a later run grows its line, a later line height does not."""
    first = TextBlock("t-1", "Plain body", font_size=16, line_height=20)
    root = _parse(_render(_article(_HEADING, first, later), "article-card"))
    cell = _cell(root, first.content)
    assert cell is _cell(root, later.content), "precondition: one shared cell"
    assert _style(cell)["line-height"] == want


# ── T8: labels inside a link ────────────────────────────────────


def _nested_links(html: str) -> list[str]:
    """Read off the raw HTML: lxml closes a link that another one starts in."""
    return re.findall(r"<a\b(?:(?!</a>).)+<a\b", html, flags=re.DOTALL)


def test_button_label_stays_plain() -> None:
    """T8 guard: a styled, linked label renders as the button's own text only."""
    override = {"fills": _fills("#FF0000"), "hyperlink": {"type": "URL", "url": _LINK}}
    label = _raw_text("Shop now", (5, 8, override), style={"fontSize": 14, "fontWeight": 700})
    label["absoluteBoundingBox"] = {"x": 20, "y": 340, "width": 80, "height": 20}
    button = _raw_frame(
        "b-1", "Button", (0, 330, 120, 40), label, fills=_fills("#0066CC"), cornerRadius=4
    )
    html = _convert(_document(button))
    [link] = [a for a in _parse(html).iter("a") if a.text_content().strip() == "Shop now"]
    assert list(link.iter("span")) == []
    assert _nested_links(html) == []


def test_nav_text_keeps_its_break_and_stays_one_link() -> None:
    """T8: no run span and no link inside the nav link; the typed break stays."""
    run = StyleRun(6, 12, color_hex="#FF0000", link_url=_LINK)
    texts = [TextBlock("t-1", _COPY, style_runs=(run,)), TextBlock("t-2", "Plain item")]
    html = _render(_section(*texts, kind="nav"), "navigation-bar")
    assert _nested_links(html) == []
    links = [a for a in _parse(html).iter("a") if _squash(a.text_content()) == _squash(_COPY)]
    assert len(links) == 1, "the nav text is not one link"
    assert list(links[0].iter("span")) == []
    assert _breaks(links[0]) == 1


# ── T9 and break-only runs ──────────────────────────────────────

_RUN_KINDS = pytest.mark.parametrize(
    "run", [{"color_hex": "#12AB34"}, {"link_url": _LINK}], ids=["colour", "link"]
)


@_RUN_KINDS
def test_footer_break_at_a_run_edge_joins_its_neighbour(run: dict[str, Any]) -> None:
    """T9: a run ending in a break next to another break gives one, outside the run."""
    content = "Follow us\n\nNew York"
    text = TextBlock("t-run", content, style_runs=(StyleRun(7, 10, **run),))
    cell = _cell(_parse(_render(_section(text, kind="footer"), "email-footer")), content)
    assert _breaks(cell) == 1
    assert _breaks(_run_el(cell, content, "us")) == 0


@_RUN_KINDS
def test_run_of_only_breaks_writes_only_the_breaks(run: dict[str, Any]) -> None:
    content = "One\n\u2028Two"
    text = TextBlock("t-run", content, style_runs=(StyleRun(3, 5, **run),))
    cell = _cell(_parse(_render(_two_columns(text), "column-layout-2")), content)
    assert [el.tag for el in cell] == ["br", "br"]


# ── T10: the formatter ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("inner", "text"),
    [
        ("<span>Date:</span> October", "Date: October"),
        ("The <span>Date</span>", "The Date"),
        ("<span>Date:</span> <span>October</span>", "Date: October"),
        ("\n    <span>Date:</span>\n  ", "Date:"),  # guard: source indentation still goes
    ],
    ids=["after", "before", "between", "indentation"],
)
def test_formatter_keeps_the_space_beside_an_inner_span(inner: str, text: str) -> None:
    """T10: a space at a tag edge inside an inline element is content."""
    html = f'<table><tr><td><span data-slot="date">{inner}</span></td></tr></table>'
    [slot] = _parse(format_email_html(html)).xpath('.//span[@data-slot="date"]')
    assert slot.text_content() == text


# ── T11: dark mode ──────────────────────────────────────────────

_OUTLOOK = re.compile(r"^\[data-ogs[bc]\] ")


def _dark_colours() -> dict[str, str]:
    """Selector -> forced text colour or ``inherit``, from the emitted dark-mode rules.

    Selectors of the media query stand as they are, Outlook's with their
    ``[data-ogsc]`` or ``[data-ogsb]`` prefix.
    """
    plain = _raw_text("Plain text", style=_BIG)
    css = "".join(re.findall(r"<style>(.*?)</style>", _convert(_document(plain)), flags=re.DOTALL))
    media = re.search(
        r"@media \(prefers-color-scheme: dark\)\s*\{((?:[^{}]*\{[^{}]*\})*)\s*\}", css
    )
    assert media is not None, "precondition: no dark-mode media query"
    colours: dict[str, str] = {}
    for outlook, rules in ((False, media.group(1)), (True, css[media.end() :])):
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", rules):
            colour = re.search(r"(?<![-\w])color:\s*(#\w+|inherit)\s*!important", body)
            for selector in (" ".join(s.split()) for s in selectors.split(",")):
                if colour and bool(_OUTLOOK.match(selector)) is outlook:
                    colours[selector] = colour.group(1)
    return colours


def _dark_colour(root: HtmlElement, el: HtmlElement, *, outlook: bool) -> str | None:
    """The dark colour the emitted rules give ``el`` itself, or ``None``."""
    found = {
        colour
        for selector, colour in _dark_colours().items()
        if bool(_OUTLOOK.match(selector)) is outlook
        and el in root.cssselect(_OUTLOOK.sub("", selector))
    }
    assert len(found) <= 1, f"competing dark colours {found}"
    return next(iter(found), None)


@pytest.mark.parametrize("name", _FILLERS)
def test_run_turns_dark_exactly_when_its_cell_does(name: str) -> None:
    """T11, D5: a run takes its cell's dark colour; a footer run, like its text, keeps its own."""
    root, cell, content = _filled(name, color_hex="#12AB34")
    span = _run_el(cell, content, "bright")
    for outlook in (False, True):
        want = _dark_colour(root, cell, outlook=outlook)
        assert _dark_colour(root, span, outlook=outlook) == want


@pytest.mark.parametrize("coloured", [False, True], ids=["plain", "in-a-run"])
def test_added_unsubscribe_link_turns_dark_with_its_surroundings(coloured: bool) -> None:
    """The only dark rules on the link hand it the colour of the cell or run around it."""
    content = "Tap to unsubscribe now"
    runs = [(7, 18, {"fills": _fills("#AA0000")})] if coloured else []
    text = _raw_text(content, *runs, style=_BIG)
    intro = {**_raw_text("Welcome back", style=_BIG), "id": "t0"}
    hero = _raw_frame("hero", "Hero", (0, 0, 600, 200), intro)
    copy = _raw_frame("copy", "Content Section", (0, 200, 600, 200), text)
    root = _parse(_convert(_from_frames(hero, copy)))
    [link] = _cell(root, content).iter("a")
    around = link.getparent()
    assert around is not None
    assert around.tag == ("span" if coloured else "td"), "precondition: the link's place"
    for outlook in (False, True):
        assert _dark_colour(root, around, outlook=outlook), "precondition: no dark colour"
    rules = {
        selector: colour
        for selector, colour in _dark_colours().items()
        if link in root.cssselect(_OUTLOOK.sub("", selector))
    }
    prefixes = ("", "[data-ogsc] ", "[data-ogsb] ")
    assert rules == {f"{prefix}.unsub-link": "inherit" for prefix in prefixes}


# ── T12: the tree bridge ────────────────────────────────────────


def test_tree_text_keeps_words_apart_at_breaks() -> None:
    """T12: a typed break and a paragraph break both separate words in the plain text."""
    section = _article(_HEADING, TextBlock("t-1", "First line\nsecond line"), _BODY)
    slot = _match_to_tree_section(match_section(section, 0)).slot_fills["body_text"]
    words = str(slot.model_dump()["text"]).split()
    assert words == f"First line second line {_BODY.content}".split()


# ── AC3: every run of every committed case ──────────────────────


def _texts(node: DesignNode, above: tuple[str, ...] = ()) -> Iterator[tuple[DesignNode, set[str]]]:
    """Each text node with runs, and the ids of the node and its ancestors."""
    path = (*above, node.id)
    if node.style_runs and node.text_content:
        yield node, set(path)
    for child in node.children:
        yield from _texts(child, path)


def _button_ids(document: EmailDesignDocument) -> set[str]:
    buttons: list[ButtonElement] = []
    for section in document.to_email_sections():
        buttons += section.buttons
        buttons += [b for column in section.column_groups for b in column.buttons]
        buttons += [b for group in section.child_content_groups for b in group.buttons]
    return {button.node_id for button in buttons}


def _wanted(run: StyleRun) -> dict[str, str]:
    """A run's visible properties as the values its element's style must hold."""
    props = dataclasses.asdict(run)  # by name: the base source lacks the newer fields
    want: dict[str, str] = {}
    if run.font_size is not None:
        want |= {"font-size": f"{round(run.font_size)}px", "line-height": "1"}
    if run.color_hex:
        want["color"] = run.color_hex.lower()
    if props.get("font_weight") is not None:
        want["font-weight"] = str(props["font_weight"])
    elif run.bold:
        want["font-weight"] = "bold"
    if props.get("font_family"):
        want["font-family"] = str(props["font_family"]).lower()
    if props.get("letter_spacing") is not None:
        want["letter-spacing"] = f"{props['letter_spacing']:.2f}px"
    if run.italic:
        want["font-style"] = "italic"
    lines = [(run.underline, "underline"), (run.strikethrough, "line-through")]
    if decoration := " ".join(name for on, name in lines if on):
        want["text-decoration"] = decoration
    return want


def _shows(el: HtmlElement, run: StyleRun, want: dict[str, str]) -> bool:
    style = _style(el)
    family = want.get("font-family", "")
    rest = {k: v for k, v in want.items() if k != "font-family"}
    return (
        rest.items() <= style.items()
        and family in style.get("font-family", "")
        # The address may differ: an unsubscribe link is pointed at the ESP's tag.
        and (not run.link_url or (el.tag == "a" and bool(el.get("href"))))
    )


def test_every_run_of_every_case_is_on_its_characters() -> None:
    """AC3: each run with a visible property has an element with its text and its style.

    Left out, from the structure: a text inside a detected button (its label is
    plain) and one inside a ``navbar-link`` (the text is already in a link).
    The footer's legal and unsubscribe rows are not design texts, so no run
    points at them, and the tree path, which strips tags, is off by default.
    """
    checked = 0
    missing: list[str] = []
    for case in discover_cases():
        result = run_case_conversion(case)
        if result is None:
            continue
        structure = load_structure_from_json(case / "structure.json")
        tokens = load_tokens_from_json(case / "tokens.json")
        buttons = _button_ids(EmailDesignDocument.from_legacy(structure, tokens))
        root = _parse(result.html)
        nav = [_squash(a.text_content()) for a in root.find_class("navbar-link")]
        for node, path in (found for page in structure.pages for found in _texts(page)):
            content = node.text_content or ""
            if path & buttons or _squash(content) in nav:
                continue
            cells = _cells(root, content)
            for run in node.style_runs:
                want = _wanted(run)
                chars = content[run.start : run.end]
                if not _squash(chars) or not (want or run.link_url):
                    continue
                checked += 1
                carriers = [e for c in cells for e in _carriers(c, content, run.start, run.end)]
                if not any(_shows(el, run, want) for el in carriers):
                    missing.append(f"{case.name} {node.id} {chars[:30]!r} {want or 'link'}")
    assert checked, "no run checked"
    assert not missing, f"{len(missing)} of {checked} runs lost:\n" + "\n".join(missing)
