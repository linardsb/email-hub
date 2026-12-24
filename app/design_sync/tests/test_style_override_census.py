"""Tests for scripts/style_override_census.py (CE-12, #430).

Written from the plan's rules, not from the script: real component seeds go
through the real renderer, and each override must get the status the plan gives it.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.design_sync.component_matcher import (
    ComponentMatch,
    SlotFill,
    TokenOverride,
    match_section,
)
from app.design_sync.component_renderer import ComponentRenderer
from app.design_sync.figma.layout_analyzer import (
    ButtonElement,
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
)
from app.design_sync.tests.jev_shadow_capture import capture_case
from app.design_sync.tests.regression_runner import discover_cases


def _census_script() -> Any:
    path = Path(__file__).resolve().parents[3] / "scripts" / "style_override_census.py"
    spec = importlib.util.spec_from_file_location("style_override_census", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the module defines dataclasses
    spec.loader.exec_module(module)
    return module


census = _census_script()

_HELLO = TextBlock("n1", "Hello", is_heading=True)
_SHOP = ButtonElement("b1", "Shop")
_CTA_FILLS = [SlotFill("cta_text", "Shop"), SlotFill("cta_url", "https://shop.test/", "cta")]


def make_match(
    slug: str,
    fills: list[SlotFill],
    overrides: list[TokenOverride],
    *,
    texts: Sequence[TextBlock] = (),
    buttons: Sequence[ButtonElement] = (),
    images: Sequence[ImagePlaceholder] = (),
) -> ComponentMatch:
    section = EmailSection(
        EmailSectionType.CONTENT,
        "s1",
        "Section",
        texts=list(texts),
        buttons=list(buttons),
        images=list(images),
    )
    return ComponentMatch(0, section, slug, fills, overrides)


def make_heading_match(
    *overrides: TokenOverride, texts: Sequence[TextBlock] = ()
) -> ComponentMatch:
    """A text-block whose heading slot holds "Hello" (node n1), without a node anchor."""
    fills = [SlotFill("heading", "Hello")]
    return make_match("text-block", fills, list(overrides), texts=[_HELLO, *texts])


def _run(
    match: ComponentMatch, around: dict[int, dict[str, str]] | None = None
) -> tuple[list[Any], str]:
    """Render under ``record``: the rows, one per override in order, and the HTML."""
    with census.record(around=around) as recorded:
        html = ComponentRenderer().render_section(match).html
    assert [row.override for row in recorded.rows] == match.token_overrides
    return recorded.rows, html


def test_new_heading_colour_is_changed() -> None:
    """T1."""
    [row], html = _run(make_heading_match(TokenOverride("color", "_heading", "#123456")))
    assert "#123456" in html
    assert (row.status, row.carrier) == ("changed", "")


@pytest.mark.parametrize(("size", "status"), [("40.0px", "judgment"), ("24.0px", "delivered")])
def test_unanchored_heading_node_size(size: str, status: str) -> None:
    """T2, T3: ``_heading`` reaches the node, and the seed already renders it at 24px."""
    [row], html = _run(make_heading_match(TokenOverride("font-size", "_text_n1", size)))
    assert "font-size: 24px" in html
    assert 'data-node-id="n1"' not in html
    assert (row.status, row.carrier) == (status, "n1")


def test_cta_property_without_a_hook_is_plumbing() -> None:
    """T4."""
    override = TokenOverride("border-style", "_cta", "dashed")
    [row], _ = _run(make_match("cta-button", _CTA_FILLS, [override], buttons=[_SHOP]))
    assert (row.status, row.carrier) == ("plumbing", "b1")


@pytest.mark.parametrize(
    ("slug", "text_slot"), [("event-card", "event_name"), ("product-card", "title")]
)
def test_card_border_is_not_read_as_the_buttons(slug: str, text_slot: str) -> None:
    """T5: "unplaced" is ruled out too, or a button that was never found would pass.

    In product-card the bordered card is the button's nearest table, so only the
    "nothing but the button's label" rule keeps its border out.
    """
    override = TokenOverride("border-color", "_cta", "#e0e0e0")
    fills = [SlotFill(text_slot, "Hello"), *_CTA_FILLS]
    match = make_match(slug, fills, [override], texts=[_HELLO], buttons=[_SHOP])
    [row], html = _run(match)
    assert html.index("border: 1px solid #e0e0e0") < html.index("Shop")
    assert row.status not in {"delivered", "unplaced"}


def test_missing_image_radius_defaults_to_zero() -> None:
    """T6: the ``img`` is found by its ``src``, because it has no node anchor."""
    overrides = [
        TokenOverride("border-top-left-radius", "_image_img7", "0px"),
        TokenOverride("border-top-right-radius", "_image_img7", "6px"),
    ]
    fills = [SlotFill("image_url", "/api/v1/design-sync/assets/c/img7.png", "image")]
    images = [ImagePlaceholder("img7", "Photo")]
    rows, html = _run(make_match("full-width-image", fills, overrides, images=images))
    assert "img7.png" in html
    assert "data-node-id" not in html
    assert [row.status for row in rows] == ["delivered", "plumbing"]


def test_text_missing_from_the_html_is_unplaced() -> None:
    """T7: the section has the node, but no slot was filled with it."""
    override = TokenOverride("font-size", "_text_n2", "40.0px")
    [row], html = _run(make_heading_match(override, texts=[TextBlock("n2", "Goodbye")]))
    assert "Goodbye" not in html
    assert row.status == "unplaced"


def test_exact_text_wins_over_containing_text() -> None:
    """T8: underlining only "Woman", the first link, tells the two elements apart."""
    texts = [TextBlock("woman", "Woman"), TextBlock("man", "Man")]
    match = match_section(EmailSection(EmailSectionType.NAV, "s1", "Nav", texts=texts), 0)
    assert match.component_slug == "navigation-bar"
    overrides = [
        TokenOverride("text-decoration", "_outer", "underline"),
        TokenOverride("text-decoration", "_text_man", "underline"),
    ]
    [_, row], html = _run(replace(match, token_overrides=overrides))
    underline, woman = html.index("text-decoration:underline"), html.index(">Woman<")
    assert underline < woman < html.index("text-decoration:none") < html.index(">Man<")
    assert (row.carrier, row.found) == ("man", "none")
    assert row.status != "delivered"


@pytest.mark.parametrize("case", [path.name for path in discover_cases()])
def test_recording_leaves_the_html_alone(case: str) -> None:
    """T9: the plain capture runs first, so it cannot see the census's own patches."""
    plain = capture_case(case).html
    recorded, captured = census.census_case(case)
    assert recorded.rows
    assert captured.html == plain


