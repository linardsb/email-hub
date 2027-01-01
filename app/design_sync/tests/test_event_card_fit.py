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
    _needs_corpus,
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


def _cta(width: float = 200, label: str = _CTA) -> DesignNode:
    return _button_node(
        "go", label, fill=None, stroke=_CREAM, weight=1, text_color=_CREAM, width=width, height=40
    )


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
        height = node.height or 0
        x, node_width = left, width
        if node.name != "mj-text":
            x, node_width = left + button_x, node.width or 0
        node = dataclasses.replace(node, x=x, y=y, width=node_width)
        if framed:
            name = f"{node.name}-Frame"
            node = _frame(f"{node.id}-f", name, x=left, y=y, w=width, h=height, children=[node])
        placed.append(node)
        y += height
    return placed


def _in_one_column(*items: tuple[float, DesignNode]) -> DesignNode:
    """A section with one column frame, so the analyser records no content groups."""
    column = _frame("col", "mj-column", y=_TOP, w=600, h=400, children=_stack(*items))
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


def _store(target: DesignNode, band_fill: str = _RED) -> dict[str, Any]:
    """The stored document of an email with *target* on a red band, as the real promo has it."""
    first, after, last = (
        _filler(node_id, y, name="mj-section")
        for node_id, y in (("f0", 0), ("f2", 600), ("f3", 700))
    )
    band = _frame("band", "mj-wrapper", y=_TOP, w=600, h=500, children=[target, after])
    page = _page(first, dataclasses.replace(band, fill_color=band_fill), last)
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


def _button_cell(built: _Built, label: str = _CTA) -> Tag:
    cell = _buttons(built.markup)[label].twin.find_parent("td")
    assert isinstance(cell, Tag)
    return cell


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
    assert _padding(button)["top"] == 26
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


@pytest.mark.parametrize(
    ("bottom", "above"), [(10, 16), (40, 0)], ids=["part-of-the-gap", "more-than-the-gap"]
)
def test_button_row_counts_the_sections_padding(bottom: float, above: float) -> None:
    """T1, padded: the section's bottom padding is part of the gap; its sides are the row's."""
    built = _convert(_promo(padding_left=20, padding_bottom=bottom))
    assert built.slug == "text-block"
    padding = _padding(_button_cell(built))
    assert (padding["top"], padding["right"], padding["left"]) == (above, 24, 20)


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
    assert _padding(_button_cell(built))["top"] == 24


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


@pytest.mark.parametrize(
    ("lines", "button"),
    [
        (["Free delivery", "Up to 20% off", "Ends June 12"], True),
        (["Free delivery", "Up to 20% off", "Members first", "All shops", "Ends June 12"], False),
    ],
    ids=["three-and-a-button", "five"],
)
def test_short_lines_are_not_cut_to_a_menu(lines: list[str], button: bool) -> None:
    """T6: the menu template has three links and no button, so it would drop content."""
    label = "See everything in the summer shop"  # over 30 characters, as _NAME is
    items = [(12.0, _copy(f"l{i}", line)) for i, line in enumerate(lines)]
    built = _convert(_in_one_column(*items, *([(26.0, _cta(label=label))] if button else [])))
    assert built.slug not in {"category-nav", "event-card"}
    _assert_all_in_order(built, *lines, *([label] if button else []))


def test_three_short_lines_are_still_a_menu() -> None:
    """T6, the other side: what the menu template can show stays a menu."""
    lines = ["Women", "Men", "Children"]
    built = _convert(_in_one_column(*((12.0, _copy(line, line)) for line in lines)))
    assert built.slug == "category-nav"
    _assert_all_in_order(built, *lines)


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
    return [
        _frame(f"g{i}", "mj-text-Frame", x=left, y=nodes[0].y or 0, w=width, h=100, children=nodes)
        for i, nodes in enumerate(groups)
    ]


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
    ("images", "size", "texts", "button"),
    [
        pytest.param(1, 24, [(_HEADING, 40.0), *_PARAGRAPHS], True, id="icon-and-copy"),
        pytest.param(2, 24, [(_HEADING, 40.0), (_DATED, 16.0)], True, id="two-icons-and-copy"),
        pytest.param(2, 24, _PARAGRAPHS[:2], False, id="two-icons-and-paragraphs"),
        pytest.param(2, 120, [(_DATED, 16.0)], False, id="two-images"),
        pytest.param(2, 120, [(_DATED, 16.0)], True, id="two-images-and-a-button"),
        pytest.param(3, 120, [(_DATED, 16.0)], False, id="three-images"),
        pytest.param(2, 120, [(_SHORT, 16.0)], False, id="two-images-and-a-short-line"),
        pytest.param(3, 120, [(_SHORT, 16.0)], False, id="three-images-and-a-short-line"),
        pytest.param(2, 24, [(_SHORT, 16.0)], False, id="two-icons-and-a-short-line"),
        pytest.param(2, 120, [("Ends 6/12", 16.0)], False, id="two-images-and-a-short-date"),
    ],
)
def test_copy_beside_small_images_is_kept(
    images: int, size: float, texts: list[tuple[str, float]], button: bool
) -> None:
    """T7: the template the section gets instead shows all its copy and its button."""
    pictures = [_image(f"i{i}", w=size, h=size, name="mj-image") for i in range(images)]
    copies = [_copy(f"t{i}", text, font) for i, (text, font) in enumerate(texts)]
    end = [(26.0, _cta())] if button else []
    built = _convert(_in_one_column(*((18.0, node) for node in (*pictures, *copies)), *end))
    assert built.slug not in {"event-card", "navigation-bar"}  # phones hide the second
    _assert_all_in_order(built, *(text for text, _ in texts), *([_CTA] if button else []))


