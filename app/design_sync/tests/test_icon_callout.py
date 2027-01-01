"""An icon callout renders everything the design put in it, as one stacked column.

The ``col-icon`` seed is a grid of icon + heading columns. A section with one icon
and more content than one heading belongs in a single column of rows instead, in the
design's reading order. Minimal Figma node trees go through the whole converter and
the assertions read the callout's part of the final HTML.
"""

from __future__ import annotations

import dataclasses
import re
from unittest.mock import AsyncMock, patch

import lxml.html
import pytest
from lxml.html import HtmlElement

from app.components.tree_schema import HtmlSlot
from app.design_sync.component_matcher import (
    _build_slot_fills,
    match_section,
    match_section_with_vlm_fallback,
)
from app.design_sync.converter_service import DesignConverterService
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import (
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
    analyze_layout,
)
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedTokens,
)
from app.design_sync.tree_bridge import _fill_to_slot_value
from app.design_sync.vlm_classifier import VLMClassificationResult

_ICON = "[icon]"
_HEADING = "Built for storms"
_BODY = "Sealed seams keep the rain out."
_THIRD = "Tested in the far north"
_FOURTH = "Made to be repaired"
_BUTTON = "See the jacket"
_BUTTON_2 = "Find a shop"
_SAMPLE_WORD = "Order placeholder seats early"
_SAMPLE_PHRASE = "Add your text to any mug"
_LOREM_COPY = "Stop sending lorem ipsum to clients"
_SAMPLE = "Lorem ipsum dolor sit amet"
_SAMPLE_2 = "Lorem ipsum consectetur"

# font size, weight and colour of each text; all different, so a style on the wrong cell
# shows and the tree normaliser does not merge two neighbours into one text.
_STYLES: dict[str, tuple[float, int, str]] = {
    _HEADING: (24.0, 700, "#112233"),
    _BODY: (16.0, 400, "#445566"),
    _THIRD: (12.0, 300, "#778899"),
    _SAMPLE: (20.0, 700, "#333333"),
    _SAMPLE_WORD: (14.0, 500, "#AABBCC"),
    _SAMPLE_PHRASE: (22.0, 600, "#223344"),
    _LOREM_COPY: (18.0, 500, "#665544"),
}
_TOP = 1000.0


# ── Figma node tree ─────────────────────────────────────────────


def _frame(
    node_id: str,
    name: str,
    children: list[DesignNode],
    *,
    x: float = 0.0,
    y: float = 0.0,
    w: float = 600.0,
    h: float = 200.0,
    layout_mode: str | None = None,
    fill: str | None = None,
) -> DesignNode:
    """A frame; ``y`` counts from the top of the callout, as in every helper below."""
    return DesignNode(
        id=node_id,
        name=name,
        type=DesignNodeType.FRAME,
        x=x,
        y=_TOP + y,
        width=w,
        height=h,
        children=children,
        layout_mode=layout_mode,
        fill_color=fill,
    )


def _text(
    words: str, y: float, *, x: float = 24.0, w: float = 552.0, h: float = 24.0, align: str = "left"
) -> DesignNode:
    size, weight, colour = _STYLES.get(words, (16.0, 400, "#333333"))
    return DesignNode(
        id=f"text:{words}",
        name="mj-text",
        type=DesignNodeType.TEXT,
        x=x,
        y=_TOP + y,
        width=w,
        height=h,
        text_content=words,
        text_color=colour,
        font_family="Arial",
        font_size=size,
        font_weight=weight,
        line_height_px=20.0,
        text_align=align,
    )


def _icon(
    y: float = 0.0, *, x: float = 24.0, size: float = 24.0, node_id: str = "icon"
) -> DesignNode:
    return DesignNode(
        id=node_id,
        name="mj-image",
        type=DesignNodeType.IMAGE,
        x=x,
        y=_TOP + y,
        width=size,
        height=size,
        image_ref="ref",
    )


