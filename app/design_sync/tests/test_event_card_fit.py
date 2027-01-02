"""The event-card template is for events, and a text section that loses it stays whole.

Written from the specification (T1-T10), before the change. Designs are minimal Figma
trees with real geometry that go through the stored document and the full conversion;
T10 reads the real designs. Assertions read the parsed email.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import re
from pathlib import Path
from typing import Any

import pytest
from bs4 import BeautifulSoup, Tag

from app.design_sync.component_matcher import ComponentMatch, SlotFill
from app.design_sync.component_renderer import ComponentRenderer, _expand_padding_shorthand
from app.design_sync.converter_service import ConversionResult, DesignConverterService
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import EmailSection, EmailSectionType
from app.design_sync.protocol import DesignNode, ExtractedTokens
from app.design_sync.tests.regression_runner import run_case_conversion
from app.design_sync.tests.test_button_icon_exclusion import _filler, _image, _page, _text
from app.design_sync.tests.test_snapshot_regression import _DEBUG_DIR
from app.design_sync.tests.test_stacked_link_list import _frame
from app.design_sync.tests.test_style_runs import _cell, _dark_colour, _parse
from app.design_sync.tests.test_unfilled_buttons import (
    _assert_unfilled,
    _attr,
    _buttons,
    _decls,
    _label_colour,
    _needs_corpus,
    _vml_label_colour,
)
from app.design_sync.tests.test_vml_button_paths import _button_node, browser_view

_SEED = Path(__file__).resolve().parents[3] / "email-templates/components/event-card.html"
_RED, _CREAM = "#AA1733", "#F7F0E4"
_TOP = 200.0  # where the section under test starts

_HEADING = "The Holiday Countdown"
_DATED = "Only three sleeps left! Our menu returns on June 12 with seasonal classics."
_CTA = "Peek inside"


# ── Figma input ──


def _copy(node_id: str, content: str, size: float = 16.0) -> DesignNode:
    """A text with no line height, so the fallback gap is 1.2 x its size (19px at 16px)."""
    return dataclasses.replace(_text(node_id, content, font_size=size), text_color=_CREAM)


def _cta(width: float = 200, label: str = _CTA, node_id: str = "go") -> DesignNode:
    button = _button_node(node_id, label, fill=None, stroke=_CREAM, weight=1, text_color=_CREAM)
    return dataclasses.replace(button, width=width, height=40)


def _stack(
    *items: tuple[float, DesignNode],
    framed: bool = False,
    left: float = 0,
    width: float = 600,
    button_x: float = 0,
) -> list[DesignNode]:
    """Each node *gap* px below the one before; ``framed`` gives each a frame of its own.

    Texts are as wide as the content box, a button starts ``button_x`` px into it.
    """
    placed: list[DesignNode] = []
    y = _TOP
    for gap, node in items:
        y += gap
        height, node_width = node.height, node.width
        assert height is not None and node_width is not None
        x = left + button_x
        if node.name == "mj-text":
            x, node_width = left, width
        node = dataclasses.replace(node, x=x, y=y, width=node_width)
        if framed:
            name = f"{node.name}-Frame"
            node = _frame(f"{node.id}-f", name, x=left, y=y, w=width, h=height, children=[node])
        placed.append(node)
        y += height
    return placed


def _in_one_column(*items: tuple[float, DesignNode], width: float = 600) -> DesignNode:
    """A section with one column frame, so the analyser records no content groups."""
    nodes = _stack(*items, width=width)
    column = _frame("col", "mj-column", y=_TOP, w=width, h=400, children=nodes)
    return _section([column])


def _column_of(*nodes: DesignNode) -> DesignNode:
    return _in_one_column(*((18.0, node) for node in nodes))


def _section(children: list[DesignNode], **padding: float) -> DesignNode:
    return _frame(
        "target",
        "mj-section",
        y=_TOP,
        w=600,
        h=400,
        children=children,
        layout_mode="VERTICAL",
        **padding,
    )


def _promo(*, button_x: float = 0, button_w: float = 200, **padding: float) -> DesignNode:
    """T1: heading, 18px, a paragraph with a date in it, 26px, an outlined button."""
    padding = {"padding_right": 24, "padding_left": 0, **padding}
    left = padding["padding_left"]
    return _section(
        _stack(
            (0, _copy("h", _HEADING, 40)),
            (18, _copy("p", _DATED)),
            (26, _cta(button_w)),
            framed=True,
            left=left,
            width=600 - left - padding["padding_right"],
            button_x=button_x,
        ),
        **padding,
    )


def _store(target: DesignNode, band_fill: str | None = _RED) -> dict[str, Any]:
    """The stored document of an email with *target* on a red band, as the real promo has it.

    Without a fill there is no band: the section lies on the email's own surface.
    """
    first, after, last = (
        _filler(node_id, y, name="mj-section")
        for node_id, y in (("f0", 0), ("f2", 600), ("f3", 700))
    )
    band = _frame("band", "mj-wrapper", y=_TOP, w=600, h=500, children=[target, after])
    filled = [dataclasses.replace(band, fill_color=band_fill)] if band_fill else [target, after]
    page = _page(first, *filled, last)
    stored = EmailDesignDocument.from_legacy(page, ExtractedTokens()).to_json()
    loaded: dict[str, Any] = json.loads(json.dumps(stored))
    return loaded


def _stored_target(stored: dict[str, Any]) -> dict[str, Any]:
    section: dict[str, Any] = next(s for s in stored["sections"] if s["id"] == "target")
    return section


# ── Reading the email ──


@dataclasses.dataclass(frozen=True)
class _Built:
    """One section of the email: its template, its markup and what browsers show of it."""

    slug: str
    markup: str

    @functools.cached_property
    def root(self) -> BeautifulSoup:
        return BeautifulSoup(browser_view(self.markup), "html.parser")

    @property
    def shown(self) -> str:
        return _words(self.root)

    def cell(self, text: str) -> Tag:
        """The innermost cell that holds *text* and nothing else."""
        cells = [td for td in self.root.find_all("td") if _words(td) == text]
        assert cells, f"{text!r} has no cell of its own in: {self.shown}"
        return cells[-1]


def _words(el: Tag) -> str:
    return " ".join(el.get_text(" ").split())


def _built(result: ConversionResult, node_id: str) -> _Built:
    index = result.section_node_ids.index(node_id)
    name = f"section:section_{index}"
    (markup,) = re.findall(rf"<!-- {name} -->(.*?)<!-- /{name} -->", result.html, re.DOTALL)
    return _Built(result.section_templates[index], markup)


def _convert_stored(stored: dict[str, Any]) -> _Built:
    document = EmailDesignDocument.from_json(stored)
    return _built(DesignConverterService().convert_document(document), "target")


def _convert(target: DesignNode) -> _Built:
    return _convert_stored(_store(target))


def _assert_all_in_order(built: _Built, *texts: str) -> None:
    """Every text once, top to bottom as designed."""
    assert {t: built.shown.count(t) for t in texts} == dict.fromkeys(texts, 1), built.shown
    places = [built.shown.index(t) for t in texts]
    assert places == sorted(places), f"out of order: {built.shown}"


def _assert_nothing_lost(built: _Built, *texts: str) -> None:
    missing = [t for t in texts if t not in built.shown]
    assert missing == [], f"lost from {built.slug}: {built.shown}"


def _padding(td: Tag) -> dict[str, float]:
    sides: dict[str, float] = {"top": 0, "right": 0, "bottom": 0, "left": 0}
    for prop, value in _decls(_attr(td, "style")):
        if prop == "padding":
            expanded = _expand_padding_shorthand(value)
            assert expanded is not None, value
            sides = dict(zip(sides, expanded, strict=True))
        elif prop.startswith("padding-"):
            sides[prop.removeprefix("padding-")] = float(value.removesuffix("px"))
    return sides


def _inset(td: Tag, side: str) -> float:
    """What the cell and the cells around it add up to on one side."""
    around = [el for el in td.parents if el.name == "td"]
    return sum(_padding(el)[side] for el in (td, *around))


def _gap(upper: Tag, lower: Tag) -> float:
    """The padding between two cells, whichever cells around them carry it."""
    below = [
        el for el in (upper, *upper.parents) if el.name == "td" and lower not in el.descendants
    ]
    above = [
        el for el in (lower, *lower.parents) if el.name == "td" and upper not in el.descendants
    ]
    return sum(_padding(el)["bottom"] for el in below) + sum(_padding(el)["top"] for el in above)


def _button_cell(built: _Built, label: str = _CTA) -> Tag:
    cell = _buttons(built.markup)[label].twin.find_parent("td")
    assert isinstance(cell, Tag)
    return cell


def _gap_above_button(cell: Tag) -> float:
    """The row above the button row's bottom padding plus the button row's top padding."""
    row = cell.find_parent("tr")
    assert isinstance(row, Tag)
    above = row.find_previous_sibling("tr")
    assert isinstance(above, Tag), "no row above the button row"
    above_cells = above.find_all("td", recursive=False)
    assert above_cells, "row above the button row has no cell"
    return _padding(above_cells[-1])["bottom"] + _padding(cell)["top"]


# ── T1, T2, T9: a promo with a date in its copy ──


def test_promo_with_a_date_in_its_copy_is_a_text_section() -> None:
    """T1: each part once, in the design's order, spaced and aligned as designed."""
    stored = _store(_promo())
    assert len(_stored_target(stored)["child_content_groups"]) == 3, "precondition"
    built = _convert_stored(stored)
    assert built.slug == "text-block"
    _assert_all_in_order(built, _HEADING, _DATED, _CTA)
    heading, copy, button = built.cell(_HEADING), built.cell(_DATED), _button_cell(built)
    assert _padding(heading)["bottom"] + _padding(copy)["top"] == 18
    # Contract changed (padding placed by structure): the body keeps its own bottom,
    # so the design's 26px is the body bottom plus the button row top.
    assert _gap_above_button(button) == 26
    assert _attr(button, "align") == "left"
    assert _inset(button, "left") == _inset(copy, "left") == 0
    _assert_unfilled(
        _buttons(built.markup)[_CTA], label=_CREAM.lower(), outline=("1px", _CREAM.lower())
    )