def test_two_images_with_a_plain_title_are_still_a_grid() -> None:
    """T7, the other side: a title with no figure in it changes nothing."""
    pictures = [_image(f"i{i}", w=120, h=120, name="mj-image") for i in range(2)]
    assert _convert(_column_of(*pictures, _copy("t", "New arrivals"))).slug == "image-grid"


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


def _in_ink(node: DesignNode) -> DesignNode:
    """The same design with every text in a dark colour."""
    children = [_in_ink(child) for child in node.children]
    colour = "#222222" if node.text_content else node.text_color
    return dataclasses.replace(node, text_color=colour, children=children)


@pytest.mark.parametrize(
    ("target", "slug", "texts"),
    [
        pytest.param(_promo(), "text-block", [_HEADING, _DATED], id="grouped-promo"),
        pytest.param(
            # Undated, so that it is a text section whatever counts as an event.
            _column_of(_copy("e", "For members"), _copy("h", _HEADING, 40), _copy("p", _PLAIN)),
            "text-block",
            ["For members", _HEADING, _PLAIN],
            id="eyebrow",
        ),
        pytest.param(
            _column_of(
                _image("img", w=120, h=90, name="mj-image"),
                *(_copy(f"t{i}", text, size) for i, (text, size) in enumerate(_TWO_HEADINGS)),
            ),
            "article-card",
            [text for text, _ in _TWO_HEADINGS],
            id="article-card",
        ),
    ],
)
def test_every_text_turns_light_in_dark_mode(
    target: DesignNode, slug: str, texts: list[str]
) -> None:
    """Dark text on a white band: the band turns dark, so each coloured cell needs a rule."""
    built = _convert_stored(_store(_in_ink(target), "#FFFFFF"))
    assert built.slug == slug
    root = _parse(built.markup)
    for text in texts:
        cell = _cell(root, text)
        assert " ".join(cell.text_content().split()) == text, "precondition: a cell of its own"
        assert ("color", "#222222") in _decls(cell.get("style")), "precondition: its own colour"
        surfaces = {c for el in cell.iterancestors() for c in (el.get("class") or "").split()}
        assert surfaces & {"textblock-bg", "artcard-bg"}, "precondition: a surface that turns dark"
        for outlook in (False, True):
            colour = _dark_colour(root, cell, outlook=outlook)
            assert colour in _LIGHT, f"{text!r} is {colour or 'still dark'}, outlook={outlook}"


def test_text_on_a_surface_that_stays_light_stays_dark() -> None:
    """A narrow column beside nothing: its template has no dark-mode surface."""
    texts = [_copy("e", "For members"), _copy("h", _HEADING, 40), _copy("p", _PLAIN)]
    image = _image("img", w=300, h=200, name="mj-image")
    nodes = _stack(*((18.0, node) for node in (image, *texts)), width=300)
    column = _frame("col", "mj-column", y=_TOP, w=300, h=400, children=nodes)
    built = _convert_stored(_store(_in_ink(_section([column])), "#BDE8EE"))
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
    ("slug", "slot", "kept"),
    [
        ("product-card", "description", True),
        ("video-placeholder-inline", "description", True),
        ("social-icons", "social_label", False),
    ],
)
def test_other_templates_treat_an_empty_slot_as_before(slug: str, slot: str, kept: bool) -> None:
    """T8: only the event card drops its description row."""
    renderer = ComponentRenderer()
    renderer.load()
    section = EmailSection(section_type=EmailSectionType.CONTENT, node_id="s", node_name="s")
    fills = [SlotFill("title", "A title"), SlotFill(slot, "")]
    match = ComponentMatch(
        section_idx=0, section=section, component_slug=slug, slot_fills=fills, token_overrides=[]
    )
    root = BeautifulSoup(renderer.render_section(match).html, "html.parser")
    assert [_words(el) for el in root.select(f'tr > td[data-slot="{slot}"]')] == [""] * kept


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
    assert (_padding(cell)["top"], _attr(cell, "align")) == (26, "left")


@_needs_corpus
def test_real_event_keeps_its_texts() -> None:
    """T10: the reframe event's four texts."""
    result = _case("reframe")
    assert result.layout is not None
    (section,) = [s for s in result.layout.sections if s.node_id == "2833:1566"]
    texts = [" ".join(t.content.split()) for t in section.texts]
    assert len(texts) == 4
    _assert_nothing_lost(_built(result, "2833:1566"), *texts)
