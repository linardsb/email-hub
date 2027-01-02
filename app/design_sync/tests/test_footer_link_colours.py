"""#438: the footer's added links and legal lines can be read on the footer's fill.

Written from the Tests table (T1-T12) of ``.agents/plans/issue-438-footer-link-colours.md``,
not from the change. Designs are minimal Figma trees that go through the stored document
and the full conversion. Each assertion reads the parsed email: the colour a text shows,
and the nearest painted surface behind it.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString

from app.design_sync.component_matcher import match_section
from app.design_sync.component_renderer import ComponentRenderer
from app.design_sync.converter_service import DesignConverterService
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import EmailSection, EmailSectionType, TextBlock
from app.design_sync.import_service import DesignImportService
from app.design_sync.protocol import DesignNode, ExtractedTokens, StyleRun
from app.design_sync.tests.test_button_icon_exclusion import _column, _page, _text
from app.design_sync.tests.test_unfilled_buttons import (
    _attr,
    _dark_value,
    _decls,
    _needs_corpus,
    _paints,
    _section,
)
from app.design_sync.tests.test_vml_button_paths import _corpus_html
from app.projects.design_system import BrandPalette, DesignSystem, FooterConfig, Typography
from app.shared.color import contrast_ratio, relative_luminance

_OLD_BLUE = "#0066cc"
_COPY = "You receive this email because you signed up."
_MORE_COPY = "A second line of the footer."
_SETTINGS = DesignSystem(
    palette=BrandPalette(primary="#111111", secondary="#222222", accent="#333333"),
    typography=Typography(),
    footer=FooterConfig(
        company_name="Fictitious Kites",
        legal_text="Fictitious Kites is a made-up company.",
        address="1 Nowhere Lane, Exampletown",
    ),
)
_with_or_without_settings = pytest.mark.parametrize(
    "settings", [None, _SETTINGS], ids=["no-settings", "settings"]
)


# ── Reading the email ──


@dataclasses.dataclass(frozen=True)
class _Added:
    """The texts the converter adds under the design's own footer text."""

    links: list[NavigableString]
    separators: list[NavigableString]
    legal: list[NavigableString]

    @property
    def all(self) -> list[NavigableString]:
        return [*self.links, *self.separators, *self.legal]


def _texts(el: Tag) -> list[NavigableString]:
    """The visible text nodes; a comment is not one."""
    return [t for t in el.find_all(string=True) if type(t) is NavigableString and t.strip()]


def _added(html: str, *, legal_lines: int = 0) -> _Added:
    cells = BeautifulSoup(html, "html.parser").select('td[data-slot="footer_legal"]')
    assert len(cells) == 1, "precondition: one footer with the added line"
    anchors = cells[0].select("a.footer-link")
    row = anchors[0].parent
    assert row is not None
    separators = [t for t in _texts(row) if t.parent is row]
    legal = [t for t in _texts(cells[0]) if row not in t.parents]
    assert len(anchors) == 3
    assert [t.strip() for t in separators] == ["|", "|"]
    assert len(legal) == legal_lines
    return _Added([t for a in anchors for t in _texts(a)], separators, legal)


def _colour(text: NavigableString) -> str:
    """The last colour of the innermost element that sets one; else the browser's black."""
    for el in text.parents:
        if colours := [v for p, v in _decls(_attr(el, "style")) if p == "color"]:
            return colours[-1]
    return "#000000"


def _surface(text: NavigableString) -> str:
    """The nearest painted background around the text."""
    return next(paints[-1] for el in text.parents if (paints := _paints(el)))


def _contrast(colour: str, surface: str) -> float:
    return contrast_ratio(relative_luminance(colour), relative_luminance(surface))


def _assert_all_show(added: _Added, colour: str, surface: str) -> None:
    """Every added text has this one colour, on this fill, at 4.5:1 or better."""
    assert {_surface(t) for t in added.all} == {surface}, "precondition: the painted fill"
    kinds = {"links": added.links, "separators": added.separators, "legal": added.legal}
    shown = {kind: {_colour(t) for t in texts} for kind, texts in kinds.items() if texts}
    assert shown == {kind: {colour} for kind in shown}, f"on {surface}"
    assert _contrast(colour, surface) >= 4.5


# ── Figma input ──


def _line(colour: str | None, content: str = _COPY, runs: tuple[StyleRun, ...] = ()) -> DesignNode:
    node = _text(f"text-{content[:8]}", content, font_size=12)
    return dataclasses.replace(node, text_color=colour, style_runs=runs)


