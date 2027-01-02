"""#438: a button with no fill in the design renders with no fill.

Written from the Tests table (T1-T14) of ``.agents/plans/issue-438-unfilled-buttons.md``,
not from the change. Designs are minimal Figma trees that go through the stored
document and the full conversion; T5 drives every CTA seed. Each assertion reads the
parsed email: what browsers show, and the VML button classic Outlook shows instead.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from _pytest.mark.structures import ParameterSet
from bs4 import BeautifulSoup, Tag

from app.design_sync import bgcolor_propagator
from app.design_sync.component_matcher import SlotFill, _build_token_overrides
from app.design_sync.component_renderer import ComponentRenderer
from app.design_sync.converter_service import DesignConverterService
from app.design_sync.diagnose.report import _node_from_dict
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import ButtonElement, _extract_buttons
from app.design_sync.figma.service import FigmaDesignSyncService
from app.design_sync.html_import.dom_parser import parse_email_dom
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedColor,
    ExtractedGradient,
    ExtractedTokens,
)
from app.design_sync.services._serialization import cached_dict_to_node, serialize_node
from app.design_sync.tests.test_button_icon_exclusion import _column, _image, _page, _text
from app.design_sync.tests.test_vml_button_paths import (
    _CORPUS,
    PAIR_RE,
    _button_node,
    _corpus_html,
    _cta_slugs,
    _filled_ctas,
    _render,
    _template_match,
)
from app.shared.color import is_readable

_BLUE = "#0066cc"  # today's fill when no colour was read, and most seeds' sample
_BAND = "#f4ede2"
_WHITE, _DARK = "#ffffff", "#2b2b2b"
_SIDES = ("top", "right", "bottom", "left")
_CORNERS = ("top-left", "top-right", "bottom-right", "bottom-left")
_LINE_STYLES = {"none", "hidden", "solid", "dashed", "dotted", "double"}
_KINDS = {
    "text": "text-block",
    "column": "column-layout-2",
    "event": "event-card",  # the seed's fill is on the anchor
    "cta": "cta-button",  # the seed's fill is on the table
}


# ── Reading the email ──


@dataclasses.dataclass(frozen=True)
class _Button:
    """One button as other clients show it (``twin``) and as Outlook does (``vml``)."""

    twin: Tag
    vml: Tag


def _buttons(markup: str) -> dict[str, _Button]:
    """Every paired button of the email, by its label."""
    pairs = PAIR_RE.sub(r"<x-vml>\1</x-vml><x-twin>\2</x-twin>", markup)
    soup = BeautifulSoup(pairs, "html.parser")
    twins, vmls = soup.find_all("x-twin"), soup.select("x-vml > *")
    found = {
        twin.get_text(" ", strip=True): _Button(twin, vml)
        for twin, vml in zip(twins, vmls, strict=True)
    }
    assert len(found) == len(twins), "two buttons share a label"
    return found


def _attr(el: Tag, name: str) -> str | None:
    value = el.get(name)
    return " ".join(value) if isinstance(value, list) else value


def _decls(css: str | None) -> list[tuple[str, str]]:
    parts = (part.partition(":") for part in (css or "").split(";"))
    return [(prop.strip().lower(), value.strip().lower()) for prop, sep, value in parts if sep]


def _paints(el: Tag) -> list[str]:
    """The element's own backgrounds, the one that shows last."""
    bgcolor = _attr(el, "bgcolor")
    style = [v for p, v in _decls(_attr(el, "style")) if p.startswith("background")]
    return [*([bgcolor.lower()] if bgcolor is not None else []), *style]


def _twin_paints(button: _Button) -> set[str]:
    return {paint for el in button.twin.find_all(True) for paint in _paints(el)}


def _surface(button: _Button) -> Tag:
    """The nearest painted element around the button."""
    return next(el for el in button.twin.parents if _paints(el))


def _surface_colour(button: _Button) -> str:
    return next(p for p in reversed(_paints(_surface(button))) if p.startswith("#"))


def _label_path(button: _Button) -> list[Tag]:
    """The elements around the label text, innermost first, up to the twin's edge."""
    text = next(t for t in button.twin.find_all(string=True) if t.strip())
    path = list(text.parents)
    return path[: path.index(button.twin)]


def _label_colour(button: _Button) -> str | None:
    """The colour the label shows: the last one set by the innermost element that sets any."""
    for el in _label_path(button):
        if colours := [v for p, v in _decls(_attr(el, "style")) if p == "color"]:
            return colours[-1]
    return None