def test_promo_in_one_column_frame_is_a_text_section() -> None:
    """T1, flat: the same content when the analyser records no content groups."""
    target = _in_one_column((0, _copy("h", _HEADING, 40)), (18, _copy("p", _DATED)), (26, _cta()))
    stored = _store(target)
    assert not _stored_target(stored).get("child_content_groups"), "precondition"
    built = _convert_stored(stored)
    assert built.slug == "text-block"
    _assert_all_in_order(built, _HEADING, _DATED, _CTA)


@pytest.mark.parametrize("bottom", [10, 40], ids=["part-of-the-gap", "more-than-the-gap"])
def test_button_row_counts_the_sections_padding(bottom: float) -> None:
    """T1, padded: the gap above the button is the design's 26; the section's bottom
    padding and sides are the button row's.

    Contract changed: section padding placed by structure, not first cell. The
    section bottom sits on the last row (the button row), no longer on the cell
    above it, so it is no longer part of the gap above the button.
    """
    built = _convert(_promo(padding_left=20, padding_bottom=bottom))
    assert built.slug == "text-block"
    cell = _button_cell(built)
    padding = _padding(cell)
    assert _gap_above_button(cell) == 26
    assert (padding["bottom"], padding["right"], padding["left"]) == (bottom, 24, 20)