def _convert(
    *lines: DesignNode,
    fill: str | None,
    wrapper: str | None = None,
    settings: DesignSystem | None = None,
) -> str:
    """Convert an email that ends in this footer through the stored document, as the app does."""
    first = _section("first", [_column("c0", [_text("copy0", "Opening words.")])], y=0)
    middle = _section("middle", [_column("c1", [_text("copy1", "More words.")])], y=200)
    footer = _section("footer", [_column("c2", list(lines))], y=400, fill_color=fill)
    if wrapper is not None:
        footer = _section("band", [footer], y=400, name="mj-wrapper", fill_color=wrapper)
    document = EmailDesignDocument.from_legacy(_page(first, middle, footer), ExtractedTokens())
    stored = EmailDesignDocument.from_json(json.loads(json.dumps(document.to_json())))
    result = DesignConverterService().convert_document(stored, design_system=settings)
    templates = dict(zip(result.section_node_ids, result.section_templates, strict=True))
    assert templates[footer.id] == "email-footer", f"precondition: {templates}"
    return result.html


# ── T1-T7: the one colour ──


@_with_or_without_settings
@pytest.mark.parametrize(
    ("text", "fill"), [("#FFFFFF", "#000000"), ("#000000", "#F4F4F4")], ids=["dark", "light"]
)
def test_added_lines_take_the_footers_text_colour(
    text: str, fill: str, settings: DesignSystem | None
) -> None:
    """T1, T2: links, separators and legal lines look like the design's own text."""
    html = _convert(_line(text), fill=fill, settings=settings)
    added = _added(html, legal_lines=2 if settings else 0)
    _assert_all_show(added, text.lower(), fill.lower())
    assert _OLD_BLUE not in html.lower()


@pytest.mark.parametrize(
    ("text", "wrapper", "surface"),
    [("#111111", None, "#f5f5f5"), ("#FFFFFF", "#123456", "#123456")],
    ids=["templates-own-fill", "wrappers-fill"],
)
def test_footer_without_a_fill_is_judged_on_what_the_email_paints(
    text: str, wrapper: str | None, surface: str
) -> None:
    """T3: the surface is the template's own grey, or the wrapper's fill."""
    html = _convert(_line(text), fill=None, wrapper=wrapper, settings=_SETTINGS)
    _assert_all_show(_added(html, legal_lines=2), text.lower(), surface)


@pytest.mark.parametrize(
    ("second", "expected"), [(None, "#ffffff"), ("#FFE9A8", "#ffe9a8")], ids=["alone", "then-cream"]
)
def test_unreadable_text_colour_is_passed_over(second: str | None, expected: str) -> None:
    """T4: #222222 on black is not copied; the next text's colour is, else white."""
    lines = [_line("#222222"), *([_line(second, _MORE_COPY)] if second else [])]
    html = _convert(*lines, fill="#000000", settings=_SETTINGS)
    _assert_all_show(_added(html, legal_lines=2), expected, "#000000")
    own = next(t for t in _texts(BeautifulSoup(html, "html.parser")) if t.strip() == _COPY)
    assert _colour(own) == "#222222"


def test_colour_of_a_few_words_is_not_the_footers_colour() -> None:
    """D2: a readable accent inside an unreadable text is not copied."""
    accent = StyleRun(_COPY.index("signed"), len(_COPY), color_hex="#FFE9A8")
    html = _convert(_line("#222222", runs=(accent,)), fill="#000000", settings=_SETTINGS)
    assert "#ffe9a8" in html.lower(), "precondition: the accent is in the email"
    _assert_all_show(_added(html, legal_lines=2), "#ffffff", "#000000")


@pytest.mark.parametrize(
    ("text", "fill", "expected"),
    [
        pytest.param("#1a1a1a", "#767676", "#ffffff", id="T5-text-between-3-and-4.5"),
        pytest.param("#ffffff", "#808080", "#000000", id="T6-white-too-weak"),
        pytest.param(None, "#000000", "#ffffff", id="T7-no-colour-on-dark"),
        pytest.param(None, "#F4F4F4", "#000000", id="T7-no-colour-on-light"),
    ],
)
def test_white_or_black_where_the_text_colour_cannot_be_used(
    text: str | None, fill: str, expected: str
) -> None:
    """T5-T7: below 4.5:1, or without a text colour, white if it reaches 4.5:1, else black."""
    html = _convert(_line(text), fill=fill, settings=_SETTINGS)
    _assert_all_show(_added(html, legal_lines=2), expected, fill.lower())