def _border(el: Tag) -> dict[str, tuple[str, str]]:
    """(width, colour) of each visible side, from shorthands and longhands."""
    sides = {side: {"width": "medium", "style": "none", "color": ""} for side in _SIDES}
    for prop, value in _decls(_attr(el, "style")):
        m = re.fullmatch(r"border(?:-(top|right|bottom|left))?(?:-(width|style|color))?", prop)
        if m is None:
            continue
        for side in [m[1]] if m[1] else _SIDES:
            if m[2]:
                sides[side][m[2]] = value
                continue
            sides[side] = {"width": "medium", "style": "none", "color": ""}
            for token in value.split():
                part = "style" if token in _LINE_STYLES else "width" if token[0].isdigit() else ""
                sides[side][part or "color"] = token
    return {
        side: (s["width"], s["color"])
        for side, s in sides.items()
        if s["style"] not in ("none", "hidden")
        and not re.match(r"0(\D|$)", s["width"])
        and s["color"] != "transparent"
    }


def _radii(el: Tag) -> set[str]:
    corners: dict[str, str] = dict.fromkeys(_CORNERS, "0px")
    for prop, value in _decls(_attr(el, "style")):
        if prop == "border-radius":
            corners = dict.fromkeys(_CORNERS, value)
        elif m := re.fullmatch(r"border-(\w+-\w+)-radius", prop):
            corners[m[1]] = value
    return {"0px" if value == "0" else value for value in corners.values()}


def _assert_outline(button: _Button, outline: tuple[str, str] | None, radius: str) -> None:
    """One border, the design's, with its corners; or no border. The same in Outlook."""
    bordered = [(el, sides) for el in button.twin.find_all(True) if (sides := _border(el))]
    if outline is None:
        assert [sides for _, sides in bordered] == [], "a border the design does not have"
        assert _attr(button.vml, "stroke") == "f"
        return
    assert [sides for _, sides in bordered] == [dict.fromkeys(_SIDES, outline)]
    assert _radii(bordered[0][0]) == {radius}
    vml_stroke = _attr(button.vml, "strokeweight"), _attr(button.vml, "strokecolor")
    assert (vml_stroke[0], (vml_stroke[1] or "").lower()) == outline


def _assert_outline_is_the_buttons_box(button: _Button) -> None:
    """The outline goes around the padding, and no collapsed table border squares its corners."""
    box = next(el for el in button.twin.find_all(True) if _border(el))
    padded = [
        el
        for el in button.twin.find_all(["td", "a"])
        if any(
            p.startswith("padding") and re.search("[1-9]", v) for p, v in _decls(_attr(el, "style"))
        )
    ]
    assert all(el is box or box in el.parents for el in padded), "the outline hugs the label"
    if table := button.twin.find("table"):
        assert isinstance(table, Tag)
        assert ("border-collapse", "separate") in _decls(_attr(table, "style"))


def _vml_label_colour(button: _Button) -> str | None:
    center = button.vml.find("center")
    assert isinstance(center, Tag)
    return dict(_decls(_attr(center, "style"))).get("color")


def _assert_unfilled(
    button: _Button, *, label: str, outline: tuple[str, str] | None, radius: str = "8px"
) -> None:
    """No fill and nothing else of the template, in both views."""
    assert _twin_paints(button) == set(), "the button is painted; the design has no fill"
    assert _label_colour(button) == label
    _assert_outline(button, outline, radius)
    if outline is not None:
        _assert_outline_is_the_buttons_box(button)
    assert (_attr(button.vml, "fill"), _attr(button.vml, "fillcolor")) == ("f", None)
    assert _vml_label_colour(button) == label


def _assert_keeps_fill(button: _Button, colour: str) -> None:
    """The HTML shows what it did on ``d1835b21``; Outlook takes the same fill."""
    assert _twin_paints(button) == {colour}
    assert _label_colour(button) == "#ffffff"
    assert (_attr(button.vml, "fillcolor") or "no fill").lower() == colour


# ── Figma input ──


_unfilled_node = functools.partial(_button_node, fill=None)


def _section(
    node_id: str, columns: list[DesignNode], *, y: float, name: str = "mj-section", **kw: Any
) -> DesignNode:
    return DesignNode(
        id=node_id,
        name=name,
        type=DesignNodeType.FRAME,
        x=0,
        y=y,
        width=600,
        height=kw.pop("height", 200),
        children=columns,
        **kw,
    )