def _button(
    label: str,
    y: float,
    *,
    x: float = 24.0,
    w: float = 160.0,
    fill: str = "#AA1100",
    label_colour: str = "#FFFFFF",
) -> DesignNode:
    text = DesignNode(
        id=f"label:{label}",
        name="mj-text",
        type=DesignNodeType.TEXT,
        x=x + 20,
        y=_TOP + y + 10,
        width=w - 40,
        height=20,
        text_content=label,
        text_color=label_colour,
        font_size=16.0,
    )
    return _frame(f"button:{label}", "mj-button", [text], x=x, y=y, w=w, h=40, fill=fill)


def _column(children: list[DesignNode]) -> list[DesignNode]:
    """One column frame holding everything."""
    return [_frame("col", "mj-column", children, x=24, w=552, layout_mode="VERTICAL")]


def _side_by_side(
    icon_y: float, stack: list[DesignNode], *, icon_on: str = "left", h: float = 108.0
) -> list[DesignNode]:
    """An icon column beside a column of lines, nested as in case 9 (node 2833:2109)."""
    icon_x, stack_x = (24.0, 58.0) if icon_on == "left" else (542.0, 24.0)
    icon_frame = _frame(
        "icon-frame", "mj-image-Frame", [_icon(icon_y, x=icon_x)], x=icon_x, y=icon_y, w=34, h=24
    )
    icon_col = _frame("icon-col", "mj-column", [icon_frame], x=icon_x, y=icon_y, w=34, h=24)
    stack_col = _frame(
        "stack-col", "mj-column", stack, x=stack_x, w=518, h=h, layout_mode="VERTICAL"
    )
    columns = [icon_col, stack_col] if icon_on == "left" else [stack_col, icon_col]
    return [_frame("group", "mj-group", columns, x=24, w=552, layout_mode="HORIZONTAL")]


def _structure(
    children: list[DesignNode], *, fill: str | None = None, name: str = "mj-section"
) -> DesignFileStructure:
    """An email whose middle section, ``callout``, holds ``children``."""

    def copy(node_id: str, y: float, words: str) -> DesignNode:
        column = _frame(f"{node_id}-col", "mj-column", [_text(words, y)], y=y)
        return _frame(node_id, "mj-section", [column], y=y)

    sections = [
        copy("top", -1000, "A paragraph of body copy that opens the email."),
        _frame("callout", name, children, fill=fill),
        copy("bottom", 500, "A closing paragraph of body copy for the email."),
    ]
    page = DesignNode(id="page", name="Email", type=DesignNodeType.PAGE, children=sections)
    return DesignFileStructure(file_name="icon-callout", pages=[page])


def _callout_section(children: list[DesignNode], *, name: str = "mj-section") -> EmailSection:
    sections = {s.node_id: s for s in analyze_layout(_structure(children, name=name)).sections}
    assert "callout" in sections
    return sections["callout"]


# ── Reading the rendered callout ────────────────────────────────


def _convert(children: list[DesignNode], *, fill: str | None = None) -> HtmlElement:
    """The callout's part of the converted email, without the Outlook-only comments."""
    document = EmailDesignDocument.from_legacy(_structure(children, fill=fill), ExtractedTokens())
    html = DesignConverterService().convert_document(document).html
    found = re.search(
        r"<!-- section:section_1 -->(.*?)<!-- /section:section_1 -->", html, re.DOTALL
    )
    assert found is not None, "the callout section is not in the output"
    bare = re.sub(r"<!--.*?-->", "", found.group(1), flags=re.DOTALL)
    return lxml.html.fragment_fromstring(bare, create_parent="div")


def _pieces(root: HtmlElement) -> list[tuple[str, HtmlElement]]:
    """Every visible text and image in document order, with the element holding it."""
    pieces: list[tuple[str, HtmlElement]] = []
    for node in root.xpath(".//text() | .//img"):
        if isinstance(node, HtmlElement):
            src = node.get("src") or ""
            pieces.append((_ICON if src.endswith("/icon.png") else src, node))
        elif node.strip():
            parent = node.getparent()
            pieces.append((" ".join(node.split()), parent.getparent() if node.is_tail else parent))
    return pieces