@pytest.mark.parametrize(
    ("button_x", "button_w", "align"),
    [
        pytest.param(188, 200, "center", id="centred"),
        pytest.param(376, 200, "right", id="right"),
        pytest.param(0, 576, "center", id="place-unknown"),
    ],
)
def test_button_row_takes_the_designs_side(button_x: float, button_w: float, align: str) -> None:
    """T2: the design's side; a button that fills its frame has none and is centred."""
    stored = _store(_promo(button_x=button_x, button_w=button_w))
    (button,) = _stored_target(stored)["buttons"]
    assert button.get("align") == (None if button_w == 576 else align), "precondition"
    built = _convert_stored(stored)
    assert built.slug == "text-block"
    assert _attr(_button_cell(built), "align") == align


def test_old_document_without_rows_keeps_a_gap_above_the_button() -> None:
    """T9: a document stored without visual rows gets 24px, not 0."""
    stored = _store(_promo())
    assert _stored_target(stored)["content_rows"], "precondition"
    for section in stored["sections"]:
        section.pop("content_rows", None)
    built = _convert_stored(stored)
    assert built.slug == "text-block"
    # Contract changed (padding placed by structure): the body above keeps its own
    # bottom, so the 24px is the body bottom plus the button row top.
    assert _gap_above_button(_button_cell(built)) == 24


# ── Text under the button ──

_SMALL_PRINT = "Offer ends November 6. Terms and conditions apply."


def _small_print_items(*image: DesignNode) -> list[tuple[float, DesignNode]]:
    """Heading, paragraph, 26px, the button, 20px, small print; *image* on top."""
    copy = [_copy("h", _HEADING, 40), _copy("p", _DATED)]
    items = [(18.0, node) for node in (*image, *copy)]
    return [*items, (26.0, _cta()), (20.0, _copy("s", _SMALL_PRINT, 12))]


@pytest.mark.parametrize(
    ("target", "groups", "images"),
    [
        pytest.param(_section(_stack(*_small_print_items(), framed=True)), 4, 0, id="framed"),
        pytest.param(_in_one_column(*_small_print_items()), 0, 0, id="one-column"),
        pytest.param(
            _in_one_column(*_small_print_items(_image("img", w=120, h=90, name="mj-image"))),
            0,
            1,
            id="small-image",
        ),
    ],
)
def test_small_print_stays_under_the_button(target: DesignNode, groups: int, images: int) -> None:
    """The button keeps its place between the texts, its side and the gaps around it."""
    stored = _store(target)
    assert len(_stored_target(stored).get("child_content_groups") or []) == groups, "precondition"
    built = _convert_stored(stored)
    _assert_all_in_order(built, _HEADING, _DATED, _CTA, _SMALL_PRINT)
    assert len(built.root.find_all("img", attrs={"data-node-id": "img"})) == images
    copy, button, small = (built.cell(text) for text in (_DATED, _CTA, _SMALL_PRINT))
    assert (_gap(copy, button), _gap(button, small)) == (26, 20)
    assert _attr(_button_cell(built), "align") == "left"


@pytest.mark.parametrize("picture", [False, True], ids=["text-only", "small-image"])
def test_button_right_under_the_heading_keeps_its_gaps(picture: bool) -> None:
    """With no paragraph between them, the heading's own cell is the one above the button."""
    image = [_image("img", w=120, h=90, name="mj-image")] if picture else []
    items = [(gap, node) for gap, node in _small_print_items(*image) if node.id != "p"]
    built = _convert(_in_one_column(*items))
    _assert_all_in_order(built, _HEADING, _CTA, _SMALL_PRINT)
    heading, button, small = (built.cell(text) for text in (_HEADING, _CTA, _SMALL_PRINT))
    assert (_gap(heading, button), _gap(button, small)) == (26, 20)


def _text_style(el: Tag) -> list[str | None]:
    """What the element shows: for each property the nearest value, its own first."""
    styles = [dict(_decls(_attr(up, "style"))) for up in (el, *el.parents)]
    wanted = ("line-height", "letter-spacing", "text-transform")
    return [next((style[prop] for style in styles if prop in style), None) for prop in wanted]