def _design(
    kind: str, *buttons: DesignNode, band: str | None = _BAND, card: str | None = None
) -> DesignFileStructure:
    """An email whose middle section holds the buttons, on a band and maybe on a card."""
    copy = _text("copy", "A paragraph of body copy above the buttons.")
    heading = _text("heading", "A designed heading", font_size=28)
    image = _image("image", w=300, h=200, name="mj-image")
    content = {
        "text": [heading, copy],
        "column": [copy],
        "event": [heading, _text("date", "Date: June 12")],
        "cta": [],
        "article": [image, copy],
    }[kind]
    columns = [_column("c1", [*content, *buttons], w=300 if kind == "column" else 600)]
    if kind == "column":
        columns.append(_column("c2", [_text("copy2", "More body copy.")], x=300, w=300))
    target = _section("target", columns, y=200, fill_color=card)
    after = _section("after", [_column("c3", [_text("copy3", "Closing words.")])], y=400)
    middle = [target, after]
    if band is not None:
        middle = [_section("band", middle, y=200, height=400, name="mj-wrapper", fill_color=band)]
    first = _section("first", [_column("c0", [_text("copy0", "Opening words.")])], y=0)
    last = _section("last", [_column("c4", [_text("copy4", "Last words.")])], y=600)
    return _page(first, *middle, last)


def _convert(
    structure: DesignFileStructure,
    slug: str,
    gradients: list[ExtractedGradient] | None = None,
    colors: list[ExtractedColor] | None = None,
) -> str:
    """Convert through the stored document, as the app does; ``slug`` renders the buttons."""
    tokens = ExtractedTokens(gradients=gradients or [], colors=colors or [])
    document = EmailDesignDocument.from_legacy(structure, tokens)
    return _convert_stored(document.to_json(), slug)


def _convert_stored(stored: dict[str, Any], slug: str) -> str:
    document = EmailDesignDocument.from_json(json.loads(json.dumps(stored)))
    result = DesignConverterService().convert_document(document)
    templates = dict(zip(result.section_node_ids, result.section_templates, strict=True))
    assert templates["target"] == slug, f"precondition: {templates}"
    return result.html


# ── T1-T4, T6: code-built buttons and template buttons ──


@pytest.mark.parametrize("kind", _KINDS)
@pytest.mark.parametrize("weight", [2, None], ids=["outline", "no-outline"])
def test_unfilled_button_shows_the_section_behind_it(kind: str, weight: int | None) -> None:
    """T1, T2, T4: no fill; the design's outline or none; nothing painted around it."""
    stroke = "#123ABC" if weight else None
    node = _unfilled_node("b", "Go", stroke=stroke, weight=weight, text_color="#0A7B34")
    button = _buttons(_convert(_design(kind, node), _KINDS[kind]))["Go"]
    outline = ("2px", "#123abc") if weight else None
    _assert_unfilled(button, label="#0a7b34", outline=outline)
    assert set(_paints(_surface(button))) == {_BAND}


_BLACK_PAGE = [ExtractedColor("Background", "#111111")]
_GRADIENT = ExtractedGradient(
    "dusk", "linear", 90.0, (("#101010", 0.0), ("#303030", 1.0)), "#202020", node_id="target"
)
_BAND_GRADIENT = dataclasses.replace(_GRADIENT, node_id="band")


def _surfaces(kinds: Iterable[str], *design: object, name: str) -> list[ParameterSet]:
    return [pytest.param(kind, *design, id=f"{name}-{kind}") for kind in kinds]


@pytest.mark.parametrize(
    ("kind", "band", "card", "gradients", "label"),
    [
        *_surfaces(_KINDS, _WHITE, None, [], "#1a1a1a", name="white-band"),
        *_surfaces(["text", "cta"], _DARK, None, [], "#ffffff", name="dark-band"),
        *_surfaces(["cta"], None, None, [_GRADIENT], "#ffffff", name="dark-gradient"),
        *_surfaces(["column"], _DARK, _WHITE, [], "#1a1a1a", name="white-card-on-dark"),
        # These seeds have no inner card: the button is shown on the dark band.
        *_surfaces(["text", "cta"], _DARK, _WHITE, [], "#ffffff", name="white-card-not-painted"),
        *_surfaces(["text"], "#202020", _WHITE, [_BAND_GRADIENT], "#ffffff", name="gradient-band"),
    ],
)
def test_missing_label_colour_can_be_read(
    kind: str, band: str | None, card: str | None, gradients: list[ExtractedGradient], label: str
) -> None:
    """T3, T4: the label the design gives no colour for is readable on its surface."""
    node = _unfilled_node("b", "Go", text_color=None)
    html = _convert(_design(kind, node, band=band, card=card), _KINDS[kind], gradients)
    button = _buttons(html)["Go"]
    surface = _surface_colour(button)
    assert ("linear-gradient" in html) is bool(gradients), "precondition: the gradient's place"
    assert is_readable(label, [surface]), f"precondition: {label} on {surface}"
    _assert_unfilled(button, label=label, outline=None)