def _cell(element: HtmlElement) -> HtmlElement:
    """The innermost table cell around (or at) ``element``."""
    cells: list[HtmlElement] = element.xpath("ancestor-or-self::td")
    assert cells, "content outside any table cell"
    return cells[-1]


def _cell_of(root: HtmlElement, item: str) -> HtmlElement:
    holders = [element for name, element in _pieces(root) if name == item]
    assert len(holders) == 1, f"{item!r} is shown {len(holders)} times"
    return _cell(holders[0])


def _style(element: HtmlElement) -> dict[str, str]:
    """Inline declarations, lower-cased, ``16.0px`` read as ``16px``."""
    decls = (part.partition(":") for part in (element.get("style") or "").lower().split(";"))
    return {p.strip(): re.sub(r"\.0(?=px)", "", v.strip()) for p, sep, v in decls if sep}


def _assert_stacked(root: HtmlElement, expected: list[str]) -> None:
    """Exactly ``expected`` is shown, in that order, one row each in one column."""
    pieces = _pieces(root)
    assert [name for name, _ in pieces] == expected
    rows = [_cell(element).xpath("parent::tr")[0] for _, element in pieces]
    tables = [row.xpath("ancestor::table[1]")[0] for row in rows]
    assert all(table is tables[0] for table in tables), "the content is split over columns"
    positions = [list(tables[0].iter("tr")).index(row) for row in rows]
    assert positions == sorted(set(positions)), "two items share a row"
    html = lxml.html.tostring(root, encoding="unicode")
    for leftover in ("heading_2", "icon_2_url", "Headline 1", "Headline 2", "fakeimg"):
        assert leftover not in html


# ── Nothing is lost, one column ─────────────────────────────────


@pytest.mark.parametrize("icon", ["above", "beside"])
@pytest.mark.parametrize(
    "extra",
    [
        pytest.param([], id="heading-body"),
        pytest.param([_THIRD], id="heading-body-third"),
        pytest.param([_BUTTON], id="heading-body-button"),
    ],
)
def test_callout_is_one_column_under_its_icon(icon: str, extra: list[str]) -> None:
    """T1: the body sits under its heading, and a third text or a button is kept."""
    x, top = (24.0, 40.0) if icon == "above" else (58.0, 0.0)
    stack = [_text(_HEADING, top, x=x, w=518), _text(_BODY, top + 28, x=x, w=518)]
    stack += [
        _button(e, top + 60) if e == _BUTTON else _text(e, top + 60, x=x, w=518) for e in extra
    ]
    children = _column([_icon(), *stack]) if icon == "above" else _side_by_side(0, stack)
    _assert_stacked(_convert(children), [_ICON, _HEADING, _BODY, *extra])


@pytest.mark.parametrize(
    ("stack", "expected"),
    [
        pytest.param(
            [
                _text(_HEADING, 40),
                _text(_BODY, 68),
                _text(_THIRD, 96),
                _button(_BUTTON, 130),
                _button(_BUTTON_2, 180),
            ],
            [_HEADING, _BODY, _THIRD, _BUTTON, _BUTTON_2],
            id="T2-three-texts-two-buttons",
        ),
        pytest.param(
            [_text(_HEADING, 40), _button(_BUTTON, 80)],
            [_HEADING, _BUTTON],
            id="T3-one-text-one-button",
        ),
        pytest.param(
            [_text(_HEADING, 40), _button(_BUTTON, 80), _text(_BODY, 140)],
            [_HEADING, _BUTTON, _BODY],
            id="T3-button-between-texts",
        ),
    ],
)
def test_every_text_and_button_keeps_its_place(
    stack: list[DesignNode], expected: list[str]
) -> None:
    """T2, T3: all texts and buttons are shown, in the design's order."""
    _assert_stacked(_convert(_column([_icon(), *stack])), [_ICON, *expected])