def test_button_among_the_texts_does_not_take_their_style() -> None:
    """The copy's line height would make the 40px button 48px tall."""
    copy_style: dict[str, Any] = {"line_height_px": 48.0, "letter_spacing_px": 2.0}
    copy_style["text_transform"] = "uppercase"
    nodes = [_copy("h", _HEADING, 40), _copy("p", _DATED), _cta(), _copy("s", _SMALL_PRINT)]
    styled = [dataclasses.replace(n, **copy_style) if n.text_content else n for n in nodes]
    built = _convert(_column_of(*styled))
    assert _text_style(built.cell(_DATED)) == ["48px", "2.00px", "uppercase"], "precondition"
    link = built.cell(_CTA).find("a")
    assert isinstance(link, Tag)
    assert _text_style(link) == ["normal", "normal", "none"]


@pytest.mark.parametrize("button", [False, True], ids=["no-button", "button"])
def test_narrow_column_keeps_the_designs_order(button: bool) -> None:
    """The template's own painted button box is not left behind empty."""
    image = _image("img", w=120, h=90, name="mj-image")
    items = [(gap, node) for gap, node in _small_print_items(image) if button or node.id != "go"]
    built = _convert(_in_one_column(*items, width=300))
    assert built.slug == "editorial-2"
    _assert_all_in_order(built, _HEADING, _DATED, *([_CTA] if button else []), _SMALL_PRINT)
    assert len(built.root.select('img[src*="img.png"]')) == 1
    assert [box for box in built.root.select("table.cta") if not box.find("a")] == []
    if button:
        copy, link, small = (built.cell(text) for text in (_DATED, _CTA, _SMALL_PRINT))
        assert (_gap(copy, link), _gap(link, small)) == (26, 20)


def test_copy_beside_a_tall_image_keeps_the_designs_order() -> None:
    """Beside more than three texts the image makes one row of everything, the button included."""
    image = dataclasses.replace(_image("img", w=120, h=300, name="mj-image"), x=0, y=_TOP)
    items = _small_print_items()
    items.insert(2, (18.0, _copy("p2", _PLAIN)))
    nodes = [image, *_stack(*items, left=140, width=460)]
    column = _frame("col", "mj-column", y=_TOP, w=600, h=400, children=nodes)
    stored = _store(_section([column]))
    rows = [row["ids"] for row in _stored_target(stored)["content_rows"]]
    assert rows == [["img", "h", "p", "p2", "go", "s"]], "precondition: one row"
    built = _convert_stored(stored)
    assert built.slug == "article-card"
    _assert_all_in_order(built, _HEADING, _DATED, _PLAIN, _CTA, _SMALL_PRINT)


def test_outlined_button_without_a_label_colour_gets_a_dark_label() -> None:
    """White fill and a stroke: a white label could not be read."""
    button = _button_node("go", _CTA, fill="#FFFFFF", stroke=_CREAM, weight=1, text_color=None)
    copy = [_copy("h", _HEADING, 40), _copy("p", _DATED)]
    stored = _store(_column_of(*copy, button, _copy("s", _SMALL_PRINT, 12)))
    assert not _stored_target(stored)["buttons"][0].get("text_color"), "precondition"
    shown = _buttons(_convert_stored(stored).markup)[_CTA]
    assert (_label_colour(shown), _vml_label_colour(shown)) == ("#1a1a1a", "#1a1a1a")


def test_text_between_two_buttons_stays_there() -> None:
    """Each button keeps its own place."""
    between, second = "Or come and see us in the evening.", "Book a table"
    built = _convert(
        _column_of(
            _copy("h", _HEADING, 40),
            _copy("p", _DATED),
            _cta(),
            _copy("b", between),
            _cta(label=second, node_id="go2"),
        )
    )
    _assert_all_in_order(built, _HEADING, _DATED, _CTA, between, second)


def test_button_above_the_copy_stays_there() -> None:
    """A button that opens the section is not moved under its texts."""
    built = _convert(_column_of(_cta(), _copy("h", _HEADING, 40), _copy("p", _DATED)))
    _assert_all_in_order(built, _CTA, _HEADING, _DATED)


# ── T3, T4: events ──

# Over 30 characters: the analyser calls four shorter texts, a button label included, a menu.
_NAME = "Summer meetup for the whole design team"
_DATE, _TIME = "Date: June 12, 2026", "Time: 9:30am - 6:30pm"
_PLACE, _MORE = "Location: 12 High Street", "Talks, workshops and a shared lunch."


def _event(*details: str, button: bool) -> DesignNode:
    lines = [(16.0, _copy(f"d{i}", text)) for i, text in enumerate(details)]
    end = [(26.0, _cta())] if button else []
    return _in_one_column((0, _copy("h", _NAME, 40)), *lines, *end)


def test_event_keeps_its_template() -> None:
    """T3: a name with date, time and place; each text in a cell of its own."""
    built = _convert(_event(_DATE, _TIME, _PLACE, button=False))
    assert built.slug == "event-card"
    cells = [built.cell(text) for text in (_NAME, _DATE, _TIME, _PLACE)]
    assert len({id(cell) for cell in cells}) == 4


