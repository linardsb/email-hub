"""Which text colours can be read on an email's backgrounds."""

from __future__ import annotations

import pytest

from app.shared.color import is_readable, readable_text_color, text_backgrounds


@pytest.mark.parametrize(
    ("own", "brand", "backgrounds", "expected"),
    [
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


def test_is_readable_takes_a_higher_minimum() -> None:
    """#1a1a1a on #767676 is 3.83:1, white 4.54:1."""
    assert not is_readable("#1a1a1a", ["#767676"], minimum=4.5)
    assert is_readable("#ffffff", ["#767676"], minimum=4.5)


def test_is_readable_asks_for_three_to_one_by_default() -> None:
    """On black, #5a5a5a is 3.045:1 and #595959 is 2.998:1."""
    assert is_readable("#5a5a5a", ["#000000"])
    assert not is_readable("#595959", ["#000000"])
