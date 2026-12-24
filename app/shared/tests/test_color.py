"""Which text colours can be read on an email's backgrounds."""

from __future__ import annotations

import pytest

from app.shared.color import readable_text_color, text_backgrounds


@pytest.mark.parametrize(
    ("own", "brand", "backgrounds", "expected"),
    [
        pytest.param("#1a1a1a", "#333333", [("#ffffff", "#ffffff")], "#333333", id="brand-reads"),
        pytest.param(
            "#ffffff", "#333333", [("#e84e0f", "#101010")], "#ffffff", id="own-reads-after-repaint"
        ),
        pytest.param(
            "#999999",
            "#ffffff",
            [("#ffffff", "#ffffff")],
            "#999999",
            id="template-wrote-it-below-3-to-1",
        ),
        pytest.param(
            "#ffffff", "#ffffff", [("#e84e0f", "#ffd6e0")], "#000000", id="repaint-turned-pale"
        ),
        pytest.param(
            "#1a1a1a", "#333333", [("#ffffff", "#101010")], "#ffffff", id="repaint-turned-dark"
        ),
    ],
)
def test_readable_text_color(
    own: str, brand: str, backgrounds: list[tuple[str, str]], expected: str
) -> None:
    assert readable_text_color(own, brand, backgrounds) == expected


def test_text_backgrounds_gives_each_background_as_written_and_as_shown() -> None:
    html = (
        '<table style="background-color: #E84E0F;"><tr><td style="color: #ffffff;">Buy</td>'
        '</tr></table><div style="color: #333333;">Hi</div>'
    )
    behind = text_backgrounds(html, lambda color: {"#e84e0f": "#ffd6e0"}.get(color, color))
    assert behind == {
        html.index("#ffffff"): [("#e84e0f", "#ffd6e0")],
        html.index("#333333"): [("#ffffff", "#ffffff")],
    }