@pytest.mark.parametrize(
    "details",
    [
        pytest.param([_TIME, _PLACE], id="no-date"),
        pytest.param([_DATE, _MORE], id="no-location"),
        pytest.param([_DATE, _PLACE], id="no-description"),
    ],
)
def test_event_has_no_row_for_what_it_lacks(details: list[str]) -> None:
    """T4: every row of the card shows something, and nothing of the template's sample."""
    built = _convert(_event(*details, button=True))
    assert built.slug == "event-card"
    _assert_nothing_lost(built, _NAME, *details, _CTA)
    card = built.cell(_NAME).find_parent("table")
    assert isinstance(card, Tag)
    rows = [_words(row) for row in card.find_all("tr", recursive=False)]
    assert all(rows), f"an empty row: {rows}"
    assert len(rows) == 4
    seed = BeautifulSoup(_SEED.read_text(encoding="utf-8"), "html.parser")
    samples = {_words(slot) for slot in seed.select("[data-slot]")} - {""}
    samples |= {word for sample in samples for word in sample.split() if ord(word[0]) > 0xFFFF}
    assert len(samples) == 7, "precondition: five texts and two emoji"
    assert [sample for sample in samples if sample in built.shown] == []


@pytest.mark.parametrize(
    "details", [["23 October 2026", "7pm"], ["Sat 23 October, 7pm"], ["June 12\n7pm"]]
)
def test_bare_date_with_a_bare_time_is_an_event(details: list[str]) -> None:
    """Two kinds of detail make an event, with no label on either, in two texts or in one."""
    assert _convert(_event(*details, button=False)).slug == "event-card"


_DATELINES = ["23 October", "From 1 December", "October 23"]


@pytest.mark.parametrize(
    ("place", "date", "picture"),
    [
        *((place, date, False) for place, date in enumerate(_DATELINES)),
        *((place, date, True) for place, date in enumerate(_DATELINES)),
        (1, "23 October 2026, 14:30", True),  # without the image it is an event
    ],
)
def test_dateline_is_not_an_event(place: int, date: str, picture: bool) -> None:
    """An article's date stays above the title (0), under it (1) or after the paragraph (2)."""
    copies = [_copy("h", _HEADING, 40), _copy("p", _PLAIN)]
    copies.insert(place, _copy("d", date))
    image = [_image("img", w=120, h=90, name="mj-image")] if picture else []
    built = _convert(_column_of(*image, *copies, _cta()))
    assert built.slug != "event-card"
    _assert_all_in_order(built, *(node.text_content or "" for node in copies), _CTA)
    assert len(built.root.find_all("img", attrs={"data-node-id": "img"})) == picture


# ── T5: what an event detail is ──


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("October 23, 2025", "date"),
        ("23 October 2025", "date"),
        ("Sat, Oct 4th", "date"),
        ("Sept 9", "date"),
        ("23/10/2025", "date"),
        ("From June 12 to June 14", "date"),
        ("\U0001f4c5 Date: June 12", "date"),
        ("WHEN: Saturday", "date"),
        ("Dates: June 6\u20138", "date"),
        ("June 12 at 7pm", "date"),
        ("Date & time: June 12, 7pm", "date"),
        ("9:30am \u2013 6:30pm ET", "time"),
        ("19:30", "time"),
        ("9.30am", "time"),
        ("7 PM CET", "time"),
        ("Time: after lunch", "time"),
        ("Doors: 7pm", "time"),
        ("Doors open: 7pm", "time"),
        ("Location:\n12 High Street\nLondon", "location"),
        ("Venue:\u202812 High Street\u2029London", "location"),
        ("Address:\r\n" + "x" * 79, "location"),
        ("Where: Room 101", "location"),
        ("Where: " + "x" * 72, "location"),  # 79 characters
        ("Where: " + "x" * 73, None),  # 80 characters
        ("Address:\n12 High Street\n" + "x" * 80, None),
        ("Sale ends November 6", None),
        ("Join us October 23, 2025", None),
        ("$19.99", None),
        ("24/7", None),
        ("EIGER EXTREME 6.0", None),
        ("01.02.03", None),
        ("Saturday", None),
        ("October 2025", None),
        ("Marathon 26", None),
        ("Mayor 5", None),
        ("The 12th", None),
        ("Dated: June 6", None),
        ("", None),
    ],
)
def test_event_detail_kind(text: str, kind: str | None) -> None:
    """T5: a labelled line, or one made of date and time words only."""
    # Imported here so the other tests run without the new function.
    from app.design_sync.component_matcher import _event_detail

    assert _event_detail(text) == kind


@pytest.mark.parametrize("line", ["Time: 9:30am - 6:30pm", "Location: 12 High Street"])
def test_one_time_or_place_alone_is_not_an_event(line: str) -> None:
    """T5, selection: times only, or a place only."""
    twice = [line, line.replace("9", "8").replace("12", "14")]
    assert _convert(_event(*twice, button=True)).slug == "text-block"


# ── T6: short lines ──


def test_short_lines_are_not_cut_to_a_menu() -> None:
    """T6: the menu template has three links, so it would drop content."""
    lines = ["Free delivery", "Up to 20% off", "Members first", "All shops", "Ends June 12"]
    built = _convert(_in_one_column(*((12.0, _copy(line, line)) for line in lines)))
    assert built.slug not in {"category-nav", "event-card"}
    _assert_all_in_order(built, *lines)


_PLACES = ["Where: The Shard", "Where: The Gherkin", "Where: Tate Modern"]


def _places() -> DesignNode:
    """Two 24px icons and three short lines."""
    icons = [_image(f"i{i}", w=24, h=24, name="mj-image") for i in range(2)]
    return _column_of(*icons, *(_copy(line, line) for line in _PLACES))