@pytest.mark.parametrize("kind", ["text", "cta"])
def test_weak_design_label_stays_the_designs(kind: str) -> None:
    """A label that is only weak on its surface (1.97:1) is the brand's choice."""
    label = "#ffa500"
    html = _convert(
        _design(kind, _unfilled_node("b", "Go", text_color=label), band=_WHITE), _KINDS[kind]
    )
    _assert_unfilled(_buttons(html)["Go"], label=label, outline=None)


def _assert_visible(button: _Button) -> None:
    """Transparent, with one label colour in both views that reads on the painted surface."""
    label, surface = _label_colour(button), _surface_colour(button)
    assert label is not None
    assert is_readable(label, [surface]), f"label {label} on painted surface {surface}"
    assert _vml_label_colour(button) == label
    assert _twin_paints(button) == set()
    assert (_attr(button.vml, "fill"), _attr(button.vml, "fillcolor")) == ("f", None)


@pytest.mark.parametrize(
    ("slug", "names", "label", "band", "card", "colors"),
    [
        pytest.param("cta-pair", "AB", "#FFFFFF", None, _DARK, [], id="pair-white-labels"),
        pytest.param("cta-pair", "AB", None, None, _DARK, [], id="pair-missing-labels"),
        pytest.param("text-block", "A", "#000000", _DARK, _WHITE, [], id="text-card-not-painted"),
        pytest.param("cta-button", "A", "#000000", _DARK, _WHITE, [], id="cta-card-not-painted"),
        pytest.param("text-block", "A", "#000000", "#333333", _WHITE, [], id="text-on-dark-grey"),
        pytest.param("cta-button", "A", "#000000", "#333333", _WHITE, [], id="cta-on-dark-grey"),
        pytest.param("cta-button", "A", None, None, None, _BLACK_PAGE, id="dark-page"),
    ],
)
def test_label_reads_on_the_surface_the_email_paints(
    slug: str,
    names: str,
    label: str | None,
    band: str | None,
    card: str | None,
    colors: list[ExtractedColor],
) -> None:
    """The template may paint another surface than the design has: the label follows it."""
    nodes = [
        _unfilled_node(n, n, text_color=label, stroke="#FE5219", weight=2, width=180) for n in names
    ]
    kind = "text" if slug == "text-block" else "cta"
    buttons = _buttons(_convert(_design(kind, *nodes, band=band, card=card), slug, colors=colors))
    assert set(buttons) == set(names)
    for button in buttons.values():
        _assert_visible(button)


@pytest.mark.parametrize("kind", ["cta", "text"])
def test_outlook_label_reads_on_the_solid_under_a_gradient(kind: str) -> None:
    """Outlook shows the VML button and the section's solid fill, not its gradient."""
    node = _unfilled_node("b", "Go", stroke="#123ABC", weight=2, text_color="#1A1A1A")
    design = _design(kind, node, band=None, card=_WHITE)
    gradient = dataclasses.replace(_GRADIENT, node_id="target")
    html = _convert(design, _KINDS[kind], gradients=[gradient])
    assert "linear-gradient(90deg, #101010 0%, #303030 100%)" in html, "precondition"
    assert _vml_label_colour(_buttons(html)["Go"]) == "#1a1a1a"