@pytest.mark.parametrize(
    ("children", "buttons"),
    [
        pytest.param(_column([_icon(), _button(_BUTTON, 40)]), [_BUTTON], id="above-one"),
        pytest.param(
            _column([_icon(), _button(_BUTTON, 40), _button(_BUTTON_2, 90)]),
            [_BUTTON, _BUTTON_2],
            id="above-two",
        ),
        pytest.param(
            _side_by_side(43, [_button(_BUTTON, 0, x=58), _button(_BUTTON_2, 70, x=58)], h=110),
            [_BUTTON, _BUTTON_2],
            id="left-in-the-gap",
        ),
    ],
)
def test_icon_with_buttons_and_no_text_keeps_every_button(
    children: list[DesignNode], buttons: list[str]
) -> None:
    """Every button follows the icon, even when the icon is level with the gap between two."""
    assert _callout_section(children).section_type == EmailSectionType.CONTENT
    _assert_stacked(_convert(children), [_ICON, *buttons])


# ── Reading order beside an icon ────────────────────────────────


def test_centred_heading_above_a_wider_body_is_read_first() -> None:
    """T4: stacked lines beside a tall icon read top to bottom, not by left edge."""
    children = [
        _icon(size=64),
        _text(_HEADING, 4, x=190, w=220, align="center"),
        _text(_BODY, 36, x=130, w=340, h=20, align="center"),
    ]
    _assert_stacked(_convert(_column(children)), [_ICON, _HEADING, _BODY])


def test_label_box_spanning_its_arrow_stays_before_it() -> None:
    """T4 guard: an arrow drawn over its label's box, 2px higher, still follows the label."""
    label = _text(_HEADING, 2, x=24, w=300, h=46)
    section = _callout_section(_column([label, _icon(0, x=250, size=20)]))
    assert [row.node_ids for row in section.content_rows] == [(label.id, "icon")]


def test_each_arrow_of_a_flat_link_list_stays_in_its_labels_row() -> None:
    """T4 guard: the widest label's arrow, right of every label, is not beside the whole list."""
    rows = [
        (
            _text(words, 60 * k, w=w, h=46),
            _icon(60 * k + 13, x=24 + w, size=20, node_id=f"arrow{k}"),
        )
        for k, (words, w) in enumerate(((_HEADING, 100.0), (_BODY, 200.0), (_THIRD, 100.0)))
    ]
    section = _callout_section(_column([node for row in rows for node in row]))
    assert [row.node_ids for row in section.content_rows] == [(a.id, b.id) for a, b in rows]


@pytest.mark.parametrize(
    ("name", "section_type", "words", "arrow_on"),
    [
        pytest.param(
            "mj-section",
            EmailSectionType.CONTENT,
            ["Jackets", "Trousers", "Boots", "Tents", "Repairs"],
            2,
            id="five-links",
        ),
        pytest.param(
            "navigation",
            EmailSectionType.NAV,
            ["Jackets", "Trousers", "Boots"],
            1,
            id="nav-three-links",
        ),
    ],
)
def test_one_arrow_in_a_flat_link_list_stays_in_its_labels_row(
    name: str, section_type: EmailSectionType, words: list[str], arrow_on: int
) -> None:
    """R3 guard: an arrow level with one link is that link's, not the whole list's."""
    labels = [_text(w, 60 * k, w=100, h=46) for k, w in enumerate(words)]
    arrow = _icon(60 * arrow_on + 13, x=130, size=20)
    section = _callout_section(_column([*labels, arrow]), name=name)
    assert section.section_type == section_type
    expected = [(n.id, "icon") if k == arrow_on else (n.id,) for k, n in enumerate(labels)]
    assert [row.node_ids for row in section.content_rows] == expected