def _place_rows() -> DesignNode:
    """Three rows, each a 24px icon with its line beside it."""
    rows: list[DesignNode] = []
    for i, line in enumerate(_PLACES):
        y = _TOP + 40 * i
        icon = dataclasses.replace(_image(f"i{i}", w=24, h=24, name="mj-image"), x=0, y=y)
        text = dataclasses.replace(_copy(line, line), x=32, y=y)
        row = _frame(f"r{i}", "row", y=y, w=600, h=24, children=[icon, text])
        rows.append(dataclasses.replace(row, layout_mode="HORIZONTAL"))
    return _section(rows)


_PLACE_DESIGNS = pytest.mark.parametrize(
    "target", [pytest.param(_places(), id="stacked"), pytest.param(_place_rows(), id="rows")]
)


@_PLACE_DESIGNS
def test_short_lines_beside_icons_are_shown_on_phones(target: DesignNode) -> None:
    """Each line, not a link, in a cell of its own, and nothing around it that phones hide."""
    built = _convert(target)
    assert built.slug == "td"
    _assert_all_in_order(built, *_PLACES)
    assert built.root.find_all("a") == []
    for line in _PLACES:
        cell = built.cell(line)
        classes = {c for el in (cell, *cell.parents) for c in (_attr(el, "class") or "").split()}
        assert "hide" not in classes, f"phones hide {line!r}"


# ── T7: no text is lost ──

_SECOND = "What to wear"
# Four texts: with three, the second heading would be the median size and so no heading.
_TWO_HEADINGS = [(_HEADING, 40.0), (_DATED, 16.0), (_SECOND, 32.0), ("Bring a warm coat.", 16.0)]


@pytest.mark.parametrize("picture", [False, True], ids=["text-only", "small-image"])
def test_second_heading_is_kept(picture: bool) -> None:
    """T7: two headings and a dated sentence; the second one keeps its own size."""
    items = [(18.0, _copy(f"t{i}", text, size)) for i, (text, size) in enumerate(_TWO_HEADINGS)]
    image = [(0.0, _image("img", w=120, h=90, name="mj-image"))] if picture else []
    stored = _store(_in_one_column(*image, *items))
    headings = [t["content"] for t in _stored_target(stored)["texts"] if t.get("is_heading")]
    assert headings == [_HEADING, _SECOND], "precondition"
    built = _convert_stored(stored)
    assert built.slug != "event-card"
    _assert_nothing_lost(built, *(text for text, _ in _TWO_HEADINGS))
    if not picture:
        sizes = dict(_decls(_attr(built.cell(_SECOND), "style")))
        assert float(sizes["font-size"].removesuffix("px")) == 32


def test_event_details_set_as_headings_are_kept() -> None:
    """T7: an event in one large size, where the analyser calls every text a heading."""
    texts = [_NAME, _DATE, _PLACE, _MORE]
    items = [(16.0, _copy(f"t{i}", text, 28)) for i, text in enumerate(texts)]
    stored = _store(_in_one_column(*items))
    assert all(t.get("is_heading") for t in _stored_target(stored)["texts"]), "precondition"
    built = _convert_stored(stored)
    assert built.slug == "event-card"
    _assert_nothing_lost(built, *texts)


def test_heading_beside_the_content_groups_is_kept() -> None:
    """T7: the heading is the section's own text; the paragraph and button have frames."""
    target = _promo()
    (heading,) = target.children[0].children
    stored = _store(dataclasses.replace(target, children=[heading, *target.children[1:]]))
    assert len(_stored_target(stored)["child_content_groups"]) == 2, "precondition"
    _assert_all_in_order(_convert_stored(stored), _HEADING, _DATED, _CTA)


_EYEBROW, _PLAIN = "Ends June 12 for members", "Seasonal classics are back on the menu."


def test_eyebrow_stays_above_the_heading_beside_a_small_image() -> None:
    """T7, order: a small line over the heading, under a 120px image."""
    image = _image("img", w=120, h=90, name="mj-image")
    texts = [_copy("e", _EYEBROW), _copy("h", _HEADING, 40), _copy("p", _PLAIN)]
    items = [(0.0, image), *((18.0, text) for text in texts), (26.0, _cta())]
    built = _convert(_in_one_column(*items))
    assert built.slug != "event-card"
    _assert_all_in_order(built, _EYEBROW, _HEADING, _PLAIN)
    _assert_nothing_lost(built, _CTA)
    assert built.root.find_all("img", attrs={"data-node-id": "img"}), "the image is lost"


def _groups(*groups: list[DesignNode], left: float = 0, width: float = 600) -> list[DesignNode]:
    """A frame around each group of placed nodes."""
    framed: list[DesignNode] = []
    for i, nodes in enumerate(groups):
        top = nodes[0].y
        assert top is not None
        framed.append(
            _frame(f"g{i}", "mj-text-Frame", x=left, y=top, w=width, h=100, children=nodes)
        )
    return framed