def test_neighbouring_image_does_not_hide_the_label(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A dark image next door turns texts white, though the section keeps its own colour."""
    monkeypatch.setattr(bgcolor_propagator, "_resolve_asset_dir", MagicMock(return_value=tmp_path))
    monkeypatch.setattr(bgcolor_propagator, "_sample_edge", MagicMock(return_value="#101010"))
    design = _design("cta", _unfilled_node("b", "Go", text_color="#000000"), band=None, card=_BAND)
    photo = _image("photo", w=600, h=200, name="mj-image")
    email = design.pages[0]
    sections = [_section("first", [_column("c0", [photo])], y=0), *email.children[1:]]
    design = dataclasses.replace(design, pages=[dataclasses.replace(email, children=sections)])
    button = _buttons(_convert(design, "cta-button"))["Go"]
    assert _surface_colour(button) == _BAND
    _assert_visible(button)


def _hero_html(label: str | None) -> str:
    photo = _image("photo", w=600, h=400, name="photo")
    heading = _text("heading", "A designed heading", font_size=40, name="copy")
    content = [photo, heading, _unfilled_node("b", "Go", text_color=label)]
    hero = _section("target", content, y=0, height=500, name="Hero")
    last = _section("last", [_text("copy", "Last words.", name="copy")], y=500, name="Section 2")
    return _convert(_page(hero, last), "hero-block")


def test_hero_label_without_a_colour_is_white() -> None:
    """T6: a hero's button sits on a darkened photo, which no section colour records."""
    _assert_unfilled(_buttons(_hero_html(None))["Go"], label="#ffffff", outline=None)


# ── T5: every seed with a CTA ──

_IMAGE_ONLY = {"hero-video", "video-placeholder"}  # the link holds an image, not a label
_FIRST = ButtonElement(
    node_id="first",
    text="First",
    width=200,
    height=44,
    text_color="#0A7B34",
    stroke_color="#7A1FA2",
    stroke_weight=3,
    border_radius=7,
    unfilled=True,
)
_SECOND = dataclasses.replace(
    _FIRST, text_color="#8A3B00", stroke_color="#1F5FA2", stroke_weight=1, border_radius=9
)


@pytest.fixture(scope="module")
def renderer() -> ComponentRenderer:
    loaded = ComponentRenderer()
    loaded.load()
    return loaded


@pytest.mark.parametrize("outlined", [True, False], ids=["outline", "no-outline"])
@pytest.mark.parametrize("slug", _cta_slugs())
def test_nothing_of_the_seed_button_survives(
    renderer: ComponentRenderer, slug: str, outlined: bool
) -> None:
    """T5: every seed drops its sample fill, border and label colour."""
    designs = [_FIRST, _SECOND]
    if not outlined:
        designs = [dataclasses.replace(b, stroke_color=None, stroke_weight=None) for b in designs]
    match = _template_match(renderer, slug, designs)
    # Fill the other texts, so an element that only wraps the button can be told apart.
    filled = {fill.slot_id for fill in match.slot_fills}
    slots = set(re.findall(r'data-slot="([a-z_]+)"', renderer._templates[slug])) - filled
    copy = [SlotFill(s, "Copy.") for s in sorted(slots) if not re.search("url|image", s)]
    match = dataclasses.replace(
        match,
        slot_fills=[*match.slot_fills, *copy],
        token_overrides=_build_token_overrides(match.section),
    )
    out = _render(renderer, match)
    buttons = _buttons(out)
    assert len(buttons) == _filled_ctas(out)
    assert bool(buttons) is (slug not in _IMAGE_ONLY)
    for text, button in buttons.items():
        outline, label, radius = ("3px", "#7a1fa2"), "#0a7b34", "7px"
        if text == "Second Go":
            outline, label, radius = ("1px", "#1f5fa2"), "#8a3b00", "9px"
        _assert_unfilled(button, label=label, outline=outline if outlined else None, radius=radius)
        painted = [el for el in button.twin.parents if _paints(el)]
        assert all(el.get_text(" ", strip=True) != text for el in painted), "a painted wrapper"


# ── T7-T10: what counts as "no fill" ──

_RED = {"type": "SOLID", "color": {"r": 1, "g": 0, "b": 0, "a": 1}}
_FADE = {"type": "GRADIENT_LINEAR"}


@pytest.mark.parametrize(
    ("node_type", "fills", "expected"),
    [
        pytest.param("FRAME", [_FADE], {"uncaptured_fill": True}, id="gradient"),
        pytest.param(
            "INSTANCE",
            [{"type": "IMAGE", "imageRef": "abc"}],
            {"uncaptured_fill": True},
            id="image-on-instance",
        ),
        pytest.param("FRAME", [{"type": "IMAGE"}], {"uncaptured_fill": True}, id="image-no-ref"),
        pytest.param("FRAME", [_RED, _FADE], {"fill_color": "#FF0000"}, id="gradient-over-solid"),
        pytest.param(
            "FRAME", [{**_FADE, "visible": False}], {"uncaptured_fill": False}, id="hidden-gradient"
        ),
        pytest.param(
            "FRAME",
            [{"type": "IMAGE", "imageRef": "abc"}],
            {"uncaptured_fill": False, "image_ref": "abc"},
            id="image-on-frame",
        ),
    ],
)
def test_parser_records_a_paint_it_cannot_hold(
    node_type: str, fills: list[dict[str, Any]], expected: dict[str, object]
) -> None:
    """T7: a visible paint that is neither a colour nor an image reference reaches the node."""
    raw: Any = {"id": "1:1", "name": "n", "type": node_type, "fills": fills}
    node = FigmaDesignSyncService()._parse_node(raw, current_depth=0, max_depth=None)
    assert {name: getattr(node, name) for name in expected} == expected


def _box(node_id: str, width: float, height: float, **kw: Any) -> DesignNode:
    """A shape, green unless told otherwise; the Figma parser reads a RECTANGLE as VECTOR."""
    node_type = DesignNodeType.FRAME if "children" in kw else DesignNodeType.VECTOR
    paint: dict[str, Any] = {"fill_color": "#AFCA01", "uncaptured_fill": False}
    return DesignNode(
        id=node_id, name="shape", type=node_type, width=width, height=height, **{**paint, **kw}
    )


def _uncaptured(button: DesignNode) -> DesignNode:
    return dataclasses.replace(button, uncaptured_fill=True)


def _pictured(button: DesignNode) -> DesignNode:
    return dataclasses.replace(button, image_ref="abc")


def _covered(button: DesignNode) -> DesignNode:
    picture = _box("rect", 200, 48, fill_color=None, image_ref="abc")
    return dataclasses.replace(button, children=[picture, *button.children])


def _wrapped(button: DesignNode) -> DesignNode:
    """Wrapped in a gradient."""
    return _box("wrap", 208, 52, fill_color=None, uncaptured_fill=True, children=[button])


def _covered_deeper(button: DesignNode) -> DesignNode:
    inner = _box("inner", 200, 48, fill_color=None, children=[_box("rect", 200, 48)])
    return dataclasses.replace(button, children=[inner, *button.children])


def _beside(button: DesignNode, other: DesignNode) -> DesignNode:
    return _box("holder", 560, 120, fill_color=None, x=20, y=240, children=[other, button])


@pytest.mark.parametrize("change", [_uncaptured, _pictured, _covered, _covered_deeper, _wrapped])
@pytest.mark.parametrize(
    ("kind", "slug", "colour"),
    [
        ("text", "text-block", _BLUE),
        ("column", "column-layout-2", _BLUE),
        ("cta", "cta-button", _BLUE),
        ("article", "article-card", "#e84e0f"),
    ],
)
def test_fill_that_is_not_one_colour_keeps_todays_fill(
    kind: str, slug: str, colour: str, change: Callable[[DesignNode], DesignNode]
) -> None:
    """T8: a paint the button record cannot hold is still a fill, in Outlook too."""
    node = change(_unfilled_node("b", "Go", text_color=None))
    _assert_keeps_fill(_buttons(_convert(_design(kind, node), slug))["Go"], colour)


def test_paint_elsewhere_does_not_count_as_the_buttons_fill() -> None:
    """T8, the other side: a small painted icon, and a card as wide as the button."""
    button = _unfilled_node("b", "Go")
    with_icon = dataclasses.replace(button, children=[*button.children, _box("icon", 16, 16)])
    card = _box("card", 208, 200, children=[with_icon])
    assert [b.unfilled for b in _extract_buttons(card)] == [True]


@pytest.mark.parametrize(
    ("kind", "slug", "colour"),
    # The converter reads the loose rectangle as an image, hence the article card.
    [("column", "column-layout-2", _BLUE), ("text", "article-card", "#e84e0f")],
)
@pytest.mark.parametrize(
    ("x", "y", "width", "height"), [(0, 0, 200, 48), (5, 2, 190, 44)], ids=["same-box", "inset"]
)
def test_rectangle_behind_the_button_is_its_fill(
    kind: str, slug: str, colour: str, x: float, y: float, width: float, height: float
) -> None:
    """T8: the rectangle and the button frame lie on each other in the same parent."""
    button = _unfilled_node("b", "Go", text_color=None, width=width, height=height)
    node = _beside(dataclasses.replace(button, x=x, y=y), _box("rect", 200, 48, x=0, y=0))
    _assert_keeps_fill(_buttons(_convert(_design(kind, node), slug))["Go"], colour)


@pytest.mark.parametrize(
    ("place", "other_place"),
    [
        pytest.param((40, 260), (300, 260), id="elsewhere"),
        pytest.param((40, 260), (None, None), id="unknown"),
        pytest.param((None, None), (None, None), id="both-unknown"),
    ],
)
def test_filled_neighbour_does_not_count_as_the_buttons_fill(
    place: tuple[float | None, float | None], other_place: tuple[float | None, float | None]
) -> None:
    """T8, the other side: a filled button of the same size that is not known to lie behind."""
    button = dataclasses.replace(_unfilled_node("b", "Go"), x=place[0], y=place[1])
    other = dataclasses.replace(_button_node("n", "Next"), x=other_place[0], y=other_place[1])
    found = {b.node_id: b.unfilled for b in _extract_buttons(_beside(button, other))}
    assert found == {"n": False, "b": True}


@pytest.mark.parametrize("load", [_node_from_dict, cached_dict_to_node])
def test_old_snapshot_keeps_todays_fill(load: Callable[[dict[str, Any]], DesignNode]) -> None:
    """T8b: a node stored before the parser looked for uncaptured paints stays filled."""
    stored = serialize_node(_unfilled_node("b", "Go", text_color=None))
    assert stored.pop("uncaptured_fill") is False
    html = _convert(_design("text", load(stored)), "text-block")
    _assert_keeps_fill(_buttons(html)["Go"], _BLUE)


@pytest.mark.parametrize("with_body", [False, True], ids=["v1", "v2"])
def test_stored_document_keeps_the_fact(with_body: bool) -> None:
    """T9: both document schemas take the fact; a document without it renders as before."""
    structure = _design("text", _unfilled_node("b", "Go", text_color=None))
    document = EmailDesignDocument.from_legacy(structure, ExtractedTokens(), with_body=with_body)
    stored = document.to_json()
    assert EmailDesignDocument.validate(stored) == []
    (button,) = [b for section in stored["sections"] for b in section.get("buttons", [])]
    assert button.pop("unfilled", False) is True
    _assert_keeps_fill(_buttons(_convert_stored(stored, "text-block"))["Go"], _BLUE)


def test_html_importer_button_keeps_todays_fill() -> None:
    """T10: the importer reads no fill, so its buttons are "unknown", not unfilled."""
    parsed = parse_email_dom(
        '<table width="600"><tr><td><a href="https://example.com" style="background-color:'
        '#FF5500; color:#fff; padding:12px 24px;">Shop Now</a></td></tr></table>'
    )
    (button,) = parsed.sections[0].buttons
    assert button.unfilled is False
    structure = _design("text", _button_node("b", "Go"))
    stored = EmailDesignDocument.from_legacy(structure, ExtractedTokens()).to_json()
    (section,) = [s for s in stored["sections"] if s.get("buttons")]
    section["buttons"] = [button.to_json()]
    html = _convert_stored(stored, "text-block")
    _assert_keeps_fill(_buttons(html)["Shop Now"], _BLUE)


# ── T11: neighbours ──


@pytest.mark.parametrize(
    ("kind", "slug", "filled_first"),
    [
        ("text", "text-block", True),
        ("text", "text-block", False),
        # Not the other order: the seed's second button has no fill, so a filled one is
        # transparent there today, and the plan leaves filled buttons in that seed alone.
        ("cta", "cta-pair", True),
    ],
)
def test_neighbouring_buttons_do_not_leak(kind: str, slug: str, filled_first: bool) -> None:
    """T11: a filled and an unfilled button side by side each keep their own look."""
    nodes = [
        _button_node("f", "Filled", stroke="#445566", weight=1, radius=12),
        _unfilled_node("u", "Open", stroke="#FE5219", weight=3, radius=5, text_color="#0A7B34"),
    ]
    order = nodes if filled_first else nodes[::-1]
    buttons = _buttons(_convert(_design(kind, *order), slug))
    _assert_keeps_fill(buttons["Filled"], "#123456")
    _assert_outline(buttons["Filled"], ("1px", "#445566"), "12px")
    _assert_unfilled(buttons["Open"], label="#0a7b34", outline=("3px", "#fe5219"), radius="5px")


# ── T12: the real designs ──

_needs_corpus = pytest.mark.skipif(not _CORPUS, reason="data/debug fixtures not present")


def _case_button(case: str, label: str) -> tuple[str, _Button]:
    html = _corpus_html(case)
    assert html is not None, f"{case}: missing converter inputs"
    return html, _buttons(html)[label]


@_needs_corpus
@pytest.mark.parametrize(
    ("case", "text", "outline", "label", "radius"),
    [
        ("5", "Discover →", ("1px", "#000000"), "#000000", "25px"),
        ("6", "Peek at what\u2019s coming", ("1px", "#f7f0e4"), "#f7f0e4", "25px"),
        ("9", "SHOP NOW", ("2px", "#fe5219"), "#ffffff", "0px"),
    ],
)
def test_real_button_matches_its_design(
    case: str, text: str, outline: tuple[str, str], label: str, radius: str
) -> None:
    """T12: the three reported buttons."""
    _assert_unfilled(_case_button(case, text)[1], label=label, outline=outline, radius=radius)


# ── T13, T14: dark mode ──


def _dark_rules(html: str) -> list[tuple[str, dict[str, str]]]:
    """(selector, declarations) pairs of the ``prefers-color-scheme: dark`` block."""
    css = html[html.index("@media (prefers-color-scheme: dark)") :]
    block = re.match(r"[^{]*\{((?:[^{}]*\{[^{}]*\})*)", css)
    assert block is not None
    return [
        (selector.strip(), {p: v.removesuffix("!important").strip() for p, v in _decls(body)})
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", block[1])
        for selector in selectors.split(",")
    ]


def _dark_value(html: str, path: list[Tag], prop: str) -> str | None:
    """What dark mode gives the first element of ``path`` that sets ``prop`` at all."""
    rules = _dark_rules(html)
    for el in path:
        ruled = [d[prop] for s, d in rules if prop in d and el in el.find_parents()[-1].select(s)]
        inline = [v for p, v in _decls(_attr(el, "style")) if p == prop]
        if prop == "background-color" and not inline:
            inline = _paints(el)
        if ruled or inline:
            return (ruled or inline)[-1]
    return None


def _assert_readable_in_dark_mode(html: str, button: _Button, label: str) -> None:
    """The design's colours where the label can be read; readable ones elsewhere."""
    surface = _dark_value(html, list(button.twin.parents), "background-color")
    shown = _dark_value(html, _label_path(button), "color")
    assert surface is not None
    assert shown is not None
    if is_readable(label, [surface]):
        assert shown == label, f"needlessly recoloured on {surface}"
        return
    assert is_readable(shown, [surface]), f"label {shown} on dark-mode surface {surface}"
    for el in button.twin.find_all(True):
        for _, colour in set(_border(el).values()):
            line = _dark_value(html, [el], "border-color") or colour
            assert is_readable(line, [surface]), f"outline {line} on {surface}"


@_needs_corpus
def test_real_button_is_readable_in_dark_mode() -> None:
    """T13: case 5's black label sits on a surface that dark mode turns navy."""
    html, button = _case_button("5", "Discover →")
    _assert_readable_in_dark_mode(html, button, "#000000")
    assert "dark-text" in (_attr(button.twin.select("a")[0], "class") or "").split()


@pytest.mark.parametrize(
    ("kind", "band", "card", "label"),
    [
        pytest.param("column", _DARK, _WHITE, "#000000", id="light-card"),
        pytest.param("column", _WHITE, _DARK, "#ffffff", id="dark-card"),
        pytest.param("text", _WHITE, None, "#000000", id="light-text-section"),
        pytest.param("text", _WHITE, None, "#fe5219", id="label-that-stays-readable"),
        pytest.param("event", _WHITE, None, "#000000", id="event-card"),
        pytest.param("cta", None, None, "#000000", id="cta-on-the-page"),
        pytest.param("cta", _WHITE, None, "#000000", id="cta-surface-that-stays-white"),
    ],
)
def test_label_is_readable_in_dark_mode(
    kind: str, band: str | None, card: str | None, label: str
) -> None:
    """T13, T14: the label reads on whatever the style block makes of its surface."""
    node = _unfilled_node("b", "Go", text_color=label, stroke=label, weight=1)
    html = _convert(_design(kind, node, band=band, card=card), _KINDS[kind])
    button = _buttons(html)["Go"]
    _assert_readable_in_dark_mode(html, button, label)
    _assert_unfilled(button, label=label, outline=("1px", label))


def test_hero_label_is_readable_in_dark_mode() -> None:
    """Dark mode darkens the hero's photo further, under a near-black label."""
    html = _hero_html("#1A1A1A")
    button = _buttons(html)["Go"]
    assert _dark_value(html, list(button.twin.parents), "background-color") == "rgba(0,0,0,0.7)"
    shown = _dark_value(html, _label_path(button), "color")
    assert shown is not None
    # 70% black over any photo lies between black and #4d4d4d.
    assert is_readable(shown, ["#000000", "#4d4d4d"]), f"label {shown} on the dark hero"
