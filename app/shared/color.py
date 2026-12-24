"""WCAG colour math, and which text colours can be read on an email's backgrounds.

Lives outside ``app.design_sync`` because it has no design-system dependencies
and is reused by the scaffolder agent and other consumers that should not
import from ``design_sync``.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from bs4 import BeautifulSoup

# WCAG AA for large text. Below it, text cannot be read at any size.
_MIN_READABLE_CONTRAST = 3.0

_TEXT_COLOR_RE = re.compile(r"(?<![\w-])color\s{0,10}:\s{0,10}(#[0-9a-f]{3,6})\b", re.IGNORECASE)
_BACKGROUND_RE = re.compile(
    r"(?<![\w-])background(?:-color)?\s{0,10}:\s{0,10}(#[0-9a-f]{3,6})\b", re.IGNORECASE
)
_BGCOLOR_RE = re.compile(r"\sbgcolor=[\"']?(#[0-9a-f]{3,6})\b", re.IGNORECASE)


def relative_luminance(hex_color: str) -> float:
    """Calculate WCAG relative luminance of a hex colour (0=black, 1=white)."""
    hex_clean = hex_color.lstrip("#")
    if len(hex_clean) == 3:
        hex_clean = "".join(c * 2 for c in hex_clean)
    if len(hex_clean) != 6:
        return 0.0
    try:
        r, g, b = int(hex_clean[0:2], 16), int(hex_clean[2:4], 16), int(hex_clean[4:6], 16)
    except ValueError:
        return 0.0

    def _linearize(val: int) -> float:
        srgb = val / 255.0
        return srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def contrast_ratio(lum1: float, lum2: float) -> float:
    """WCAG contrast ratio between two luminances."""
    lighter = max(lum1, lum2)
    darker = min(lum1, lum2)
    return (lighter + 0.05) / (darker + 0.05)


def text_backgrounds(html: str, recolor: Callable[[str], str]) -> dict[int, str]:
    """The background behind each inline text colour in ``html``, by the offset of that colour.

    Painted backgrounds are given as ``recolor`` will leave them. An element that paints none
    shows its parent's, and the page itself is white.
    Colours in ``<style>`` and in comments (MSO, VML) belong to no element and are left out.
    """
    line_starts = [0, *(m.end() for m in re.finditer("\n", html))]
    painted: dict[int, str] = {}
    behind: dict[int, str] = {}
    for tag in BeautifulSoup(html, "html.parser").find_all(True):
        start = line_starts[(tag.sourceline or 1) - 1] + (tag.sourcepos or 0)
        source = html[start : html.find(">", start)]
        own = _BACKGROUND_RE.search(source) or _BGCOLOR_RE.search(source)
        background = (
            recolor(own.group(1).lower()) if own else painted.get(id(tag.parent), "#ffffff")
        )
        painted[id(tag)] = background
        for color in _TEXT_COLOR_RE.finditer(source):
            behind[start + color.start(1)] = background
    return behind


def readable_text_color(own: str, brand: str, background: str) -> str:
    """The brand's text colour, or the text's own where the brand's is unreadable."""
    behind = relative_luminance(background)
    contrast = contrast_ratio(relative_luminance(brand), behind)
    if contrast >= _MIN_READABLE_CONTRAST:
        return brand
    return own if contrast_ratio(relative_luminance(own), behind) > contrast else brand