@pytest.mark.parametrize("pad", [0.0, 24.0])
def test_eyebrow_group_stays_above_the_heading_group(pad: float) -> None:
    """T1, order: the heading shares its frame with the paragraph, the eyebrow has its own.

    The section's padding goes around all of them, the eyebrow included.
    """
    texts = [_copy("e", _EYEBROW), _copy("h", _HEADING, 40), _copy("p", _PLAIN)]
    items = [(pad, texts[0]), *((18.0, text) for text in texts[1:]), (26.0, _cta())]
    width = 600 - 2 * pad
    eyebrow, heading, copy, button = _stack(*items, left=pad, width=width)
    groups = _groups([eyebrow], [heading, copy], [button], left=pad, width=width)
    sides = ("top", "right", "bottom", "left")
    stored = _store(_section(groups, **{f"padding_{side}": pad for side in sides}))
    assert len(_stored_target(stored)["child_content_groups"]) == 3, "precondition"
    built = _convert_stored(stored)
    assert built.slug == "text-block"
    _assert_all_in_order(built, _EYEBROW, _HEADING, _PLAIN, _CTA)
    assert [_inset(built.cell(t), "left") for t in (_EYEBROW, _HEADING, _PLAIN)] == [pad] * 3
    assert _inset(built.cell(_EYEBROW), "top") == pad


_SHORT = "Ends June 12 for all members"
_PARAGRAPHS = [(_DATED, 16.0), (_PLAIN, 16.0), ("Order ahead and skip the queue.", 16.0)]


@pytest.mark.parametrize(
    ("images", "size", "text", "button"),
    [
        pytest.param(2, 120, "New arrivals", True, id="two-images-and-a-button"),
        pytest.param(
            2, 24, "Seasonal classics are back on the menu, all winter long.", False, id="two-icons"
        ),
        pytest.param(2, 120, _SHORT, False, id="two-images"),
        pytest.param(3, 120, _SHORT, False, id="three-images"),
    ],
)
def test_copy_beside_small_images_is_kept(
    images: int, size: float, text: str, button: bool
) -> None:
    """T7: the template the section gets instead shows its copy and its button."""
    pictures = [_image(f"i{i}", w=size, h=size, name="mj-image") for i in range(images)]
    end = [(26.0, _cta())] if button else []
    built = _convert(
        _in_one_column(*((18.0, node) for node in (*pictures, _copy("t", text))), *end)
    )
    assert built.slug not in {"event-card", "navigation-bar"}  # phones hide the second
    _assert_all_in_order(built, text, *([_CTA] if button else []))


@pytest.mark.parametrize("button", [False, True], ids=["no-button", "button"])
def test_grouped_article_card_keeps_its_heading(button: bool) -> None:
    """T7: a heading only by its own frame's sizes; the section's median does not make it one."""
    image = _image("img", w=120, h=90, name="mj-image")
    copies = [_copy("e", "For members"), _copy("h", _HEADING, 20), _copy("p", _PLAIN)]
    copies.append(_copy("p2", _PARAGRAPHS[2][0]))
    placed = _stack(*((18.0, node) for node in (image, *copies, _cta())))
    groups = _groups(placed[:1], placed[1:2], placed[2:5], *([placed[5:]] if button else []))
    stored = _store(_section(groups))
    target = _stored_target(stored)
    assert len(target["child_content_groups"]) == len(groups), "precondition"
    assert not any(t.get("is_heading") for t in target["texts"]), "precondition"
    built = _convert_stored(stored)
    assert built.slug == "article-card"
    texts = ("For members", _HEADING, _PLAIN, _PARAGRAPHS[2][0])
    _assert_nothing_lost(built, *texts, *([_CTA] if button else []))
    style = dict(_decls(_attr(built.cell(_HEADING), "style")))
    assert float(style["font-size"].removesuffix("px")) == 20


def test_button_lines_up_with_the_copy_of_an_unpadded_section() -> None:
    """T1, flat: with no padding in the design, the button starts where the paragraph does."""
    built = _convert(_column_of(_copy("h", _HEADING, 40), _copy("p", _PLAIN), _cta()))
    assert built.slug == "text-block"
    button = _button_cell(built)
    assert _attr(button, "align") == "left"
    assert _inset(button, "left") == _inset(built.cell(_PLAIN), "left")


# ── Dark mode ──

_LIGHT = {"#e0e0e0", "#cccccc"}  # what the style block gives headings and body text


def _in_ink(node: DesignNode, ink: str = "#222222") -> DesignNode:
    """The same design with every text in a dark colour."""
    children = [_in_ink(child, ink) for child in node.children]
    colour = ink if node.text_content else node.text_color
    return dataclasses.replace(node, text_color=colour, children=children)


@pytest.mark.parametrize(
    ("target", "ink", "slug", "texts"),
    [
        pytest.param(_promo(), "#222222", "text-block", [_HEADING, _DATED], id="grouped-promo"),
        pytest.param(
            _in_one_column(*_small_print_items()),
            "#333333",
            "text-block",
            [_HEADING, _DATED, _SMALL_PRINT],
            id="small-print",
        ),
        pytest.param(
            # Undated, so that it is a text section whatever counts as an event.
            _column_of(_copy("e", "For members"), _copy("h", _HEADING, 40), _copy("p", _PLAIN)),
            "#222222",
            "text-block",
            ["For members", _HEADING, _PLAIN],
            id="eyebrow",
        ),
        pytest.param(
            _column_of(
                _image("img", w=120, h=90, name="mj-image"),
                *(_copy(f"t{i}", text, size) for i, (text, size) in enumerate(_TWO_HEADINGS)),
            ),
            "#222222",
            "article-card",
            [text for text, _ in _TWO_HEADINGS],
            id="article-card",
        ),
    ],
)
def test_every_text_turns_light_in_dark_mode(
    target: DesignNode, ink: str, slug: str, texts: list[str]
) -> None:
    """Dark text on a white band: the band turns dark, so each coloured cell needs a rule."""
    built = _convert_stored(_store(_in_ink(target, ink), "#FFFFFF"))
    assert built.slug == slug
    root = _parse(built.markup)
    for text in texts:
        cell = _cell(root, text)
        assert " ".join(cell.text_content().split()) == text, "precondition: a cell of its own"
        assert ("color", ink) in _decls(cell.get("style")), "precondition: its own colour"
        surfaces = {c for el in cell.iterancestors() for c in (el.get("class") or "").split()}
        assert surfaces & {"textblock-bg", "artcard-bg"}, "precondition: a surface that turns dark"
        for outlook in (False, True):
            colour = _dark_colour(root, cell, outlook=outlook)
            assert colour in _LIGHT, f"{text!r} is {colour or 'still dark'}, outlook={outlook}"