@pytest.mark.parametrize("icon_on", ["left", "right"])
@pytest.mark.parametrize(
    ("shape", "below"),
    [
        pytest.param("own-columns", [], id="own-columns-centred"),
        pytest.param("text-column", [], id="R1-bare-icon-three-lines"),
        pytest.param("one-column", [_BUTTON], id="R2-in-column-button-below"),
    ],
)
def test_icon_beside_a_stack_is_never_between_its_lines(
    shape: str, below: list[str], icon_on: str
) -> None:
    """T4b, R1, R2: read before the texts on its left, after them (not the button) on its right."""
    x = 58.0 if icon_on == "left" else 24.0
    boxes = {_HEADING: (0, 24), _BODY: (28, 20), _THIRD: (52, 20)}
    stack = [_text(words, y, x=x, w=500, h=h) for words, (y, h) in boxes.items()]
    icon = _icon(24, x=24 if icon_on == "left" else 542)
    if shape == "own-columns":
        children = _side_by_side(24, stack, icon_on=icon_on)
    elif shape == "text-column":
        children = [icon, _frame("stack", "mj-column", stack, x=x, w=518, layout_mode="VERTICAL")]
    else:
        children = _column([icon, *stack, *(_button(label, 90) for label in below)])
    expected = [_ICON, *boxes] if icon_on == "left" else [*boxes, _ICON]
    _assert_stacked(_convert(children), [*expected, *below])


@pytest.mark.parametrize("icon_on", ["left", "right"])
@pytest.mark.parametrize(
    ("lines", "buttons", "icon_y"),
    [
        pytest.param(3, {_BUTTON: 82, _BUTTON_2: 132}, 74, id="level-with-first-button"),
        pytest.param(2, {_BUTTON: 84}, 50, id="in-gap-above-button"),
        pytest.param(1, {_BUTTON: 36}, 26, id="one-text-level-with-button"),
        pytest.param(1, {_BUTTON: 70}, 43, id="one-text-in-gap-above-button"),
        pytest.param(1, {_BUTTON: 36, _BUTTON_2: 86}, 51, id="one-text-two-buttons"),
    ],
)
def test_icon_centred_on_texts_and_buttons_is_read_with_the_texts(
    lines: int, buttons: dict[str, float], icon_y: float, icon_on: str
) -> None:
    """An icon centred on the whole block, so below its last text, still goes with the texts."""
    x = 58.0 if icon_on == "left" else 24.0
    boxes = [(_HEADING, 0, 24), (_BODY, 28, 20), (_THIRD, 52, 20)][:lines]
    stack = [_text(words, y, x=x, w=500, h=h) for words, y, h in boxes]
    stack += [_button(label, y, x=x) for label, y in buttons.items()]
    texts = [words for words, _, _ in boxes]
    expected = [_ICON, *texts] if icon_on == "left" else [*texts, _ICON]
    children = _side_by_side(icon_y, stack, icon_on=icon_on, h=max(buttons.values()) + 40)
    _assert_stacked(_convert(children), [*expected, *buttons])


