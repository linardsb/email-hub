"""WCAG colour math, and which text colours can be read on an email's backgrounds.

Lives outside ``app.design_sync`` because it has no design-system dependencies
and is reused by the scaffolder agent and other consumers that should not
import from ``design_sync``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence

from bs4 import BeautifulSoup
from bs4.element import NavigableString

# WCAG AA for large text. Below it, text cannot be read at any size.
_MIN_READABLE_CONTRAST = 3.0

_START_TAG_RE = re.compile(r"""(?:[^>"']|"[^"]*"|'[^']*')*""")
_TEXT_COLOR_RE = re.compile(
    r"(?<![\w-])color\s{0,10}:\s{0,10}(#[0-9a-f]{3,6}\b|rgb\()", re.IGNORECASE
)
_BACKGROUND_RE = re.compile(
    r"(?<![\w-])background(?:-color)?\s{0,10}:[^;#\"]{0,200}(#[0-9a-f]{3,6})\b", re.IGNORECASE
)
_BGCOLOR_RE = re.compile(r"\s(?:bg|fill)color=[\"']?(#[0-9a-f]{3,6})\b", re.IGNORECASE)
# An Outlook-only block, but not the ``<!--[if !mso]><!-->`` opener, whose content is not a comment.
_CONDITIONAL_RE = re.compile(r"(<!--\[if [^\]]*\]>)(?!<!-->)(.*?)(<!\[endif\]-->)", re.DOTALL)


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


def text_backgrounds(html: str, recolor: Callable[[str], str]) -> dict[int, list[tuple[str, str]]]:
    """The backgrounds behind the text of each inline text colour, by the offset of that colour.

    An element without its own colour or background shows its parent's, so one colour can
    stand on several. Each background is a pair: as written, and as ``recolor`` will leave it.
    The unpainted page is white. Only hex backgrounds count; VML's ``fillcolor`` paints like
    ``bgcolor``. Elements in Outlook-only conditional comments count, as Outlook shows them.
    Colours in ``<style>`` and in other comments belong to no element and are left out.
    """
    line_starts = [0, *(m.end() for m in re.finditer("\n", html))]
    # Blank the markers, not the content, so that offsets still point into ``html``.
    parsed = _CONDITIONAL_RE.sub(
        lambda m: " " * len(m.group(1)) + m.group(2) + " " * len(m.group(3)), html
    )
    shown: dict[int, tuple[int | None, tuple[str, str]]] = {}
    behind: dict[int, list[tuple[str, str]]] = {}
    for tag in BeautifulSoup(parsed, "html.parser").find_all(True):
        start = line_starts[(tag.sourceline or 1) - 1] + (tag.sourcepos or 0)
        source = m.group() if (m := _START_TAG_RE.match(html, start)) else ""
        color, background = shown.get(id(tag.parent), (None, ("#ffffff", "#ffffff")))
        for own_color in _TEXT_COLOR_RE.finditer(source):
            color = start + own_color.start(1)
        if painted := _BACKGROUND_RE.search(source) or _BGCOLOR_RE.search(source):
            written = painted.group(1).lower()
            background = written, recolor(written)
        shown[id(tag)] = color, background
        has_text = any(type(node) is NavigableString and node.strip() for node in tag.children)
        if color is not None and has_text:
            behind.setdefault(color, []).append(background)
    return behind


def _lowest_contrast(color: str, backgrounds: Iterable[str]) -> float:
    text = relative_luminance(color)
    ratios = (contrast_ratio(text, relative_luminance(background)) for background in backgrounds)
    return min(ratios, default=_MIN_READABLE_CONTRAST)


def is_readable(
    color: str, backgrounds: Iterable[str], *, minimum: float = _MIN_READABLE_CONTRAST
) -> bool:
    """Whether text in this colour has at least this contrast on all these backgrounds."""
    return _lowest_contrast(color, backgrounds) >= minimum


def readable_text_color(own: str, brand: str, backgrounds: Sequence[tuple[str, str]]) -> str:
    """The colour text can take on its backgrounds, given as (written, shown) pairs.

    The brand's colour where it can be read; otherwise the better of the brand's and the text's
    own. Where a repaint left even that reading worse than the text did as written, below
    3:1 or its own contrast as written when that is lower, black or white, whichever reads
    better. Text the template wrote below 3:1 on a background nobody repainted keeps its colour.
    """
    written = [background for background, _ in backgrounds]
    shown = [background for _, background in backgrounds]
    if is_readable(brand, shown):
        return brand
    best = max(brand, own, key=lambda color: _lowest_contrast(color, shown))
    if _lowest_contrast(best, shown) >= min(_MIN_READABLE_CONTRAST, _lowest_contrast(own, written)):
        return best
    return max("#000000", "#ffffff", key=lambda color: _lowest_contrast(color, shown))