@_PLACE_DESIGNS
def test_short_lines_beside_icons_turn_light_in_dark_mode(target: DesignNode) -> None:
    """With no fill behind them they lie on the email's own surface, which turns dark."""
    document = EmailDesignDocument.from_json(_store(_in_ink(target, "#333333"), None))
    root = _parse(DesignConverterService().convert_document(document).html)
    for line in _PLACES:
        cell = _cell(root, line)
        assert " ".join(cell.text_content().split()) == line, "a cell of its own"
        path = (cell, *cell.iterancestors())
        painted = [
            el for el in path if el.get("bgcolor") or "background" in (el.get("style") or "")
        ]
        assert "dark-bg" in (painted[0].get("class") or ""), "precondition: the email's surface"
        assert {_dark_colour(root, cell, outlook=o) for o in (False, True)} <= _LIGHT


def test_text_on_a_surface_that_stays_light_stays_dark() -> None:
    """A narrow column beside nothing: its template has no dark-mode surface."""
    texts = [_copy("e", "For members"), _copy("h", _HEADING, 40), _copy("p", _PLAIN)]
    image = _image("img", w=300, h=200, name="mj-image")
    narrow = _in_one_column(*((18.0, node) for node in (image, *texts)), width=300)
    built = _convert_stored(_store(_in_ink(narrow), "#BDE8EE"))
    assert built.slug == "editorial-2"
    root = _parse(built.markup)
    for text in ("For members", _HEADING, _PLAIN):
        cell = _cell(root, text)
        path = [cell, *cell.iterancestors()]
        colours = [v for el in path for p, v in _decls(el.get("style")) if p == "color"]
        assert colours[0] == "#222222", "precondition: the design's colour"
        assert {_dark_colour(root, el, outlook=o) for el in path for o in (False, True)} == {None}


# ── T8: other templates with the same slots ──


@pytest.mark.parametrize(
    ("slug", "slot"),
    [("product-card", "description"), ("video-placeholder-inline", "description")],
)
def test_other_templates_treat_an_empty_slot_as_before(slug: str, slot: str) -> None:
    """T8: only the event card drops its description row."""
    renderer = ComponentRenderer()
    renderer.load()
    section = EmailSection(section_type=EmailSectionType.CONTENT, node_id="s", node_name="s")
    fills = [SlotFill("title", "A title"), SlotFill(slot, "")]
    match = ComponentMatch(
        section_idx=0, section=section, component_slug=slug, slot_fills=fills, token_overrides=[]
    )
    root = BeautifulSoup(renderer.render_section(match).html, "html.parser")
    assert [_words(el) for el in root.select(f'tr > td[data-slot="{slot}"]')] == [""]


# ── T10: the real designs ──

_EVENT_CARDS = {"reframe": ["2833:1566"]}


@functools.cache
def _case(case: str) -> ConversionResult:
    result = run_case_conversion(_DEBUG_DIR / case)
    assert result is not None, f"{case}: missing converter inputs"
    return result


@_needs_corpus
@pytest.mark.parametrize("case", ["5", "6", "7", "8", "9", "10", "reframe"])
def test_real_design_event_cards(case: str) -> None:
    """T10: the one real event is the only event card."""
    result = _case(case)
    templates = zip(result.section_node_ids, result.section_templates, strict=True)
    found = [node_id for node_id, slug in templates if slug == "event-card"]
    assert found == _EVENT_CARDS.get(case, [])


@_needs_corpus
def test_real_promo_is_a_text_section() -> None:
    """T10: case 6's countdown, 26px above its left-aligned button."""
    built = _built(_case("6"), "2833:1445")
    assert built.slug == "text-block"
    cell = _button_cell(built, "Peek at what\u2019s coming")
    # Contract changed (padding placed by structure): 26px = the row above's bottom
    # plus the button row's top.
    assert (_gap_above_button(cell), _attr(cell, "align")) == (26, "left")


@_needs_corpus
def test_real_event_keeps_its_texts() -> None:
    """T10: the reframe event's four texts."""
    result = _case("reframe")
    assert result.layout is not None
    (section,) = [s for s in result.layout.sections if s.node_id == "2833:1566"]
    texts = [" ".join(t.content.split()) for t in section.texts]
    assert len(texts) == 4
    _assert_nothing_lost(_built(result, "2833:1566"), *texts)