@pytest.mark.parametrize(
    ("children", "expected"),
    [
        pytest.param(
            [
                _icon(size=64),
                _text(_HEADING, 20, x=100, w=476),
                _button(_BUTTON, 80, w=70),
            ],
            [_ICON, _HEADING, _BUTTON],
            id="tall-icon-one-text",
        ),
        pytest.param(
            [
                _icon(size=64),
                _text(_HEADING, 12, x=100, w=476),
                _text(_BODY, 40, x=100, w=476),
                _button(_BUTTON, 72, w=70),
            ],
            [_ICON, _HEADING, _BODY, _BUTTON],
            id="tall-icon-two-texts",
        ),
        pytest.param(
            [_text(_HEADING, 0, x=300, w=276), _icon(40), _button(_BUTTON, 72)],
            [_HEADING, _ICON, _BUTTON],
            id="icon-above-button",
        ),
        pytest.param(
            [
                _text(_HEADING, 0, x=300, w=276),
                _button(_BUTTON, 32),
                _icon(80),
                _button(_BUTTON_2, 112),
            ],
            [_HEADING, _BUTTON, _ICON, _BUTTON_2],
            id="icon-between-buttons",
        ),
        pytest.param(
            [
                _icon(26),
                _text(_HEADING, 0, x=58, w=500),
                _button(_BUTTON, 36, x=58),
                _button(_BUTTON_2, 90),
            ],
            [_ICON, _HEADING, _BUTTON, _BUTTON_2],
            id="icon-left-second-button-under-it",
        ),
        pytest.param(
            [
                _text(_HEADING, 0, w=400),
                _icon(26, x=540),
                _button(_BUTTON, 36),
                _button(_BUTTON_2, 90, w=552),
            ],
            [_HEADING, _ICON, _BUTTON, _BUTTON_2],
            id="icon-right-second-button-under-it",
        ),
        pytest.param(
            [_icon(x=60), _button(_BUTTON, 34, w=100), _text(_HEADING, 10, x=150, w=400, h=60)],
            [_ICON, _BUTTON, _HEADING],
            id="icon-over-button-left-of-text",
        ),
        pytest.param(
            [
                _text(_HEADING, 0, w=380, h=48),
                _text(_BODY, 60, w=380, h=48),
                _button(_BUTTON, 10, x=500, w=70),
                _icon(70, x=500),
            ],
            [_HEADING, _BODY, _BUTTON, _ICON],
            id="button-over-icon-right-of-texts",
        ),
        pytest.param(
            [
                _frame(
                    "row",
                    "mj-row",
                    [
                        _frame(
                            "left",
                            "mj-text-Frame",
                            [
                                _text(words, 28 * k, w=368, h=20)
                                for k, words in enumerate((_HEADING, _BODY, _THIRD))
                            ],
                            x=24,
                            w=368,
                            h=76,
                            layout_mode="VERTICAL",
                        ),
                        _frame(
                            "right",
                            "mj-image-Frame",
                            [_icon(x=416, size=48), _button(_BUTTON, 60, x=416)],
                            x=416,
                            w=160,
                            h=100,
                            layout_mode="VERTICAL",
                        ),
                    ],
                    x=24,
                    w=552,
                    h=100,
                    layout_mode="HORIZONTAL",
                )
            ],
            [_HEADING, _BODY, _THIRD, _ICON, _BUTTON],
            id="icon-over-button-in-a-frame-right-of-texts",
        ),
    ],
)
def test_icon_and_the_buttons_around_it_are_each_read_in_their_place(
    children: list[DesignNode], expected: list[str]
) -> None:
    """An icon and the buttons around it are each read in their own place among the texts."""
    _assert_stacked(_convert(_column(children)), expected)


def test_button_beside_a_stack_is_read_after_it() -> None:
    """R7: a button right of the texts, level with the middle one, follows them all."""
    boxes = [(_HEADING, 0, 40), (_BODY, 48, 48), (_THIRD, 104, 40)]
    stack = [_text(words, y, x=58, w=342, h=h) for words, y, h in boxes]
    (group,) = _side_by_side(60, stack)
    group = dataclasses.replace(group, children=[*group.children, _button(_BUTTON, 52, x=420)])
    _assert_stacked(_convert([group]), [_ICON, _HEADING, _BODY, _THIRD, _BUTTON])


@pytest.mark.parametrize(
    ("stack", "expected"),
    [
        pytest.param(
            [_text(_HEADING, 40, x=190, w=220, h=28), _text(_BODY, 64, x=130, w=340)],
            [_HEADING, _BODY],
            id="heading-body",
        ),
        pytest.param(
            [
                _text(_HEADING, 40, x=190, w=220),
                _text(_BODY, 72, x=190, w=220),
                _button(_BUTTON, 92, x=150, w=300),
            ],
            [_HEADING, _BODY, _BUTTON],
            id="body-button",
        ),
        pytest.param(
            [_text(_HEADING, 22, x=190, w=220), _text(_BODY, 60, x=130, w=340)],
            [_HEADING, _BODY],
            id="icon-heading",
        ),
    ],
)
def test_centred_boxes_that_overlap_slightly_read_top_to_bottom(
    stack: list[DesignNode], expected: list[str]
) -> None:
    """R6: a few pixels of overlap between stacked boxes do not make them one row."""
    _assert_stacked(_convert(_column([_icon(x=288), *stack])), [_ICON, *expected])