@pytest.mark.parametrize("bad", ["navy", "#12", '#fff" onclick="x'])
def test_malformed_text_colour_is_never_used(bad: str) -> None:
    """T7: on a light fill, where a value read as black would look readable."""
    section = EmailSection(
        section_type=EmailSectionType.FOOTER,
        node_id="footer",
        node_name="footer",
        texts=[TextBlock(node_id="t", content=_COPY, text_color=bad)],
        bg_color="#F4F4F4",
    )
    match = match_section(section, 0, design_system=_SETTINGS)
    assert match.component_slug == "email-footer"
    renderer = ComponentRenderer()
    renderer.load()
    html = renderer.render_section(match).html
    _assert_all_show(_added(html, legal_lines=2), "#000000", "#f4f4f4")
    assert bad not in html


# ── T8: dark mode ──


@pytest.mark.parametrize(("text", "fill"), [("#FFFFFF", "#000000"), ("#000000", "#F4F4F4")])
def test_added_lines_are_readable_in_dark_mode(text: str, fill: str) -> None:
    """T8: links take the block's link colour, separators and legal lines its footer colour."""
    html = _convert(_line(text), fill=fill, settings=_SETTINGS)
    added = _added(html, legal_lines=2)

    def dark(node: NavigableString, prop: str) -> str | None:
        path = [el for el in node.parents if el.parent is not None]
        return _dark_value(html, path, prop)

    assert {dark(t, "background-color") for t in added.all} == {"#1a1a2e"}
    assert {dark(t, "color") for t in added.links} == {"#8ecae6"}
    assert {dark(t, "color") for t in added.legal} == {"#b0b0b0"}
    assert {dark(t, "color") for t in added.separators} == {"#b0b0b0"}
    assert min(_contrast(c, "#1a1a2e") for c in ("#8ecae6", "#b0b0b0")) >= 4.5


# ── T9-T12: what stays, real designs, the import step, the design's own links ──


def test_added_line_keeps_its_links() -> None:
    """T9: one line, the same targets, still underlined."""
    html = _convert(_line("#FFFFFF"), fill="#000000")
    anchors = [t.parent for t in _added(html).links]
    assert [_attr(a, "href") for a in anchors if a] == [
        "{{unsubscribeUrl}}",
        "{{preferencesUrl}}",
        "https://example.com/privacy",
    ]
    for anchor in anchors:
        assert anchor is not None
        assert ("text-decoration", "underline") in _decls(_attr(anchor, "style"))
    assert html.count("{{unsubscribeUrl}}") == html.count("{{preferencesUrl}}") == 1


def test_every_added_line_has_a_line_height() -> None:
    """Without one, ``mso-line-height-rule:exactly`` has nothing to apply to."""
    html = _convert(_line("#FFFFFF"), fill="#000000", settings=_SETTINGS)
    cells = {id(c): c for t in _added(html, legal_lines=2).all if (c := t.find_parent("td"))}
    heights = [dict(_decls(_attr(cell, "style"))).get("line-height") for cell in cells.values()]
    assert heights == ["1.5"] * 3


@_needs_corpus
@pytest.mark.parametrize(("case", "surface"), [("5", "#000000"), ("7", "#f4f4f4")])
def test_real_footer_is_readable(case: str, surface: str) -> None:
    """T10: the two reported footers."""
    html = _corpus_html(case)
    assert html is not None, f"{case}: missing converter inputs"
    assert html.count("<!-- Component: email-footer -->") == 1
    added = _added(html)
    assert {_surface(t) for t in added.all} == {surface}
    weak = {c: r for t in added.all if (r := _contrast(c := _colour(t), surface)) < 4.5}
    assert weak == {}, f"contrast on {surface}"
    assert _OLD_BLUE not in html.lower()


def test_import_contrast_step_leaves_the_lines_readable() -> None:
    """T11: the step that runs on the stored email does not undo the colour."""
    html = _convert(_line("#FFFFFF"), fill="#000000", settings=_SETTINGS)
    fixed = DesignImportService._fix_text_contrast(html)
    _assert_all_show(_added(fixed, legal_lines=2), "#ffffff", "#000000")


def test_design_link_without_a_colour_matches_its_text() -> None:
    """T12: a link whose run and node have no colour looks like the sentence around it."""
    run = StyleRun(_COPY.index("signed"), len(_COPY), link_url="https://example.com/why")
    html = _convert(_line(None, runs=(run,)), fill="#F4F4F4")
    link = BeautifulSoup(html, "html.parser").select_one('a[href="https://example.com/why"]')
    assert link is not None, "precondition: the design's link is in the email"
    assert link.parent is not None
    sentence = next(t for t in _texts(link.parent) if t.parent is link.parent)
    assert _colour(_texts(link)[0]) == _colour(sentence)