def test_stepwise_and_batch_mismatch_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """T10: two single calls append "11", one call with the whole list appends "2"."""

    def count_overrides(_self: object, html: str, overrides: list[TokenOverride]) -> str:
        return f"{html}{len(overrides)}"

    monkeypatch.setattr(ComponentRenderer, "_apply_token_overrides", count_overrides)
    match = make_heading_match(
        TokenOverride("color", "_heading", "#123456"),
        TokenOverride("color", "_body", "#123456"),
    )
    assert ComponentRenderer().render_section(match).html  # the patch alone does not raise
    with pytest.raises(RuntimeError):
        _run(match)


def test_text_inherits_from_the_wrapper_around_its_section() -> None:
    """T11: a wrapper's CSS ``text-align`` reaches the text; ``align`` on a ``td`` does not.

    Chromium passes the CSS property into a nested table, but not the attribute.
    """
    override = TokenOverride("text-align", "_text_n1", "left")
    match = make_match("event-card", [SlotFill("event_name", "Hello")], [override], texts=[_HELLO])
    [alone], html = _run(match)
    assert "text-align" not in html
    assert alone.status == "delivered"

    renderer = ComponentRenderer()
    css = renderer.render_peel_row([match.section], [renderer.render_section(match)]).html
    assert "<!-- section:section_0 -->" in css
    [row], _ = _run(match, census.surroundings(css))
    assert row.found == "center"
    assert row.status != "delivered"

    attribute = css.replace(
        '<td style="font-size: 0; text-align: center;', '<td align="center" style="font-size: 0;'
    )
    assert '<td align="center"' in attribute
    assert "text-align" not in attribute
    [row], _ = _run(match, census.surroundings(attribute))
    assert row.status == "delivered"