def test_icon_in_the_last_lines_row_stays_with_that_line() -> None:
    """T4b: an icon in the last line's row is read there, though it is left of every line."""
    row = _frame(
        "row",
        "mj-text-Frame",
        [_icon(56), _text(_THIRD, 58, x=58, w=518, h=20)],
        x=24,
        y=56,
        w=552,
        h=24,
        layout_mode="HORIZONTAL",
    )
    lines = [_text(_HEADING, 0, x=58, w=518), _text(_BODY, 28, x=58, w=518, h=20)]
    _assert_stacked(_convert(_column([*lines, row])), [_HEADING, _BODY, _ICON, _THIRD])


def test_icon_in_a_buttons_row_stays_with_that_button() -> None:
    """An icon that starts a button's row is not read before a text above and right of both."""
    row = _frame(
        "row",
        "mj-row",
        [_icon(40, x=100), _button(_BUTTON, 32, x=130, w=50)],
        x=100,
        y=32,
        w=80,
        h=40,
        layout_mode="HORIZONTAL",
    )
    children = _column([_text(_HEADING, 0, x=190, w=220), row])
    _assert_stacked(_convert(children), [_HEADING, _ICON, _BUTTON])


def test_icon_beside_four_lines_loses_none() -> None:
    """T4c guard: an icon centred on one of four lines; every line and the icon are shown."""
    stack = [
        _text(_HEADING, 0, x=58, w=518, h=24),
        _text(_BODY, 28, x=58, w=518, h=40),
        _text(_THIRD, 72, x=58, w=518, h=16),
        _text(_FOURTH, 92, x=58, w=518, h=16),
    ]
    shown = [name for name, _ in _pieces(_convert(_side_by_side(42, stack)))]
    assert sorted(shown) == sorted([_ICON, _HEADING, _BODY, _THIRD, _FOURTH])


# ── Colours and styles ──────────────────────────────────────────


def test_section_fill_and_button_colours_stay_apart() -> None:
    """T5: each button keeps its own colours and the section its own fill."""
    buttons = {_BUTTON: ("#aa1100", "#ffeedd"), _BUTTON_2: ("#0044aa", "#ddeeff")}
    stack = [
        _button(label, 80 + 50 * i, fill=fill.upper(), label_colour=colour.upper())
        for i, (label, (fill, colour)) in enumerate(buttons.items())
    ]
    root = _convert(_column([_icon(), _text(_HEADING, 40), *stack]), fill="#F4F4F4")

    links = {(a.text_content() or "").strip(): _style(a) for a in root.iter("a")}
    shown = {
        label: (links[label].get("background-color"), links[label].get("color"))
        for label in buttons
        if label in links
    }
    assert shown == buttons

    tables = root.xpath(".//table[@role='presentation']")
    assert tables
    surface = (_style(tables[0]).get("background-color"), (tables[0].get("bgcolor") or "").lower())
    assert surface == ("#f4f4f4", "#f4f4f4")


@pytest.mark.parametrize(("align", "icon_x"), [("left", 24.0), ("center", 288.0), ("right", 552.0)])
def test_texts_keep_their_styles_and_the_icon_their_alignment(align: str, icon_x: float) -> None:
    """T7: size, weight, colour and alignment per text; the icon is aligned with them."""
    lines = {_HEADING: 40, _BODY: 68, _THIRD: 96}
    stack = [_text(words, y, align=align) for words, y in lines.items()]
    root = _convert(_column([_icon(x=icon_x), *stack]))
    for words in lines:
        size, weight, colour = _STYLES[words]
        style = _style(_cell_of(root, words))
        found = [style.get(p) for p in ("font-size", "font-weight", "color", "text-align")]
        assert found == [f"{size:.0f}px", str(weight), colour, align], words
    assert _cell_of(root, _ICON).get("align") == align


# ── Routing ─────────────────────────────────────────────────────


def _images(count: int) -> list[ImagePlaceholder]:
    return [ImagePlaceholder(f"i{n}", "mj-image", width=48, height=48) for n in range(count)]


