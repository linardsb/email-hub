"""CSS shorthand expansion utility.

Expands shorthand CSS properties (font, padding, margin, border, background)
into their longhand equivalents, so the compiler can look each one up in the ontology.
"""

from __future__ import annotations

import re

from .scanner import split_important, split_top_level

_BOX_PROPS = frozenset({"padding", "margin"})
_BORDER_STYLES = frozenset(
    {
        "none",
        "hidden",
        "dotted",
        "dashed",
        "solid",
        "double",
        "groove",
        "ridge",
        "inset",
        "outset",
    }
)


def expand_shorthands(css_text: str) -> str:
    """Expand shorthand declarations in a semicolon-delimited CSS string.

    Returns the CSS text with shorthands replaced by their longhand equivalents.
    """
    parts: list[str] = []
    for segment in split_top_level(css_text, ";"):
        prop, colon, val = segment.partition(":")
        if not colon:
            parts.append(segment)
            continue
        prop = prop.strip().lower()
        value, important = split_important(val)
        suffix = " !important" if important else ""
        expanded = expand_declaration(prop, value) or [(prop, value)]
        parts.extend(f"{p}: {v}{suffix}" for p, v in expanded)

    return "; ".join(parts)


def expand_declaration(prop: str, val: str) -> list[tuple[str, str]] | None:
    """The longhands of one declaration, given its value without ``!important``.

    Returns None when it is not a shorthand, or holds a value this module cannot read.
    """
    if prop in _BOX_PROPS:
        return _expand_box(prop, val)
    if prop == "border":
        return _expand_border(val)
    if prop == "background":
        return _expand_background(val)
    if prop == "font":
        return _expand_font(val)
    return None


def _expand_box(prop: str, val: str) -> list[tuple[str, str]] | None:
    """Expand padding/margin shorthand."""
    tokens = split_top_level(val, " ")
    if len(tokens) == 1:
        top = right = bottom = left = tokens[0]
    elif len(tokens) == 2:
        top = bottom = tokens[0]
        right = left = tokens[1]
    elif len(tokens) == 3:
        top, right, bottom = tokens[0], tokens[1], tokens[2]
        left = tokens[1]
    elif len(tokens) == 4:
        top, right, bottom, left = tokens
    else:
        return None

    return [
        (f"{prop}-top", top),
        (f"{prop}-right", right),
        (f"{prop}-bottom", bottom),
        (f"{prop}-left", left),
    ]


def _expand_border(val: str) -> list[tuple[str, str]]:
    """Expand border shorthand."""
    tokens = split_top_level(val, " ")
    result: list[tuple[str, str]] = []
    for token in tokens:
        if re.match(r"^\d", token):
            result.append(("border-width", token))
        elif token.lower() in _BORDER_STYLES:
            result.append(("border-style", token))
        else:
            result.append(("border-color", token))
    return result or [("border", val)]


_BACKGROUND_TOKENS = {
    "background-image": re.compile(r"url\([^()]{0,200000}\)", re.IGNORECASE),
    "background-color": re.compile(r"#[0-9a-f]{3,8}|rgba?\([^)]{0,200}\)", re.IGNORECASE),
    "background-repeat": re.compile(r"repeat|no-repeat|repeat-x|repeat-y|space|round"),
    "background-position": re.compile(r"top|bottom|left|right|center"),
}


def _expand_background(val: str) -> list[tuple[str, str]] | None:
    """Expand background shorthand, or None when any part of it is not recognised."""
    found: dict[str, list[str]] = {}
    for token in split_top_level(val, " "):
        prop = next((p for p, rx in _BACKGROUND_TOKENS.items() if rx.fullmatch(token)), None)
        if prop is None:
            return None
        found.setdefault(prop, []).append(token)
    return [(prop, " ".join(tokens)) for prop, tokens in found.items()] or None


# Bounded quantifiers prevent polynomial backtracking (py/polynomial-redos).
_FONT_RE = re.compile(
    r"^(italic|oblique)?\s{0,10}"
    r"(small-caps)?\s{0,10}"
    r"(bold|bolder|lighter|normal|\d{3})?\s{0,10}"
    r"(\d{1,6}[\w%]{1,20})\s{0,10}"
    r"(?:/\s{0,10}([\d.]{1,10}[\w%]{0,20}))?"
    r"[\s,]{1,10}(.{1,500})$",
    re.IGNORECASE,
)


def _expand_font(val: str) -> list[tuple[str, str]] | None:
    """Expand font shorthand."""
    m = _FONT_RE.match(val.strip())
    if not m:
        return None
    result: list[tuple[str, str]] = []
    if m.group(1):
        result.append(("font-style", m.group(1)))
    if m.group(2):
        result.append(("font-variant", m.group(2)))
    if m.group(3):
        result.append(("font-weight", m.group(3)))
    result.append(("font-size", m.group(4)))
    if m.group(5):
        result.append(("line-height", m.group(5)))
    result.append(("font-family", m.group(6).strip()))
    return result