def _texts(*contents: str) -> list[TextBlock]:
    return [TextBlock(f"t{n}", words, font_size=16.0) for n, words in enumerate(contents)]


def test_two_icons_with_two_labels_fill_both_columns() -> None:
    """T6 guard: the template's own shape keeps its icon + heading pairs."""
    section = EmailSection(
        EmailSectionType.CONTENT, "s", "s", images=_images(2), texts=_texts(_HEADING, _BODY)
    )
    values = {fill.slot_id: fill.value for fill in _build_slot_fills("col-icon", section, 600)}
    assert values == {
        "icon_1_url": "/api/v1/design-sync/assets/i0.png",
        "icon_2_url": "/api/v1/design-sync/assets/i1.png",
        "heading_1": _HEADING,
        "heading_2": _BODY,
    }


def test_tree_path_gets_the_whole_callout() -> None:
    """T8: the tree path receives icon, texts and button as HTML."""
    section = _callout_section(
        _column([_icon(), _text(_HEADING, 40), _text(_BODY, 68), _button(_BUTTON, 100)])
    )
    match = match_section(section, 1)
    assert match.component_slug == "td"
    assert [(f.slot_id, f.slot_type) for f in match.slot_fills] == [("content", "attr")]
    value = _fill_to_slot_value(match.slot_fills[0], section)
    assert isinstance(value, HtmlSlot)
    for piece in ("/icon.png", _HEADING, _BODY, _BUTTON):
        assert piece in value.html


async def test_vlm_col_icon_is_refused_when_it_cannot_hold_the_section() -> None:
    """T9: a VLM answer that would drop content leaves the original match in place."""
    section = EmailSection(
        EmailSectionType.CONTENT, "s", "s", images=_images(2), texts=_texts(_HEADING, _BODY, _THIRD)
    )
    settings = type("S", (), {"design_sync": type("DS", (), {"vlm_fallback_enabled": True})()})()
    vlm = AsyncMock(return_value=VLMClassificationResult(component_type="col-icon", confidence=0.9))
    with (
        patch("app.core.config.get_settings", return_value=settings),
        patch("app.design_sync.vlm_classifier.vlm_classify_section", vlm),
    ):
        match = await match_section_with_vlm_fallback(
            section, 0, screenshot=b"png", candidate_types=["col-icon", "text-block"]
        )
    vlm.assert_awaited_once()
    assert match.component_slug == "text-block"
    assert match == match_section(section, 0)


# ── Sample text ─────────────────────────────────────────────────


def test_sample_text_does_not_push_out_the_real_text() -> None:
    """T10: a real text after two sample texts is still shown."""
    stack = [_text(_SAMPLE, 40), _text(_SAMPLE_2, 68), _text(_HEADING, 96)]
    shown = [name for name, _ in _pieces(_convert(_column([_icon(), *stack])))]
    assert shown.count(_HEADING) == 1


@pytest.mark.parametrize(
    "words",
    [
        pytest.param([_SAMPLE_PHRASE, _BUTTON], id="heading-button"),
        pytest.param([_SAMPLE_PHRASE, _BODY, _BUTTON], id="heading-body-button"),
        pytest.param([_HEADING, _SAMPLE_WORD, _BUTTON], id="body-button"),
        pytest.param([_SAMPLE_PHRASE, _BODY], id="heading"),
        pytest.param([_HEADING, _SAMPLE_WORD], id="body"),
        pytest.param([_HEADING, _LOREM_COPY], id="lorem-ipsum-mid-sentence"),
    ],
)
def test_real_copy_containing_a_sample_phrase_is_kept_in_place(words: list[str]) -> None:
    """R4: a sentence that merely contains a sample phrase is real copy, shown where it is drawn."""
    stack = [
        _button(item, 44 + 28 * k) if item == _BUTTON else _text(item, 40 + 28 * k)
        for k, item in enumerate(words)
    ]
    _assert_stacked(_convert(_column([_icon(), *stack])), [_ICON, *words])
