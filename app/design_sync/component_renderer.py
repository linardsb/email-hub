"""Render EmailSections using pre-built component HTML templates with slot filling."""

from __future__ import annotations

import dataclasses
import html
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from app.core.logging import get_logger
from app.design_sync.component_matcher import (
    _STACK_NATURAL_WIDTH_MAX,
    ComponentMatch,
    SlotFill,
    TokenOverride,
    _button_fill,
    _cta_radius_css,
    _safe_color,
    _vml_button_spec,
    render_composite,
)
from app.design_sync.figma.layout_analyzer import ButtonElement, EmailSection
from app.design_sync.font_stacks import font_stack
from app.design_sync.sibling_detector import BandRule, RepeatingGroup
from app.design_sync.vml_button import VmlButton, render_vml_button
from app.shared.color import is_readable

logger = get_logger(__name__)

_PLACEHOLDER_IN_OUTPUT_RE = re.compile(
    r'data-slot="([^"]*)"[^>]*>'
    r"\s*(?:Section Heading|Editorial heading|Image caption|Lorem ipsum)",
    re.IGNORECASE,
)

# Opening tag of a text-content cell. Only <td> carries leaked text seed
# literals (headings, body, captions). <span> CTA/link labels live inside an
# <a> — blanking them would leave an empty clickable link, so they are left for
# the CTA pass; <img>/<a>/<video>/<table> data-slots are structural. None of
# those are blanked by the post-fill pass.
_TEXT_SLOT_OPEN_RE = re.compile(r'<td\b[^>]*\bdata-slot="([^"]+)"[^>]*>')

# Legally-required footer fields. When unfilled, keep their seed literal as a
# compliance fallback instead of blanking to empty. The converter is
# self-sufficient — `RepairPipeline`/BrandRepair is deliberately NOT wired into
# `convert_document` (Track F/F5) — so preserving these seed literals IS the
# compliance mechanism, not a fallback for a downstream repair that never runs.
# `footer_legal` carries the email-footer seed's unsubscribe/preferences/address
# rows; `_fills_footer` always replaces them with its own (G8). The other slugs
# (`footer.html`, `footer-minimal.html`, …) keep their `copyright`/`company_name`/
# `company_address`/`unsub_text` identity that CAN-SPAM and GDPR require when a
# builder emits no fill.
_PRESERVE_UNFILLED_SLOTS = frozenset(
    {
        "copyright",
        "company_name",
        "company_address",
        "footer_legal",
        "unsub_text",
        # T1: the social-icons "Follow us" default stays on icon-only sections;
        # _fills_social blanks it explicitly when the design has its own text.
        "social_label",
    }
)

# Per template, the slots that lose their whole row when a builder empties them on
# purpose, so no padded blank row remains and the section's padding goes around the
# rows that are left (T1/F1). Keyed by template: other ones use the same slot
# names and keep the row.
_COLLAPSE_ON_EMPTY_FILL: dict[str, frozenset[str]] = {
    "social-icons": frozenset({"social_label"}),
    "event-card": frozenset({"date", "location", "description"}),
}

# Inline text-formatting tags that may legitimately appear inside a leaked text
# seed (a bold word, a line break). Any *other* child element marks a structural
# slot.
_INLINE_FORMAT_TAG_RE = re.compile(
    r"</?(?:br|strong|em|b|i|u|sub|sup|small)\b[^>]*>", re.IGNORECASE
)

# CTA label slots that live inside a clickable ``<a>``. When a section has no
# button its builder emits an empty fill (F4a) or none at all; either way the
# anchor is removed whole rather than blanked (B3: no empty clickable anchors) —
# see :meth:`ComponentRenderer._prune_unfilled_ctas`.
_CTA_TEXT_SLOTS = ("cta_text", "link_text", "primary_text", "secondary_text")


def _is_blankable_text(inner: str) -> bool:
    """Return True when ``inner`` is a bare text seed safe to blank.

    A leaked seed literal is text — optionally with inline formatting. Strips
    inline-format tags and ``&nbsp;`` padding; returns True only when visible
    text remains and no structural child element (``<div>``, ``<table>``,
    ``<a>``, ``<img>``, a nested data-slot) is present. Structural slots — the
    divider line, nav links, the social row — keep their seed content because it
    *is* the intended output, not a placeholder to strip.
    """
    without_inline = _INLINE_FORMAT_TAG_RE.sub("", inner)
    if "<" in without_inline:
        return False
    return without_inline.replace("&nbsp;", "").strip() != ""


# A8 (Phase 53 D2) — the two width surfaces a column seed hardcodes per column:
# the MSO ghost-table ``<td width="N" valign="top"`` and the inline-block
# ``<div class="column" … max-width: Npx``. Rewritten together from measured
# design fractions so Outlook and modern clients can't diverge.
_COLUMN_TD_WIDTH_RE = re.compile(r'(<td width=")(\d+)(" valign="top")')
_COLUMN_DIV_MAXWIDTH_RE = re.compile(r'(<div class="column"[^>]*?max-width:\s*)(\d+)(px)')
# Fractions within this absolute deviation of equal keep the seed's equal
# widths (existing equal-column baselines stay byte-stable).
_COLUMN_FRACTION_TOLERANCE = 0.05
# G7 (M6) — a column-layout section is a hug-content (auto-layout HUG) row when
# its design columns sum to at most this fraction of the section's own width.
# c7 user-info: Sum240 / 440 = 0.55 (hug); product cards Sum500 / 560 = 0.89 (fill).
_HUG_MAX_FRACTION = 0.7
# G7 (M6) — validate a column stroke color before it reaches inline CSS (a
# malformed/injection value is dropped, never emitted as a border).
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}){1,2}$")
# F9 (phase-53f-column-width-budget) — the fixed-width MSO ghost table whose
# first cell is a column cell. The outer section table and the RC-F7 card
# wrapper carry width="100%", so neither can match.
_COLUMN_GHOST_TABLE_WIDTH_RE = re.compile(
    r'(<table\b[^>]*\bwidth=")(\d+)("[^>]*>\s*<tr>\s*<td width="\d+" valign="top")'
)
# The RC-F7 card wrapper's cell: when present, it is the cell that takes the
# section's padding (``_apply_section_padding``).
_CARD_WRAPPER_CELL_RE = re.compile(
    r'<table\b[^>]*\bclass="product-card _inner"[^>]*>\s*<tr>\s*<td\b[^>]*\bstyle="([^"]*)"'
)
_PADDING_PX_RE = re.compile(r"(-?\d+(?:\.\d+)?)px")


def _distribute_widths(total: int, fractions: tuple[float, ...]) -> list[int]:
    """Split ``total`` px by fractions; the last column absorbs rounding."""
    widths = [int(total * f) for f in fractions[:-1]]
    widths.append(total - sum(widths))
    return widths


def _style_horizontal_padding_px(style: str) -> int:
    """Left+right padding (px) of a style-attribute body, CSS order semantics.

    The ``padding:`` shorthand (1/2/3/4-value) sets both sides; a later
    ``padding-left``/``padding-right`` longhand overrides its side (the
    section padding is set as longhands after a non-px shorthand). Non-px values are
    unknowable at render time and contribute nothing — every renderer-emitted
    inset is integer px, and "no shrink" is the fail-safe direction.
    """

    def _px(raw_value: str) -> float | None:
        raw_value = raw_value.strip()
        if raw_value == "0":
            return 0.0
        m = _PADDING_PX_RE.fullmatch(raw_value)
        return float(m.group(1)) if m else None

    left = right = 0.0
    for decl in style.split(";"):
        prop, _, raw = decl.partition(":")
        prop = prop.strip().lower()
        if prop == "padding":
            parts = raw.split()
            if not parts:
                continue
            if len(parts) == 1:
                lr_tokens = (parts[0], parts[0])
            elif len(parts) in (2, 3):
                lr_tokens = (parts[1], parts[1])
            else:
                lr_tokens = (parts[3], parts[1])
            l_px, r_px = _px(lr_tokens[0]), _px(lr_tokens[1])
            if l_px is not None:
                left = l_px
            if r_px is not None:
                right = r_px
        elif prop == "padding-left":
            value = _px(raw)
            if value is not None:
                left = value
        elif prop == "padding-right":
            value = _px(raw)
            if value is not None:
                right = value
    return int(left + right)


# G2 (M9) — the text-block cells whose padding shorthand the h-padding budget may
# shrink: the heading/body slots and the button row under them (``render_composite``),
# which lines up with them. Slug-gated at both call sites, so only the text-block
# seed is ever touched.
_TEXT_SLOT_HB_STYLE_RE = re.compile(
    r'(<td\b[^>]*\bdata-slot="(?:heading|body)"[^>]*style="|<td align="\w+" style=")([^"]*)(")'
)
_PADDING_SHORTHAND_VALUE_RE = re.compile(r"padding\s*:\s*([^;\"]+)")


def _images_fill_section(section: EmailSection, container_width: int) -> bool:
    """Whether every image spans the section's content box, so its place is known.

    The converter records no x for an image, so one with room beside it could sit
    anywhere. In a 600 email, a stack with an image below the stacked-image pin
    keeps its output. ``render_peel_row`` sizes the cells of a split row, so the
    container says nothing about them.
    """
    widths = [img.width for img in section.images if img.width]
    if container_width <= 600 and len(widths) > 1 and min(widths) < _STACK_NATURAL_WIDTH_MAX:
        return False
    if section.peel_row_id is not None:
        return True
    left = 0 if section.padding_left is None else section.padding_left
    right = 0 if section.padding_right is None else section.padding_right
    return all(width > container_width - left - right - 1 for width in widths)


def _section_has_explicit_h_padding(section: EmailSection) -> bool:
    """True when the design supplied left/right padding for the section (G2, M9).

    That padding goes around the section's rows (``_apply_section_padding``) and is
    design truth — the h-padding budget must not fight it.
    """
    return section.padding_left is not None or section.padding_right is not None


def _expand_padding_shorthand(value: str) -> tuple[float, float, float, float] | None:
    """Expand a px-only ``padding:`` shorthand value to (top, right, bottom, left).

    Returns ``None`` for non-px units or malformed values — "no shrink" is the
    fail-safe direction (mirrors :func:`_style_horizontal_padding_px`).
    """
    values: list[float] = []
    for part in value.split():
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:px)?", part.strip())
        if m is None:
            return None
        values.append(float(m.group(1)))
    if len(values) == 1:
        return (values[0], values[0], values[0], values[0])
    if len(values) == 2:
        return (values[0], values[1], values[0], values[1])
    if len(values) == 3:
        return (values[0], values[1], values[2], values[1])
    if len(values) == 4:
        return (values[0], values[1], values[2], values[3])
    return None


def _format_padding_shorthand(top: float, right: float, bottom: float, left: float) -> str:
    """Render four px sides back to the shortest equivalent CSS shorthand."""

    def _px(v: float) -> str:
        if v == 0:
            return "0"
        return f"{int(v)}px" if v.is_integer() else f"{v}px"

    if right == left:
        if top == bottom:
            if top == right:
                return _px(top)
            return f"{_px(top)} {_px(right)}"
        return f"{_px(top)} {_px(right)} {_px(bottom)}"
    return f"{_px(top)} {_px(right)} {_px(bottom)} {_px(left)}"


_PADDING_SIDES = ("top", "right", "bottom", "left")
_PADDING_DECL_RE = re.compile(r'(?<![-\w])padding\s*:\s*([^;"]+)')
_PADDING_SIDE_DECL_RE = re.compile(r'(?<![-\w])padding-(top|right|bottom|left)\s*:\s*([^;"]+);?')
_STYLE_ATTR_RE = re.compile(r'(?<![-\w])style="([^"]*)"')
_ROOT_ROW_TOKEN_RE = re.compile(r"<(/?)(table|tr|td|th)\b[^>]*>")


def _set_padding_sides(style: str, sides: dict[str, float]) -> str:
    """Set ``sides`` of a cell's padding and keep the cell's own value on the others.

    The cell's ``padding:`` and ``padding-*`` declarations fold into one shorthand,
    so a side is set once and never sits beside an older value. When a value is not
    in px it stays, and the sides are set as longhands after it.
    """
    longhands = {
        m[1]: _expand_padding_shorthand(m[2]) for m in _PADDING_SIDE_DECL_RE.finditer(style)
    }
    shorthand = _PADDING_DECL_RE.search(style)
    own = _expand_padding_shorthand(shorthand[1]) if shorthand else (0.0, 0.0, 0.0, 0.0)
    if own is None or None in longhands.values():
        for side, value in sides.items():
            style = ComponentRenderer._upsert_style_decl(
                style, f"padding-{side}", f"{int(value)}px"
            )
        return style
    values: dict[str, float] = dict(zip(_PADDING_SIDES, own, strict=True))
    values.update({side: v[0] for side, v in longhands.items() if v is not None})
    values.update(sides)
    decl = "padding:" + " ".join(f"{int(values[side])}px" for side in _PADDING_SIDES)
    style = _PADDING_SIDE_DECL_RE.sub("", style)
    shorthand = _PADDING_DECL_RE.search(style)
    if shorthand:
        return style[: shorthand.start()] + decl + style[shorthand.end() :]
    sep = "" if not style.strip() or style.rstrip().endswith(";") else ";"
    return f"{style}{sep}{decl};"


def _px_value(value: str) -> float:
    """A ``Npx`` override value as a number."""
    return float(value.strip().removesuffix("px"))


def _pad_cell(html_str: str, start: int, end: int, sides: dict[str, float]) -> str:
    """Set ``sides`` on the cell open tag (``<td>`` or ``<th>``) at ``html_str[start:end]``."""
    tag = html_str[start:end]
    style = _STYLE_ATTR_RE.search(tag)
    if style is None:
        new_tag = f'{tag[:-1]} style="{_set_padding_sides("", sides)}">'
    else:
        new_tag = tag[: style.start(1)] + _set_padding_sides(style[1], sides) + tag[style.end(1) :]
    return html_str[:start] + new_tag + html_str[end:]


_CELL_FIXED_TABLE_RE = re.compile(r'\s*(<table\b[^>]*\bwidth="(\d+)"[^>]*>)')


def _fit_cell_table(html_str: str, scan: str, at: int, box: int) -> str:
    """Fit the fixed-width table that opens a padded cell's content to the box left.

    ``at`` is where the cell's open tag ends; ``scan`` is ``html_str`` with its comments
    blanked. The table becomes fluid, capped at its own width or ``box``, whichever is
    smaller, so the padding cannot push it past the section on a desktop or a phone.
    """
    m = _CELL_FIXED_TABLE_RE.match(scan, at)
    if m is None:
        return html_str
    cap = min(int(m[2]), box)
    tag = re.sub(r'\bwidth="\d+"', f'width="{cap}"', html_str[m.start(1) : m.end(1)], count=1)
    tag = re.sub(r"(?<![-\w])width:\s*\d+px;?", "", tag)
    fluid = f"width:100%;max-width:{cap}px;"
    tag = (
        tag.replace('style="', f'style="{fluid}', 1)
        if 'style="' in tag
        else f'{tag[:-1]} style="{fluid}">'
    )
    return html_str[: m.start(1)] + tag + html_str[m.end(1) :]


def _root_rows(scan: str) -> list[list[tuple[int, int]]]:
    """The first table's own rows, each as the spans of its own cell (``<td>``, ``<th>``) open tags.

    ``scan`` has its comments blanked, so Outlook-only tables do not count. Cells of
    tables nested in a cell belong to that cell.
    """
    root = re.search(r"<table\b[^>]*>", scan)
    if root is None:
        return []
    rows: list[list[tuple[int, int]]] = []
    depth = 0
    for token in _ROOT_ROW_TOKEN_RE.finditer(scan, root.end()):
        closing, tag = token[1], token[2]
        if tag == "table":
            if closing and depth == 0:
                break
            depth += -1 if closing else 1
        elif depth == 0 and not closing:
            if tag == "tr":
                rows.append([])
            elif rows:
                rows[-1].append(token.span())
    return [row for row in rows if row]


def _find_matching_close(html_str: str, tag_name: str, start: int) -> int | None:
    """Return the index of the ``</tag_name>`` closing the element at ``start``.

    Counts nested same-tag depth. A footer ``<td>`` whose cell wraps a layout
    ``<table>`` of ``<td>`` rows has nested same-tag children; a naive
    ``.*?</td>`` match stops at the first inner ``</td>`` and truncates the cell
    (Mode A2). This walks same-tag open/close tokens from ``start``, incrementing
    depth on a start tag and decrementing on an end tag, and returns the index of
    the end tag that brings depth back to zero. Returns ``None`` when the markup
    is unbalanced.
    """
    depth = 1
    token_re = re.compile(rf"<(/?){re.escape(tag_name)}\b[^>]*?(/?)>", re.DOTALL)
    for match in token_re.finditer(html_str, start):
        if match.group(1):  # closing tag: </tag>
            depth -= 1
            if depth == 0:
                return match.start()
        elif not match.group(2):  # opening start tag (not self-closing)
            depth += 1
    return None


# Lazy-loaded to avoid circular imports
_seed_cache: dict[str, dict[str, Any]] | None = None


def _load_seeds() -> dict[str, dict[str, Any]]:
    """Load component seeds by slug. Cached on first call."""
    global _seed_cache
    if _seed_cache is not None:
        return _seed_cache

    from app.components.data.seeds import COMPONENT_SEEDS

    _seed_cache = {seed["slug"]: seed for seed in COMPONENT_SEEDS}
    return _seed_cache


# CE-11: the converter's VML buttons come from ``vml_button.render_vml_button``
# only. A seed's static ``<v:roundrect>`` twin (cta-button) is dropped at load
# and its ``!mso`` wrapper unwrapped, so the HTML button is the template.
_SEED_VML_RE = re.compile(
    r"<!--\[if mso\]>\s*<v:roundrect\b.*?</v:roundrect>\s*<!\[endif\]-->\s*"
    r"<!--\[if !mso\]><!-->(.*?)<!--<!\[endif\]-->",
    re.DOTALL,
)
_VML_CTA_ANCHOR_RE = re.compile(
    r'<a\b[^>]*\bdata-slot="(cta_url|primary_url|secondary_url|primary_cta_url|secondary_cta_url)"'
    r"[^>]*>(.*?)</a>",
    re.DOTALL,
)
_COMMENT_SPAN_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_TABLE_TAG_RE = re.compile(r"<(/?)table\b[^>]*>")
_OUTLOOK_ONLY_BLOCK_RE = re.compile(r"<!--\[if (?!!)[^\]]*mso[^\]]*\]>.*?<!\[endif\]-->", re.DOTALL)
# An Outlook-only block matches whole, so a ``<table>`` match is a visible one.
_OUTLOOK_ONLY_BLOCK_OR_TABLE_RE = re.compile(
    rf"{_OUTLOOK_ONLY_BLOCK_RE.pattern}|<table\b[^>]*>", re.DOTALL
)
# Rule 11 sizes a card from the design and marks it ``align`` + ``wf``; no seed the
# matcher picks has a full-bleed table with both.
_DESIGN_CARD_RE = re.compile(
    r'(?=[^>]*\balign="center")(?=[^>]*\bclass="(?:[^"]*\s)?wf[\s"])'
    r'[^>]*(?:\bwidth="|[\s";]width:\s*)(600|640)(?!\d)'
)
_NON_MSO_MARKER_RE = re.compile(r"<!--\[if !mso\]><!-->|<!--<!\[endif\]-->")
_NON_MSO_SPAN_RE = re.compile(r"<!--\[if !mso\]><!-->.*?<!--<!\[endif\]-->", re.DOTALL)
_TWIN_TEXT_COLOR_RE = re.compile(r"(?<!-)color:\s*(#[0-9a-fA-F]{3,6})\b")
_TWIN_BORDER_RE = re.compile(r"border:\s*(\d+)px\s+solid\s+(#[0-9a-fA-F]{3,6})\b")
_TWIN_FILL_RE = re.compile(r'(?:\bbgcolor="|background(?:-color)?:\s*)(#[0-9a-fA-F]{3,6})\b')
_HREF_RE = re.compile(r'\bhref="([^"]*)"')
# What paints a button's own tags: its fill and outline, not its corners.
_BUTTON_TAG_RE = re.compile(r"<(?:table|tr|td|a)\b[^>]*>")
_BGCOLOR_ATTR_RE = re.compile(r'\s+bgcolor="[^"]*"')
_PAINT_DECL_RE = re.compile(
    r"(?<![-\w])(?:background[-a-z]*|border(?:-(?:top|right|bottom|left))?(?:-(?:color|width|style))?)"
    r'\s*:[^;"]*;?\s*'
)
_RADIUS_DECL_RE = re.compile(
    r'(?<![-\w])(?:-[a-z]+-)?border(?:-[a-z]+-[a-z]+)?-radius\s*:[^;"]*;?\s*'
)
# A see-through VML button and the HTML twin that other clients show.
_TRANSPARENT_PAIR_RE = re.compile(
    r'<v:roundrect\b[^>]*\bfill="f"[^>]*>.*?<center style="color:(#[0-9a-fA-F]{3,6})\b'
    r".*?<!--\[if !mso\]><!-->(.*?)<!--<!\[endif\]-->",
    re.DOTALL,
)
_BOX_TAG_RE = re.compile(r"<(/?)(?:table|tr|td|div)\b[^>]*>")
_DARK_BACKGROUND_RULE_RE = re.compile(
    r"([^{}]+)\{\s*background-color:\s*(#[0-9a-fA-F]{3,6}|rgba\(0,\s*0,\s*0\b)[^;{}]*!important"
)
_BACKGROUND_DECL_RE = re.compile(r"(?<![-\w])background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,6}\b)?")
_GRADIENT_STOPS_RE = re.compile(r"background-image\s*:\s*linear-gradient\(([^)]*)\)")
_HEX_IN_CSS_RE = re.compile(r"#[0-9a-fA-F]{3,6}\b")
# Below this a label is as good as invisible: black on #333333 has 1.66. Above it the
# design's own colour stays, such as orange #ffa500 on white with 1.97.
_MIN_VISIBLE_CONTRAST = 1.7
# WCAG AA for text of normal size, which a footer's links and legal lines are.
_MIN_TEXT_CONTRAST = 4.5
_FOOTER_LEGAL_CELL_RE = re.compile(r'<td\b[^>]*\bdata-slot="footer_legal"[^>]*>')
_FOOTER_LEGAL_STYLE_RE = re.compile(
    r'(<(?:td|a)\b[^>]*\bclass="footer-(?:text|link)"[^>]*\bstyle=")([^"]*)'
)
_RULE_CLASS_RE = re.compile(r"\.([\w-]+)\s*(?:,|$)")
_CLASS_ATTR_RE = re.compile(r'\bclass="([^"]*)"')
_TAG_STRIP_RE = re.compile(r"<[^>]+>")


def _strip_seed_vml(template: str) -> str:
    """Drop a seed ``<v:roundrect>`` twin and unwrap its ``!mso`` HTML button."""
    return _SEED_VML_RE.sub(r"\1", template)


def _visible_text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG_STRIP_RE.sub(" ", fragment)).split())


def _open_tags(scan: str, tag_re: re.Pattern[str], start: int, end: int) -> Iterator[re.Match[str]]:
    """The tags matched by ``tag_re`` that are still open at ``end``, innermost first."""
    stack: list[re.Match[str]] = []
    for tag in tag_re.finditer(scan, start, end):
        if tag.group(1):
            if stack:
                stack.pop()
        else:
            stack.append(tag)
    return reversed(stack)


def _chrome_span(html_str: str, a_start: int, a_end: int, label: str) -> tuple[int, int]:
    """Span of the markup a VML button replaces for Outlook (CE-11 D6).

    The innermost ``<table>`` that truly encloses the anchor (a tag-stack scan,
    so a closed sibling table before the anchor is skipped) when it holds only
    this button: no nested table, no image, exactly one ``<a>`` and visible text
    equal to the label. Otherwise the anchor alone. Hiding anything wider from
    Outlook would drop the enclosing layout tags from its view.
    """
    # Table tags inside comments (MSO ghost tables) are not structure: blank
    # them, keeping offsets, before the scan and the close search.
    scan = _COMMENT_SPAN_RE.sub(lambda c: " " * len(c.group(0)), html_str)
    open_tag = next(_open_tags(scan, _TABLE_TAG_RE, 0, a_start), None)
    if open_tag is None:
        return a_start, a_end
    close = _find_matching_close(scan, "table", open_tag.end())
    if close is None or close < a_end:
        return a_start, a_end
    end = html_str.index(">", close) + 1
    body = html_str[open_tag.end() : end]
    if (
        "<table" in body
        or "<img" in body
        or len(re.findall(r"<a\b", body)) != 1
        or _visible_text(body) != label
    ):
        return a_start, a_end
    return open_tag.start(), end


def _add_class(tag: str, name: str) -> str:
    if _CLASS_ATTR_RE.search(tag):
        return _CLASS_ATTR_RE.sub(rf'class="\1 {name}"', tag, count=1)
    return re.sub(r"^<\w+", rf'\g<0> class="{name}"', tag)


def _surface_behind(
    scan: str, end: int, repaints: dict[str, str], *, gradient_stops: bool = False
) -> list[str] | None:
    """The colours shown behind the markup at ``end``; ``None`` for an image or a tint.

    Under a gradient, the solid colour of its box, which Outlook shows; with
    ``gradient_stops``, the gradient's stops, which browsers show.
    ``repaints`` maps a class to the colour a style rule gives it.
    """
    for box in _open_tags(scan, _BOX_TAG_RE, 0, end):
        tag = box.group(0)
        if "background-image" in tag and "url(" in tag:
            return None
        if gradient_stops and (gradient := _GRADIENT_STOPS_RE.search(tag)):
            return _HEX_IN_CSS_RE.findall(gradient.group(1)) or None
        classes = m.group(1).split() if (m := _CLASS_ATTR_RE.search(tag)) else []
        if "background-image" in tag:
            classes = []  # a gradient covers the repainted colour and looks like its own
        if repaint := next((repaints[name] for name in classes if name in repaints), None):
            return [repaint]
        if own := _BACKGROUND_DECL_RE.search(tag):
            return [own.group(1)] if own.group(1) else None
        if fill := _TWIN_FILL_RE.search(tag):
            return [fill.group(1)]
    return None


def keep_unfilled_labels_readable(html_str: str, css: str) -> str:
    """Keep the label of each transparent button visible on the surface the email paints.

    Runs on the assembled email, where every surface exists: a template can paint
    another one than the design has, and dark mode repaints some. ``css`` is the
    email's style block, the one owner of which classes dark mode repaints. A label
    that cannot be seen becomes dark or white. In dark mode a label or outline that
    cannot be read takes the block's own ``dark-text`` or ``cta-ghost`` class. That
    covers every button without a fill in the HTML, also one whose template never had one.
    """
    dark = {
        name: rule.group(2) if rule.group(2).startswith("#") else "#000000"
        for rule in _DARK_BACKGROUND_RULE_RE.finditer(css)
        for name in _RULE_CLASS_RE.findall(rule.group(1))
    }
    scan = _COMMENT_SPAN_RE.sub(lambda c: " " * len(c.group(0)), html_str)

    def readable(pair: re.Match[str]) -> str:
        label, twin = pair.groups()
        vml = html_str[pair.start() : pair.start(2)]
        surface = _surface_behind(scan, pair.start(), {})
        if surface and not is_readable(label, surface, minimum=_MIN_VISIBLE_CONTRAST):
            seen = "#1a1a1a" if is_readable("#1a1a1a", surface) else "#ffffff"
            shown = re.compile(rf"(?<![-\w])color:\s*{label}\b", re.IGNORECASE)
            vml, twin = (shown.sub(f"color:{seen}", part) for part in (vml, twin))
            label = seen
        dark_surface = _surface_behind(scan, pair.start(), dark)
        if dark_surface and dark_surface != surface:
            if not is_readable(label, dark_surface):
                twin = re.sub(r"<a\b[^>]*>", lambda a: _add_class(a.group(0), "dark-text"), twin)
            outline = _TWIN_BORDER_RE.search(twin)
            if outline and not is_readable(outline.group(2), dark_surface):
                start = twin.rindex("<", 0, outline.start())
                end = twin.index(">", outline.end()) + 1
                twin = twin[:start] + _add_class(twin[start:end], "cta-ghost") + twin[end:]
        return vml + twin + html_str[pair.end(2) : pair.end()]

    return _TRANSPARENT_PAIR_RE.sub(readable, html_str)


@dataclass(frozen=True)
class RenderedSection:
    """A rendered component section ready for assembly."""

    html: str
    component_slug: str
    section_idx: int
    dark_mode_classes: tuple[str, ...] = ()
    images: list[dict[str, str]] = field(default_factory=list[dict[str, str]])
    propagated_bgcolor: str | None = None


@dataclass(frozen=True)
class _GroupSpacing:
    """Resolved padding for items within a repeating group."""

    first_top: int
    subsequent_top: int
    horizontal: int


def _band_internal_rule_row(rule: BandRule, horizontal: int) -> str:
    """A ``border-top`` rule row for an absorbed band divider (item 1 · phase-53.5).

    Re-injects the stroke of a DIVIDER pseudo-section that ``absorb_spacers``
    dropped, as a full-width rule between two band members. Copies the case-9
    divider discipline: floor sub-pixel weights to 1px, gate on a hex colour so
    a ``0px solid`` invisible rule is never emitted (returns ``""``).
    """
    if not _HEX_COLOR_RE.match(rule.stroke_color):
        return ""
    weight = rule.stroke_weight if rule.stroke_weight and rule.stroke_weight > 0 else 1.0
    weight_px = max(1, round(weight))
    return (
        f'<tr><td style="padding:0 {horizontal}px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td style="border-top:{weight_px}px solid {rule.stroke_color};'
        f'font-size:0;line-height:0;"></td></tr></table></td></tr>'
    )


def _resolve_item_spacing(group: RepeatingGroup) -> _GroupSpacing:
    """Derive item spacing from group metadata or section padding."""
    if group.container_padding is not None:
        top, right, _bottom, _left = group.container_padding
        return _GroupSpacing(first_top=int(top), subsequent_top=int(top), horizontal=int(right))

    # Infer from first section's padding
    first = group.sections[0]
    top = int(first.padding_top if first.padding_top is not None else 20)
    _horiz_candidate = (
        first.padding_right
        if first.padding_right is not None
        else (first.padding_left if first.padding_left is not None else 24)
    )
    horiz = int(_horiz_candidate)
    subsequent = int(first.item_spacing if first.item_spacing is not None else 16)
    return _GroupSpacing(first_top=top, subsequent_top=subsequent, horizontal=horiz)


# --- Token override element-type expansion (49.4) ---

# Heading-like data-slot values
_HEADING_SLOTS = r"heading|headline|title"
# Body-like data-slot values
_BODY_SLOTS = r"body|body_text|description|caption|subtext"

# Heading-like semantic CSS classes
_HEADING_CLASSES = (
    "hero-title",
    "textblock-heading",
    "artcard-heading",
    "product-title",
    "col-icon-heading",
    "event-name",
)
# Body-like semantic CSS classes
_BODY_CLASSES = (
    "hero-subtitle",
    "textblock-body",
    "artcard-body",
    "product-desc",
    "col-icon-body",
    "event-detail",
    "imgblock-caption",
)

_HEADING_CLASS_ALT = "|".join(re.escape(c) for c in _HEADING_CLASSES)
_BODY_CLASS_ALT = "|".join(re.escape(c) for c in _BODY_CLASSES)

# Pass 1: data-slot match (covers all heading/body slot naming variants)
_HEADING_SLOT_FONT_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_HEADING_SLOTS})"[^>]*style="[^"]*?)'
    r"font-family:\s*[^;\"]+([;\"\'])"
)
_BODY_SLOT_FONT_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_BODY_SLOTS})"[^>]*style="[^"]*?)'
    r"font-family:\s*[^;\"]+([;\"\'])"
)
_HEADING_SLOT_COLOR_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_HEADING_SLOTS})"[^>]*style="[^"]*?)'
    r"(?<!-)color:\s*[^;\"]+([;\"\'])"
)
_BODY_SLOT_COLOR_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_BODY_SLOTS})"[^>]*style="[^"]*?)'
    r"(?<!-)color:\s*[^;\"]+([;\"\'])"
)
_HEADING_SLOT_SIZE_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_HEADING_SLOTS})"[^>]*style="[^"]*?)'
    r"font-size:\s*[^;\"]+([;\"\'])"
)
_BODY_SLOT_SIZE_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_BODY_SLOTS})"[^>]*style="[^"]*?)'
    r"font-size:\s*[^;\"]+([;\"\'])"
)

# Pass 2: semantic class match (elements without data-slot)
_HEADING_CLASS_FONT_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_HEADING_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"font-family:\s*[^;\"]+([;\"\'])"
)
_BODY_CLASS_FONT_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_BODY_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"font-family:\s*[^;\"]+([;\"\'])"
)
_HEADING_CLASS_COLOR_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_HEADING_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"(?<!-)color:\s*[^;\"]+([;\"\'])"
)
_BODY_CLASS_COLOR_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_BODY_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"(?<!-)color:\s*[^;\"]+([;\"\'])"
)
_HEADING_CLASS_SIZE_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_HEADING_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"font-size:\s*[^;\"]+([;\"\'])"
)
_BODY_CLASS_SIZE_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_BODY_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"font-size:\s*[^;\"]+([;\"\'])"
)

# text-align replace + inject (Gap 11 / Phase 50.6). Seeds rarely declare
# ``text-align`` on the heading/body cell, so each target needs a two-pass
# replace-or-inject like the ``_inner`` background helpers.
_HEADING_SLOT_ALIGN_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_HEADING_SLOTS})"[^>]*style="[^"]*?)'
    r"text-align:\s*[^;\"]+([;\"\'])"
)
_BODY_SLOT_ALIGN_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_BODY_SLOTS})"[^>]*style="[^"]*?)'
    r"text-align:\s*[^;\"]+([;\"\'])"
)
_HEADING_CLASS_ALIGN_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_HEADING_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"text-align:\s*[^;\"]+([;\"\'])"
)
_BODY_CLASS_ALIGN_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_BODY_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"text-align:\s*[^;\"]+([;\"\'])"
)
_HEADING_SLOT_ALIGN_INSERT_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_HEADING_SLOTS})"[^>]*style=")'
    r'(?![^"]*text-align:)'
)
_BODY_SLOT_ALIGN_INSERT_RE = re.compile(
    rf'(<td\b[^>]*data-slot="(?:{_BODY_SLOTS})"[^>]*style=")'
    r'(?![^"]*text-align:)'
)
_HEADING_CLASS_ALIGN_INSERT_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_HEADING_CLASS_ALT})[^"]*"[^>]*style=")'
    r'(?![^"]*text-align:)'
)
_BODY_CLASS_ALIGN_INSERT_RE = re.compile(
    rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{_BODY_CLASS_ALT})[^"]*"[^>]*style=")'
    r'(?![^"]*text-align:)'
)

# Allowed text-align values — defends the renderer against CSS injection even
# though the matcher already constrains the emitted override.
_ALLOWED_TEXT_ALIGN = frozenset({"left", "center", "right", "justify"})


@dataclass(frozen=True)
class _PropRegexSet:
    """Replace + inject regex pair for one CSS prop on heading or body targets.

    Phase 52.4 typography helpers. ``slot_replace``/``class_replace`` rewrite an
    existing declaration; ``slot_insert``/``class_insert`` add one when absent,
    guarded by a negative lookahead so a cell matched by both ``data-slot`` and
    ``class`` is never injected twice.
    """

    slot_replace: re.Pattern[str]
    class_replace: re.Pattern[str]
    slot_insert: re.Pattern[str]
    class_insert: re.Pattern[str]


def _prop_regex_set(prop: str, *, slot_alt: str, class_alt: str) -> _PropRegexSet:
    """Build the replace-or-inject regex set for ``prop`` on one target group.

    Mirrors the hand-written ``text-align`` machinery (slot replace, class
    replace, slot insert, class insert) so the typography props reuse one
    parametrised builder instead of four literal regexes each.
    """
    p = re.escape(prop)
    return _PropRegexSet(
        slot_replace=re.compile(
            rf'(<td\b[^>]*data-slot="(?:{slot_alt})"[^>]*style="[^"]*?)'
            rf"{p}:\s*[^;\"]+([;\"\'])"
        ),
        class_replace=re.compile(
            rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{class_alt})[^"]*"[^>]*style="[^"]*?)'
            rf"{p}:\s*[^;\"]+([;\"\'])"
        ),
        slot_insert=re.compile(
            rf'(<td\b[^>]*data-slot="(?:{slot_alt})"[^>]*style=")' rf'(?![^"]*{p}:)'
        ),
        class_insert=re.compile(
            rf'(<(?:td|th|a|span)\b[^>]*class="[^"]*(?:{class_alt})[^"]*"[^>]*style=")'
            rf'(?![^"]*{p}:)'
        ),
    )


# Typography props applied to heading/body cells (Phase 52.4). Each maps to a
# replace-or-inject regex set per target group, built once at import time.
_TYPOGRAPHY_PROPS = (
    "font-weight",
    "line-height",
    "letter-spacing",
    "text-transform",
    "text-decoration",
)
# RC-D-prime (phase-52.4b) — properties a _text_<node_id> override may carry.
_TEXT_NODE_STYLE_PROPS = (*_TYPOGRAPHY_PROPS, "font-family", "font-size", "color", "text-align")
_HEADING_PROP_RE: dict[str, _PropRegexSet] = {
    prop: _prop_regex_set(prop, slot_alt=_HEADING_SLOTS, class_alt=_HEADING_CLASS_ALT)
    for prop in _TYPOGRAPHY_PROPS
}
_BODY_PROP_RE: dict[str, _PropRegexSet] = {
    prop: _prop_regex_set(prop, slot_alt=_BODY_SLOTS, class_alt=_BODY_CLASS_ALT)
    for prop in _TYPOGRAPHY_PROPS
}

# Validators for the 52.4 typography props. ``font-weight``/``line-height`` are
# unsigned; ``letter-spacing`` may be negative (e.g. ``-0.32px`` from tight
# tracking). Enum props use allowlists. A value failing its check is dropped so
# malformed design data can never reach rendered CSS.
_FONT_WEIGHT_VALUE_RE = re.compile(r"^[1-9]\d{0,3}$")
_LINE_HEIGHT_VALUE_RE = re.compile(r"^\d+(?:\.\d+)?px$")
_LETTER_SPACING_VALUE_RE = re.compile(r"^-?\d+(?:\.\d+)?px$")
_ALLOWED_TEXT_TRANSFORM = frozenset({"uppercase", "lowercase", "capitalize", "none"})
_ALLOWED_TEXT_DECORATION = frozenset({"underline", "line-through", "none", "overline"})

# Per-corner radius longhands, in the order the matcher emits them (G5).
_CTA_CORNER_PROPS = (
    "border-top-left-radius",
    "border-top-right-radius",
    "border-bottom-right-radius",
    "border-bottom-left-radius",
)
# Border and corner properties the ``_cta`` step sets on a button's surface (#431).
_CTA_SHAPE_PROPS = frozenset({"border-color", "border-width", "border-radius", *_CTA_CORNER_PROPS})

# Background container classes on outer <table>
_BG_CLASSES = (
    "textblock-bg",
    "artcard-bg",
    "eventcard-bg",
    "col2-bg",
    "col3-bg",
    "col4-bg",
    "revcol-bg",
    "header-bg",
    "footer-bg",
    "navbar-bg",
    "logoheader-bg",
    "social-bg",
    "preheader-bg",
)
_BG_CLASS_ALT = "|".join(re.escape(c) for c in _BG_CLASSES)
_BG_CLASS_BGCOLOR_RE = re.compile(
    rf'(<(?:table|td)\b[^>]*class="[^"]*(?:{_BG_CLASS_ALT})[^"]*"[^>]*style="[^"]*?)'
    r"background-color:\s*[^;\"]+([;\"\'])"
)

# Outer/inner card surface targeting (Phase 50.4) — matches class="_outer" or
# class="_inner" exactly to avoid accidental matches against other tokens.
# Whitespace tokenisation lets the class share a slot with siblings.
_OUTER_CLASS_PRESENT_RE = re.compile(r'<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_outer(?:\s[^"]*)?"')
_OUTER_CLASS_BGCOLOR_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_outer(?:\s[^"]*)?"[^>]*style="[^"]*?)'
    r"background-color:\s*[^;\"]+([;\"\'])"
)
_OUTER_CLASS_BG_INSERT_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_outer(?:\s[^"]*)?"[^>]*style=")'
    r'(?![^"]*background-color:)'
)
# 53.3b — background-image variants of the two _outer patterns above.
_OUTER_CLASS_BGIMG_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_outer(?:\s[^"]*)?"[^>]*style="[^"]*?)'
    r"background-image:\s*[^;\"]+([;\"\'])"
)
_OUTER_CLASS_BGIMG_INSERT_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_outer(?:\s[^"]*)?"[^>]*style=")'
    r'(?![^"]*background-image:)'
)
# CE-8 — legacy ``_outer`` path (no ``_outer`` class): the first
# ``background-color`` element, and the two shapes it must not repaint: an
# overlay cell inside a ``background-image`` table, and CTA chrome.
_FIRST_BG_COLOR_TAG_RE = re.compile(r'<([a-z][a-z0-9:]*)\b[^>]*style="[^"]*?background-color:')
_BG_IMAGE_STYLE_RE = re.compile(r'style="[^"]*background-image\s*:')
_CTA_BTN_CLASS_RE = re.compile(r'class="(?:[^"]*\s)?cta-btn(?:\s[^"]*)?"')
_CTA_SLOT_RE = re.compile(r'\bdata-slot="(?:[^"]*_)?cta(?:_[^"]*)?"')
_FIRST_VISIBLE_TABLE_RE = re.compile(
    r'<table\b(?=[^>]*\brole="presentation")(?=[^>]*\bwidth="100%")[^>]*>'
)
_INNER_CLASS_BGCOLOR_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_inner(?:\s[^"]*)?"[^>]*style="[^"]*?)'
    r"background-color:\s*[^;\"]+([;\"\'])"
)
_INNER_CLASS_BG_INSERT_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_inner(?:\s[^"]*)?"[^>]*style=")'
    r'(?![^"]*background-color:)'
)
_INNER_CLASS_RADIUS_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_inner(?:\s[^"]*)?"[^>]*style="[^"]*?)'
    r"border-radius:\s*[^;\"]+([;\"\'])"
)
_INNER_CLASS_RADIUS_INSERT_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_inner(?:\s[^"]*)?"[^>]*style=")'
    r'(?![^"]*border-radius:)'
)
# Rule 11 (Phase 50.5) — width / align attr / class-add helpers on ``_inner``.
_INNER_CLASS_WIDTH_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_inner(?:\s[^"]*)?"[^>]*style="[^"]*?)'
    r"(?<!max-)(?<!min-)width:\s*[^;\"]+([;\"\'])"
)
_INNER_CLASS_WIDTH_INSERT_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_inner(?:\s[^"]*)?"[^>]*style=")'
    r'(?![^"]*(?<!max-)(?<!min-)width:)'
)
_INNER_CLASS_ELEMENT_RE = re.compile(
    r'(<(?:table|td)\b)((?:(?!\balign=)[^>])*?\bclass="(?:[^"]*\s)?_inner(?:\s[^"]*)?")'
    r"((?:(?!\balign=)[^>])*?)(/?>)"
)
_INNER_CLASS_ALIGN_REPLACE_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="(?:[^"]*\s)?_inner(?:\s[^"]*)?"[^>]*?)'
    r'\balign="[^"]*"'
)
_INNER_CLASS_ATTR_RE = re.compile(
    r'(<(?:table|td)\b[^>]*\bclass=")((?:[^"]*\s)?_inner(?:\s[^"]*)?)(")'
)

# RC-F7: the wrapper <td> of a column-layout seed (column-layout-2/3/4). A section
# carrying inner_bg but matching a column seed (which has no class="_inner") gets
# its card surface inserted around this cell's body — the column seeds are the only
# ones with a col[234]-bg cell, so this scopes the insert without seed-type sniffing.
_COL_BG_CELL_OPEN_RE = re.compile(r'<td\b[^>]*\bclass="[^"]*\bcol[234]-bg\b[^"]*"[^>]*>')

_SLOT_ATTR_RE = re.compile(r'data-slot="([^"]+)"')


def _validate_slot_fill_rate(
    template_html: str,
    slot_fills: list[SlotFill],
) -> tuple[float, list[str]]:
    """Check what fraction of template slots were filled.

    Returns (fill_rate, warnings). Warns if < 50% of slots are filled.
    """
    slot_ids = set(_SLOT_ATTR_RE.findall(template_html))
    total = len(slot_ids)
    if total == 0:
        return 1.0, []
    filled = sum(1 for f in slot_fills if f.slot_id in slot_ids)
    rate = filled / total
    warnings: list[str] = []
    if rate < 0.5:
        warnings.append(f"Low slot fill rate ({filled}/{total} = {rate:.0%})")
    return rate, warnings


def _first_bg_is_overlay_or_cta(html_str: str) -> bool:
    """Whether the seed's first ``background-color`` element is an overlay or CTA chrome (CE-8).

    (a) Overlay: the element sits inside a ``<table>`` whose ``style`` holds
    ``background-image`` (still open at the element; MSO comments are scanned
    as markup, their ghost tables carry no background image). (b) CTA chrome:
    a ``cta-btn`` table, a painted link, or a ``td``/``table`` whose content
    up to its first ``</td>`` holds a CTA slot and no nested ``<table``. The
    first visible presentation table is the surface itself, never chrome.
    """
    m = _FIRST_BG_COLOR_TAG_RE.search(html_str)
    if m is None:
        return False
    open_tables: list[str] = []
    for t in _TABLE_TAG_RE.finditer(html_str, 0, m.start()):
        if t.group(1):
            if open_tables:
                open_tables.pop()
        else:
            open_tables.append(t.group(0))
    if any(_BG_IMAGE_STYLE_RE.search(t) for t in open_tables):
        return True
    tag_end = html_str.find(">", m.start()) + 1
    tag = html_str[m.start() : tag_end]
    surface = _FIRST_VISIBLE_TABLE_RE.search(html_str)
    if surface is not None and surface.start() == m.start():
        return False
    if m.group(1) == "a":
        return True
    if m.group(1) == "table" and _CTA_BTN_CLASS_RE.search(tag):
        return True
    close = html_str.find("</td>", tag_end)
    body = html_str[tag_end:close] if close != -1 else ""
    return _CTA_SLOT_RE.search(body) is not None and "<table" not in body


class ComponentRenderer:
    """Render matched sections using component seed HTML templates."""

    def __init__(self, container_width: int = 600) -> None:
        self._container_width = container_width
        self._templates: dict[str, str] = {}
        self._loaded = False

    def load(self) -> None:
        """Load component templates from COMPONENT_SEEDS."""
        if self._loaded:
            return
        seeds = _load_seeds()
        for slug, seed in seeds.items():
            html_source = seed.get("html_source", "")
            if html_source:
                self._templates[slug] = _strip_seed_vml(html_source)
        self._loaded = True

    def render_section(self, match: ComponentMatch) -> RenderedSection:
        """Render a single matched section using its component template."""
        if not self._loaded:
            self.load()

        template_html = self._templates.get(match.component_slug)
        if template_html is None:
            logger.warning(
                "design_sync.component_renderer_missing_template",
                slug=match.component_slug,
            )
            return self._fallback_render(match)

        result_html = template_html

        # 1. Fill slots with Figma content
        result_html = self._fill_slots(result_html, match.slot_fills, match.component_slug)

        # 1b. Validate slot fill rate
        _fill_rate, fill_warnings = _validate_slot_fill_rate(template_html, match.slot_fills)
        for warn in fill_warnings:
            logger.warning(
                "design_sync.low_slot_fill_rate",
                slug=match.component_slug,
                section_idx=match.section_idx,
                message=warn,
            )

        # 2. Apply token overrides (inline style replacement)
        result_html = self._apply_token_overrides(result_html, match.token_overrides)

        # 2-footer. The added links and legal lines take a colour that reads on the fill.
        result_html = self._color_footer_legal(result_html, match.section)

        # 2a. CE-11: a design-driven VML twin for every surviving template CTA.
        result_html = self._apply_vml_buttons(result_html, match)

        # 3. Fit full-bleed table widths to the container and the box they sit in.
        # Images that leave room beside them keep the seed's centred 600 box.
        stacks_images = match.component_slug in ("full-width-image", "logo-header")
        images_fill = _images_fill_section(match.section, self._container_width)
        result_html = self._fit_full_bleed_widths(
            result_html, self._container_width, keep_cap=stacks_images and not images_fill
        )

        # 3b. A8 (Phase 53 D2): per-column widths from measured design fractions
        result_html = self._apply_column_width_fractions(result_html, match)

        # 3c. F9 (phase-53f-column-width-budget): rescale inline-block columns into
        # the box the section's side padding leaves (placed in step 2 on the root
        # cell, or on the RC-F7 card wrapper's cell). A no-op without columns.
        if not self._is_hug_row(match):
            inset = sum(
                _px_value(o.value)
                for o in match.token_overrides
                if o.target_class == "_cell" and o.css_property in ("padding-left", "padding-right")
            )
            result_html = self._shrink_column_ghost_widths(result_html, int(inset))

        # 3c-hug (G7, M6): a hug-content column row (Sum design cols << section
        # width) renders at its design widths, centered, instead of equal-split.
        # The F9 shrink sites (here + render_repeating_group) skip hug rows so a
        # band/card inset can't re-shrink the content strip below its design px.
        result_html = self._apply_hug_column_widths(result_html, match)

        # 3d-divider (G7, M6): a column's captured Figma stroke -> border-left
        # divider on its content cell (c7 user-info #D9D9D9/1px count group).
        result_html = self._apply_column_dividers(result_html, match)

        # 3d. G2 (M9): text-slot h-padding budget — the seed's 24px insets can
        # narrow the live text box below the section's design width (c7's
        # 560px banner wrapped at 504px). Skipped when the section carries
        # explicit h-padding: that goes around the rows (step 2) and
        # is design truth. Band members get a second, tighter pass in
        # render_repeating_group (the row inset isn't known here).
        if match.component_slug == "text-block" and not _section_has_explicit_h_padding(
            match.section
        ):
            result_html = self._rescale_text_slot_h_padding(
                result_html, match.section.width, self._container_width
            )

        # 4. Strip remaining placeholder URLs
        result_html = self._strip_placeholder_urls(result_html)

        # 5. Add builder annotations
        result_html = self._add_annotations(result_html, match)

        # 6. Extract dark mode classes and image metadata
        dark_classes = self._extract_dark_mode_classes(result_html)
        images = self._extract_images(result_html)

        # Stamp a dark-mode-class hook so Track 41.3's text-color inversion
        # can see the wrapper fill on the section. Phase 50.4 applies the
        # actual bgcolor via the ``_outer`` token override path; the class
        # name keeps the existing inversion contract working.
        container_bg = match.section.container_bg
        if container_bg:
            safe = container_bg.lstrip("#").upper()
            dark_classes.append(f"bgcolor-{safe}")

        return RenderedSection(
            html=result_html,
            component_slug=match.component_slug,
            section_idx=match.section_idx,
            dark_mode_classes=tuple(dark_classes),
            images=images,
        )

    def _apply_vml_buttons(self, html_str: str, match: ComponentMatch) -> str:
        """Pair every filled template CTA anchor with a VML button (CE-11).

        Runs after pruning and token overrides, so only CTAs that survive get a
        twin. ``secondary*`` slots take ``buttons[1]``, the rest ``buttons[0]``.
        Size, radius, font and fill come from the design button. A button the
        design leaves unfilled is transparent with only the design's outline, and
        its HTML is repainted to match; any other missing fill, label colour or
        stroke falls back to the twin's. ``href`` and label come from the
        rendered anchor, which is what other clients show.
        Anchors inside comments (MSO blocks, matcher-built VML) are skipped.
        """
        # An anchor already hidden from Outlook (a VML twin) is skipped too.
        comments = [(m.start(), m.end()) for m in _COMMENT_SPAN_RE.finditer(html_str)]
        comments += [(m.start(), m.end()) for m in _NON_MSO_SPAN_RE.finditer(html_str)]
        hits: list[tuple[re.Match[str], str]] = []
        for m in _VML_CTA_ANCHOR_RE.finditer(html_str):
            if any(start <= m.start() < end for start, end in comments):
                continue
            label = _visible_text(m.group(2))
            if label:
                hits.append((m, label))
        buttons = match.section.buttons
        result = html_str
        for m, label in reversed(hits):
            idx = 1 if m.group(1).startswith("secondary") else 0
            if idx >= len(buttons):
                logger.warning(
                    "design_sync.vml_button_skipped",
                    slug=match.component_slug,
                    slot=m.group(1),
                )
                continue
            btn = buttons[idx]
            start, end = _chrome_span(result, m.start(), m.end(), label)
            # A conditional inside the twin would end the !mso wrapper early: drop
            # Outlook-only blocks, unwrap non-Outlook ones (their content stays).
            chrome = _NON_MSO_MARKER_RE.sub("", _OUTLOOK_ONLY_BLOCK_RE.sub("", result[start:end]))
            anchor = m.group(0)
            twin_text = _TWIN_TEXT_COLOR_RE.search(anchor)
            twin_fill = _TWIN_FILL_RE.search(chrome)
            twin_border = None if btn.unfilled else _TWIN_BORDER_RE.search(chrome)
            stroke = _safe_color(btn.stroke_color, "") or (
                twin_border.group(2) if twin_border else ""
            )
            if btn.stroke_weight is not None and btn.stroke_weight > 0:
                stroke_px = max(1, round(btn.stroke_weight))
            else:
                stroke_px = int(twin_border.group(1)) if twin_border else 1
            spec = _vml_button_spec(
                btn,
                fill=_button_fill(btn, twin_fill.group(1) if twin_fill else None),
                text_color=_safe_color(
                    btn.text_color, twin_text.group(1) if twin_text else "#ffffff"
                ),
                stroke_color=stroke or None,
                stroke_weight_px=stroke_px if stroke else None,
                max_width=self._container_width,
            )
            if btn.unfilled:
                chrome = self._paint_unfilled(chrome, spec, btn)
            href = _HREF_RE.search(anchor)
            spec = dataclasses.replace(
                spec, href=html.unescape(href.group(1)) if href else spec.href, label=label
            )
            result = result[:start] + render_vml_button(spec, chrome) + result[end:]
        return result

    def _paint_unfilled(self, chrome: str, spec: VmlButton, btn: ButtonElement) -> str:
        """Replace a template button's sample fill and outline with the design's outline.

        The outline goes on the first tag the template painted, which is the
        button's box, or on the anchor when it painted none. ``cta-btn`` goes too:
        dark mode gives that class a solid fill.
        """
        tags = list(_BUTTON_TAG_RE.finditer(chrome))
        anchor = next(tag for tag in tags if tag.group(0).startswith("<a"))
        box = next(
            (
                tag
                for tag in tags
                if _PAINT_DECL_RE.search(tag.group(0)) or _BGCOLOR_ATTR_RE.search(tag.group(0))
            ),
            anchor,
        )
        result = chrome
        for tag in reversed(tags):
            markup = _BGCOLOR_ATTR_RE.sub("", tag.group(0))
            markup = re.sub(r'(?<=[\s"])cta-btn(?![\w-])\s*', "", markup).replace(' class=""', "")
            style_attr = re.search(r'\bstyle="([^"]*)"', markup)
            style = _PAINT_DECL_RE.sub("", style_attr.group(1)).rstrip() if style_attr else ""
            if tag is anchor:
                style = self._upsert_style_decl(style, "color", spec.text_color)
            if tag is box:
                if btn.border_radius is not None:
                    style = _RADIUS_DECL_RE.sub("", style)
                    style = f"{_cta_radius_css(btn)};{style}"
                if spec.stroke_color:
                    style = f"border:{spec.stroke_weight_px}px solid {spec.stroke_color};{style}"
            if tag is tags[0] and tag is not anchor and spec.stroke_color:
                # Collapsed table borders, the email's default, are always square.
                style = self._upsert_style_decl(style, "border-collapse", "separate")
            if style_attr:
                markup = markup.replace(style_attr.group(0), f'style="{style}"', 1)
            elif style:
                markup = f'{markup[:-1]} style="{style}">'
            result = result[: tag.start()] + markup + result[tag.end() :]
        return result

    def render_all(self, matches: list[ComponentMatch]) -> list[RenderedSection]:
        """Render all matched sections."""
        if not self._loaded:
            self.load()
        return [self.render_section(m) for m in matches]

    def render_peel_row(
        self,
        sections: list[EmailSection],
        rendered_items: list[RenderedSection],
    ) -> RenderedSection:
        """Compose peeled same-row siblings side-by-side (Phase 53 D3 follow-up).

        Peeled grandkids each COUNT as their own section (A2 target gate), but
        the design lays them out horizontally — stacking them full-width was
        the measured maap pixel regression. Mirrors the column seeds' hybrid
        pattern (column-layout-2.html): MSO ghost-table cells give Outlook real
        columns; inline-block divs let narrow clients stack naturally. Cell
        widths scale each card's design width into the container.
        """
        container = self._container_width
        widths = [s.width if s.width and s.width > 0 else 0.0 for s in sections]
        total = sum(widths)
        if total > 0:
            cell_widths = [round(container * w / total) for w in widths]
        else:
            cell_widths = [container // len(sections)] * len(sections)
        # Last cell absorbs rounding drift (A8 precedent).
        cell_widths[-1] = container - sum(cell_widths[:-1])

        row_id = html.escape(sections[0].peel_row_id or "", quote=True)
        bg = sections[0].container_bg
        bg_style = f" background-color:{bg};" if bg else ""
        bgcolor_attr = f' bgcolor="{bg}"' if bg else ""

        parts: list[str] = []
        for i, (cell_width, item) in enumerate(zip(cell_widths, rendered_items, strict=True)):
            if i == 0:
                parts.append(
                    f'<!--[if mso]>\n<table role="presentation" width="{container}" '
                    'align="center" cellpadding="0" cellspacing="0" border="0" '
                    'style="border-collapse: collapse; mso-table-lspace: 0pt; '
                    f'mso-table-rspace: 0pt;"><tr><td width="{cell_width}" valign="top">\n'
                    "<![endif]-->"
                )
            else:
                parts.append(
                    f'<!--[if mso]>\n</td><td width="{cell_width}" valign="top">\n<![endif]-->'
                )
            parts.append(
                f'<div class="column" style="display: inline-block; '
                f'max-width: {cell_width}px; width: 100%; vertical-align: top;">\n'
                f"{item.html}\n</div>"
            )
        parts.append("<!--[if mso]>\n</td></tr></table>\n<![endif]-->")

        # Dark-mode hook for the row container — same inversion contract as the
        # repeating-group band (Track 41.3): without the class the row bg would
        # stay light in dark mode while its member cards flip.
        container_dm_class = f"bgcolor-{bg.lstrip('#').upper()}" if bg else ""
        class_attr = f' class="{container_dm_class}"' if container_dm_class else ""

        body = "\n".join(parts)
        row_html = (
            f'<table role="presentation"{class_attr} width="100%" cellpadding="0" '
            f'cellspacing="0" border="0" data-peel-row="{row_id}" '
            'style="border-collapse: collapse; '
            'mso-table-lspace: 0pt; mso-table-rspace: 0pt;">\n<tr>\n'
            f'<td{bgcolor_attr} style="font-size: 0; text-align: center; '
            f'padding: 0;{bg_style} mso-line-height-rule: exactly;">\n'
            f"{body}\n</td>\n</tr>\n</table>"
        )

        images: list[dict[str, str]] = []
        dark_classes: list[str] = []
        if container_dm_class:
            dark_classes.append(container_dm_class)
        for item in rendered_items:
            images.extend(item.images)
            dark_classes.extend(item.dark_mode_classes)
        return RenderedSection(
            html=row_html,
            component_slug="peel-row",
            section_idx=rendered_items[0].section_idx,
            dark_mode_classes=tuple(dict.fromkeys(dark_classes)),
            images=images,
        )

    def render_repeating_group(
        self,
        group: RepeatingGroup,
        matches: list[ComponentMatch],
    ) -> RenderedSection:
        """Render a repeating group as N instances wrapped in a container table."""
        if not self._loaded:
            self.load()

        if not matches:
            return RenderedSection(
                html="",
                component_slug="repeating-group",
                section_idx=0,
                dark_mode_classes=(),
                images=[],
            )

        # Single-section group: render without wrapper
        if len(matches) == 1:
            return self.render_section(matches[0])

        # Render each inner section individually
        rendered_items: list[RenderedSection] = []
        for match in matches:
            rendered_items.append(self.render_section(match))

        # Determine spacing
        item_spacing = _resolve_item_spacing(group)

        # Build inner rows
        rows: list[str] = []
        all_dark_classes: set[str] = set()
        all_images: list[dict[str, str]] = []

        # item 1 (phase-53.5) — re-inject absorbed-divider rule rows keyed by
        # member index. group_matches is 1:1 with group.sections whenever every
        # member matched; if the counts diverge the keys are unreliable, so skip
        # (a missing rule beats a misplaced one).
        rules_by_member: dict[int, list[BandRule]] = {}
        if group.internal_rules:
            if len(matches) == len(group.sections):
                for rule in group.internal_rules:
                    rules_by_member.setdefault(rule.after_member_index, []).append(rule)
            else:
                logger.warning(
                    "sibling.band_rule_skipped_unequal_matches",
                    matches=len(matches),
                    members=len(group.sections),
                )

        for i, rendered in enumerate(rendered_items):
            top_px = item_spacing.first_top if i == 0 else item_spacing.subsequent_top
            padding = f"{top_px}px {item_spacing.horizontal}px 0"
            item_html = rendered.html
            # F9 (phase-53f-column-width-budget): the row cell's horizontal
            # padding narrows the member's live box below the column seeds'
            # 600px budget — rescale the member's column surfaces to fit. A G7
            # hug row is content-sized (already fits any box) so it is exempt —
            # otherwise the inset would compress its design widths.
            if rendered.component_slug.startswith("column-layout") and not self._is_hug_row(
                matches[i]
            ):
                item_html = self._shrink_column_ghost_widths(item_html, 2 * item_spacing.horizontal)
            # G2 (M9): the same row inset tightens the text-slot h-padding
            # budget — c7's 560px banner needs the slot inset at 0 once the
            # band's 24px/side is applied (600 - 48 = 552 < 560).
            if rendered.component_slug == "text-block":
                section = matches[i].section
                if not _section_has_explicit_h_padding(section):
                    item_html = self._rescale_text_slot_h_padding(
                        item_html,
                        section.width,
                        self._container_width - 2 * item_spacing.horizontal,
                    )
            rows.append(f'<tr>\n  <td style="padding:{padding}">\n    {item_html}\n  </td>\n</tr>')
            for rule in rules_by_member.get(i, []):
                rule_row = _band_internal_rule_row(rule, item_spacing.horizontal)
                if rule_row:
                    rows.append(rule_row)
            all_dark_classes.update(rendered.dark_mode_classes)
            all_images.extend(rendered.images)

        rows_html = "\n".join(rows)

        # Container bgcolor
        bgcolor = group.container_bgcolor or ""
        bgcolor_attr = f' bgcolor="{bgcolor}"' if bgcolor else ""
        bgcolor_style = f"background-color:{bgcolor};" if bgcolor else ""

        # Dark mode class for container bgcolor
        container_dm_class = ""
        if bgcolor:
            safe = bgcolor.lstrip("#").upper()
            container_dm_class = f"bgcolor-{safe}"
            all_dark_classes.add(container_dm_class)

        class_attr = f' class="{container_dm_class}"' if container_dm_class else ""

        # Container width
        container_width = self._container_width

        # Build wrapped HTML with MSO ghost table
        wrapped = (
            f"<!--[if mso]>\n"
            f'<table role="presentation" width="{container_width}" align="center" '
            f'cellpadding="0" cellspacing="0" border="0"><tr><td>\n'
            f"<![endif]-->\n"
            f'<table role="presentation"{class_attr} width="100%" '
            f'cellpadding="0" cellspacing="0" border="0" '
            f'style="{bgcolor_style}"{bgcolor_attr}>\n'
            f"{rows_html}\n"
            f"</table>\n"
            f"<!--[if mso]>\n"
            f"</td></tr></table>\n"
            f"<![endif]-->"
        )

        return RenderedSection(
            html=wrapped,
            component_slug="repeating-group",
            section_idx=matches[0].section_idx,
            dark_mode_classes=tuple(sorted(all_dark_classes)),
            images=all_images,
        )

    def _fill_slots(
        self,
        template_html: str,
        fills: list[SlotFill],
        slug: str,
    ) -> str:
        """Fill data-slot elements with content using regex-based replacement.

        Uses regex instead of lxml to preserve MSO conditional comments
        which lxml would strip.
        """
        result = template_html

        for fill in fills:
            slot_id = fill.slot_id

            # Special: spacer_height modifies style attributes, not text content
            if slug == "spacer" and slot_id == "spacer_height":
                result = self._fill_spacer_height(result, fill.value)
                continue

            # Special: hero_image modifies background-image URL + VML src
            if slug == "hero-block" and slot_id == "hero_image":
                result = self._fill_hero_image(result, fill.value)
                continue

            # Special: image-block. The seed's single <img> carries
            # data-slot="image_url", so delegate to the shared image-slot filler
            # — it replaces src AND applies the width/height overrides + F3
            # max-width clamp the direct-src branch could not (RC-F3). No stacked
            # rows are set for image-block, so no splice occurs.
            if slug == "image-block" and slot_id == "image_url":
                result = self._fill_image_slot(result, slot_id, fill)
                continue
            if slug == "image-block" and slot_id == "image_alt":
                safe_alt = html.escape(fill.value)
                result = re.sub(
                    r'(<img\b[^>]*\balt=")[^"]*(")',
                    rf"\g<1>{safe_alt}\g<2>",
                    result,
                    count=1,
                )
                continue

            if fill.slot_type == "image":
                result = self._fill_image_slot(result, slot_id, fill)
            elif fill.slot_type == "cta":
                result = self._fill_cta_slot(result, slot_id, fill)
            elif fill.slot_type == "composite":
                result = self._fill_composite_slot(result, fill)
            else:
                result = self._fill_text_slot(result, slot_id, fill)

        # Post-fill blank pass (Mode A1): a text slot that received no fill keeps
        # its seed literal otherwise. Generalize the event-card empty-fill
        # behaviour so every component strips unfilled text seeds rather than
        # leaking them into output.
        filled_ids = {fill.slot_id for fill in fills}
        result = self._blank_unfilled_text_slots(result, filled_ids)
        collapsing = _COLLAPSE_ON_EMPTY_FILL.get(slug, frozenset())
        for fill in fills:
            if fill.slot_id in collapsing and not fill.value.strip():
                result = self._collapse_blanked_slot(result, fill.slot_id)

        # F4a (RC-F4): prune CTA anchors whose label slot got no real content.
        # The td-only blank pass above cannot reach <span>/<a> slots, so seed
        # CTA defaults ("Shop Now"/"Learn More"/"Read More") and empty clickable
        # anchors would leak. Keyed on slots carrying a non-empty fill, so both
        # unfilled seeds and B8 empty fills count as "no CTA".
        nonempty_filled = {fill.slot_id for fill in fills if fill.value.strip()}
        result = self._prune_unfilled_ctas(result, nonempty_filled)

        # Warn on known placeholder patterns surviving in output
        for m in _PLACEHOLDER_IN_OUTPUT_RE.finditer(result):
            logger.warning(
                "design_sync.renderer.placeholder_in_output",
                slot_id=m.group(1),
                component_slug=slug,
            )

        return result

    def _blank_unfilled_text_slots(self, html_str: str, filled_ids: set[str]) -> str:
        """Empty the inner content of text slots that received no fill.

        Subtracts the filled slot ids from the ``<td>`` text cells present in
        the template and blanks each leftover, preserving the
        ``<td data-slot="…"></td>`` element as a builder/ESP hook.

        Never blanks:
          * structural elements — only ``<td>`` text cells are considered, so
            ``<img>`` (image), ``<a>`` (CTA/link) and ``<span>`` CTA-label
            data-slots are left intact (the CTA pass owns those);
          * structural slots whose seed content is a child element rather than
            bare text — the divider line, nav links, the social row, or a
            container wrapping nested ``data-slot`` children (see
            :func:`_is_blankable_text`);
          * legally-required footer fields (:data:`_PRESERVE_UNFILLED_SLOTS`).
        """
        result = html_str
        seen: set[str] = set()
        for match in _TEXT_SLOT_OPEN_RE.finditer(html_str):
            slot_id = match.group(1)
            if slot_id in seen:
                continue
            seen.add(slot_id)
            if slot_id in filled_ids or slot_id in _PRESERVE_UNFILLED_SLOTS:
                continue
            inner_match = re.search(
                rf'<td\b[^>]*\bdata-slot="{re.escape(slot_id)}"[^>]*>(.*?)</td>',
                result,
                flags=re.DOTALL,
            )
            if inner_match is None:
                continue
            if not _is_blankable_text(inner_match.group(1)):
                continue
            result = self._fill_text_slot(result, slot_id, SlotFill(slot_id, ""))
            result = self._collapse_blanked_slot(result, slot_id)
        return result

    def _collapse_blanked_slot(self, html_str: str, slot_id: str) -> str:
        """Remove the padded ghost a blanked text slot leaves behind (G2, M2).

        A blanked ``<td>`` keeps its seed padding, so an unfilled heading slot
        rendered as a phantom 16-36px row (the c7 preheader band was ~2x the
        design's height). When the blanked cell is alone in its row the whole
        ``<tr>`` is dropped, so the section's padding goes around the content rows,
        not the ghost. The slot may be the
        cell or a ``<span>`` that is all the cell holds. When the cell
        shares its row, only its padding is zeroed so siblings don't shift.
        """
        slot = rf'[^>]*\bdata-slot="{re.escape(slot_id)}"[^>]*>\s*'
        solo_row_re = re.compile(
            rf"<tr\b[^>]*>\s*(?:<td\b{slot}|<td\b[^>]*>\s*<span\b{slot}</span>\s*)</td>\s*</tr>\s*"
        )
        result, dropped = solo_row_re.subn("", html_str, count=1)
        if dropped:
            return result

        open_m = re.search(rf'<td\b[^>]*\bdata-slot="{re.escape(slot_id)}"[^>]*>', html_str)
        if open_m is None:
            return html_str
        td_tag = open_m.group(0)
        style_m = re.search(r'style="([^"]*)"', td_tag)
        if style_m is None:
            return html_str
        stripped = re.sub(r"padding[^:;\"]*:\s*[^;\"]+;?\s*", "", style_m.group(1))
        new_tag = td_tag.replace(style_m.group(0), f'style="padding:0;{stripped}"', 1)
        return html_str.replace(td_tag, new_tag, 1)

    def _prune_unfilled_ctas(self, html_str: str, nonempty_filled: set[str]) -> str:
        """Remove CTA anchors (and their button chrome) that got no real fill.

        An ``<a>…<span data-slot="cta_text">…</span>…</a>`` whose label slot has
        no non-empty fill is a leaked seed default. Blanking the span alone
        would leave an empty clickable anchor (B3 rule), so the whole anchor is
        removed. For the standalone cta-button seed the anchor is wrapped in a
        ``class="cta-btn"`` table, which is stripped too, so no empty blue box
        survives. The seed's Outlook ``<v:roundrect>`` twin is already gone at
        load (CE-11 ``_strip_seed_vml``), and VML twins are added only after
        pruning. Scoped per section (``_fill_slots`` runs once per component).
        """
        result = html_str
        pruned_any = False
        for slot in _CTA_TEXT_SLOTS:
            if slot in nonempty_filled:
                continue
            anchor_re = (
                r"<a\b[^>]*>\s*"
                rf'<span\b[^>]*\bdata-slot="{re.escape(slot)}"[^>]*>.*?</span>'
                r"\s*</a>"
            )
            result, n = re.subn(anchor_re, "", result, flags=re.DOTALL)
            if n:
                pruned_any = True
        if pruned_any:
            result = self._strip_empty_cta_chrome(result)
        return result

    def _strip_empty_cta_chrome(self, html_str: str) -> str:
        """Drop button chrome left behind by a pruned CTA anchor.

        Removes ``class="cta-btn"/"cta-ghost"/"cta-primary"/"cta-secondary"`` and
        ``class="cta"`` (editorial) tables that no longer contain an ``<a>``, so no
        empty painted box is left.
        A filled sibling button keeps its ``<a>`` and survives the empty-check
        (cta-pair partial fill).
        """

        def _drop_empty_table(match: re.Match[str]) -> str:
            block = match.group(0)
            # cta chrome tables never nest another <table>, so the non-greedy
            # match to the first </table> is exact; keep the block only if an
            # anchor still lives inside it.
            return "" if re.search(r"<a\b", block) is None else block

        return re.sub(
            r'<table\b[^>]*\bclass="(?:[^"]*cta-(?:btn|ghost|primary|secondary)|(?:[^"]*\s)?cta(?=[\s"]))'
            r'[^"]*"[^>]*>.*?</table>',
            _drop_empty_table,
            html_str,
            flags=re.DOTALL,
        )

    def _fill_text_slot(self, html_str: str, slot_id: str, fill: SlotFill) -> str:
        """Replace text content of a data-slot element.

        Extracts the tag name from the opening element and matches the
        corresponding closing tag so that nested child elements (e.g.
        ``<a>`` inside a ``<td>``) don't cause a premature match.
        """
        # Step 1: find the opening tag with data-slot to learn the tag name
        open_pattern = rf'<(\w+)\b[^>]*\bdata-slot="{re.escape(slot_id)}"[^>]*>'
        open_match = re.search(open_pattern, html_str)
        if not open_match:
            # Fallback: try <span data-slot="..."> (for nested cta_text spans)
            span_pattern = (
                rf'(<span\b[^>]*\bdata-slot="{re.escape(slot_id)}"[^>]*>)'
                r"(.*?)"
                r"(</span>)"
            )
            return re.sub(
                span_pattern,
                rf"\g<1>{fill.value}\g<3>",
                html_str,
                count=1,
                flags=re.DOTALL,
            )

        tag_name = open_match.group(1)
        # Step 2: replace the cell content up to the *matching* closing tag,
        # counting nested same-tag depth so a footer <td> wrapping a layout
        # table of <td> rows isn't truncated at the first inner </td> (Mode A2).
        content_start = open_match.end()
        close_start = _find_matching_close(html_str, tag_name, content_start)
        if close_start is None:
            return html_str
        result = html_str[:content_start] + fill.value + html_str[close_start:]
        # #431: the fill names the design text it holds; the cell holding the
        # slot (the slot itself, or the cell around a <span> slot) takes the id
        # so that text's ``_text_<node_id>`` styles land on it.
        if node_id := fill.attr_overrides.get("data-node-id"):
            cell_start = result.rfind("<td", 0, content_start)
            if cell_start != -1:
                cell_end = result.index(">", cell_start)
                node = html.escape(node_id, quote=True)
                result = f'{result[:cell_end]} data-node-id="{node}"{result[cell_end:]}'
        # F6 (RC-F6): a heading fill can carry pre-heading eyebrow rows to splice
        # above its own row (empty for every other text fill).
        if fill.stacked_before:
            result = self._splice_rows_before_slot(result, slot_id, fill.stacked_before)
        return result

    def _fill_image_slot(self, html_str: str, slot_id: str, fill: SlotFill) -> str:
        """Update src (and optionally width/height/alt) on a data-slot image element."""
        # Find the img tag with this data-slot
        pattern = rf'(<img\b[^>]*\bdata-slot="{re.escape(slot_id)}"[^>]*/?>)'
        match = re.search(pattern, html_str)
        if not match:
            return html_str

        img_tag = match.group(1)
        new_tag = img_tag

        # Replace src
        new_tag = re.sub(r'\bsrc="[^"]*"', f'src="{html.escape(fill.value)}"', new_tag)

        # Apply attr_overrides — update existing attributes or insert new ones
        for attr, val in fill.attr_overrides.items():
            if re.search(rf'\b{attr}="[^"]*"', new_tag):
                new_tag = re.sub(rf'\b{attr}="[^"]*"', f'{attr}="{html.escape(val)}"', new_tag)
            else:
                # Insert the attribute before the closing /> or >
                new_tag = re.sub(r"(\s*/?>)$", f' {attr}="{html.escape(val)}"\\1', new_tag)

        # F3 (RC-F3): the width ATTR set above loses to the seed's inline
        # width:100%, so clamp inline max-width to the design width — a small
        # icon then renders at natural size while a full-bleed image (max-width
        # already its own width) stays byte-identical.
        width_ov = fill.attr_overrides.get("width")
        if width_ov is not None and width_ov.isdigit():
            new_tag = self._clamp_img_max_width(new_tag, int(width_ov))

        result = html_str.replace(img_tag, new_tag, 1)

        # F1 (RC-F1): stack the section's extra images as sibling rows around the
        # primary image's row — those before it in tree order above, those after
        # below. Injected here so every _fill_image_slot seed (full-width-image,
        # article-card, logo-header) gains multi-image support uniformly.
        if fill.stacked_before or fill.stacked_after:
            result = self._splice_stacked_rows(
                result, new_tag, fill.stacked_before, fill.stacked_after
            )
        return result

    @staticmethod
    def _clamp_img_max_width(img_tag: str, width_px: int) -> str:
        """Clamp an ``<img>``'s inline ``max-width`` to its design width (F3, RC-F3).

        The seed ``<img>`` carries ``width:100%`` (+ often ``max-width:600px``);
        the width ATTR alone loses to that, so the image balloons to the
        container. Capping ``max-width`` at the design width holds a small icon
        at natural size while keeping ``width:100%`` responsive. Returns the tag
        unchanged when it has no ``style`` attribute or its ``max-width`` already
        equals the design width (a full-bleed banner) — no byte churn.
        """
        style_m = re.search(r'style="([^"]*)"', img_tag)
        if style_m is None:
            return img_tag
        style = style_m.group(1)
        mw = re.search(r"max-width\s*:\s*(\d+)px", style)
        if mw is not None:
            if int(mw.group(1)) == width_px:
                return img_tag
            new_style = f"{style[: mw.start(1)]}{width_px}{style[mw.end(1) :]}"
        else:
            sep = "" if not style.strip() or style.rstrip().endswith(";") else ";"
            new_style = f"{style.rstrip()}{sep}max-width:{width_px}px;"
        return img_tag.replace(style_m.group(0), f'style="{new_style}"', 1)

    @staticmethod
    def _splice_stacked_rows(html_str: str, primary_img_tag: str, before: str, after: str) -> str:
        """Inject stacked ``<tr>`` image rows around the primary image's row (F1).

        Locates the ``<tr>…</tr>`` enclosing the just-filled primary ``<img>`` and
        splices ``before`` ahead of it and ``after`` behind it, keeping the new
        rows inside the same presentation table. The MSO ghost ``<tr>`` sits inside
        a conditional comment further upstream, so the nearest real ``<tr>`` before
        the image is the visible one. No-ops if the image isn't wrapped in a row
        (defensive).
        """
        img_pos = html_str.find(primary_img_tag)
        if img_pos == -1:
            return html_str
        opens = list(re.finditer(r"<tr\b", html_str[:img_pos]))
        if not opens:
            return html_str
        tr_start = opens[-1].start()
        close = html_str.find("</tr>", img_pos)
        if close == -1:
            return html_str
        tr_end = close + len("</tr>")
        return html_str[:tr_start] + before + html_str[tr_start:tr_end] + after + html_str[tr_end:]

    @staticmethod
    def _splice_rows_before_slot(html_str: str, slot_id: str, before: str) -> str:
        """Inject ``<tr>`` rows before the ``<tr>`` enclosing a text slot's ``<td>`` (F6).

        Mirrors :meth:`_splice_stacked_rows` but anchors on ``<td data-slot=...>``
        rather than the primary image tag: the pre-heading eyebrow rows land as
        siblings just above the heading row in the seed's table. The MSO ghost
        ``<tr>`` sits inside a conditional comment upstream, so the nearest real
        ``<tr>`` before the slot is the heading's own row. No-ops if the slot or
        its enclosing row isn't found (defensive).
        """
        m = re.search(rf'<td\b[^>]*\bdata-slot="{re.escape(slot_id)}"', html_str)
        if not m:
            return html_str
        opens = list(re.finditer(r"<tr\b", html_str[: m.start()]))
        if not opens:
            return html_str
        tr_start = opens[-1].start()
        return html_str[:tr_start] + before + html_str[tr_start:]

    @staticmethod
    def _splice_rows_after_slot(html_str: str, slot_id: str, after: str) -> str:
        """Inject ``<tr>`` rows after the ``<tr>`` enclosing a text slot's ``<td>`` (51.1).

        Anchors on the row-open ``<tr...>`` nearest before the ``<td data-slot=...>``,
        then finds THAT row's matching ``</tr>`` via :func:`_find_matching_close`
        (counting nested ``<tr>`` depth) so a body cell wrapping a
        ``_per_node_body_html`` ``<table>`` (c10) is not truncated at the inner row —
        a forward ``find("</tr>")`` would splice the composite INSIDE the body cell.
        Defensive no-op if the slot / its row open / its matching close isn't found —
        a composite whose ``after_slot`` isn't in the template keeps pre-51.1 output
        rather than dropping a row mid-table.
        """
        m = re.search(rf'<td\b[^>]*\bdata-slot="{re.escape(slot_id)}"', html_str)
        if not m:
            return html_str
        opens = list(re.finditer(r"<tr\b[^>]*>", html_str[: m.start()]))
        if not opens:
            return html_str
        close_start = _find_matching_close(html_str, "tr", opens[-1].end())
        if close_start is None:
            return html_str
        tr_end = close_start + len("</tr>")
        return html_str[:tr_end] + after + html_str[tr_end:]

    def _fill_composite_slot(self, html_str: str, fill: SlotFill) -> str:
        """Splice a composite slot's rendered row after its reference slot (51.1)."""
        if fill.composite is None:
            return html_str
        row = render_composite(fill.composite)
        return self._splice_rows_after_slot(html_str, fill.composite.after_slot, row)

    def _fill_cta_slot(self, html_str: str, slot_id: str, fill: SlotFill) -> str:
        """Update href on a data-slot link element."""
        # Match: <a data-slot="slot_id" href="..." ...>
        pattern = rf'(<a\b[^>]*\bdata-slot="{re.escape(slot_id)}"[^>]*>)'
        match = re.search(pattern, html_str)
        if not match:
            return html_str

        a_tag = match.group(1)
        new_tag = re.sub(r'\bhref="[^"]*"', f'href="{html.escape(fill.value)}"', a_tag)
        return html_str.replace(a_tag, new_tag, 1)

    def _fill_spacer_height(self, html_str: str, height: str) -> str:
        """Update spacer height in both MSO table and non-MSO div."""
        h = int(height) if height.isdigit() else 32
        # MSO: height="N" and style="...height:Npx..."
        result = re.sub(r'height="32"', f'height="{h}"', html_str)
        # Non-MSO div: style with height/line-height
        result = re.sub(r"height:\s*32px", f"height:{h}px", result)
        result = re.sub(r"line-height:\s*32px", f"line-height:{h}px", result)
        return result

    def _fill_hero_image(self, html_str: str, image_url: str) -> str:
        """Update hero background image URL in both CSS and VML."""
        safe_url = html.escape(image_url)
        # CSS: background-image: url('...')
        result = re.sub(
            r"background-image:\s*url\('[^']*'\)",
            f"background-image: url('{safe_url}')",
            html_str,
        )
        # VML: <v:fill ... src="..." />
        result = re.sub(
            r'(<v:fill\b[^>]*\bsrc=")[^"]*(")',
            rf"\g<1>{safe_url}\g<2>",
            result,
        )
        return result

    def _apply_token_overrides(
        self,
        html_str: str,
        overrides: list[TokenOverride],
    ) -> str:
        """Apply design token overrides to inline styles."""
        result = html_str
        section_padding: dict[str, float] = {}

        for override in overrides:
            prop = override.css_property
            val = override.value
            target = override.target_class

            if target == "_outer":
                if prop == "background-color" and _OUTER_CLASS_PRESENT_RE.search(result):
                    # Phase 50.4 component HTML with explicit _outer class —
                    # avoid the legacy "first style block" heuristic which
                    # would otherwise overwrite the inner card's bg.
                    result = self._replace_outer_bg_color(result, val)
                    result = self._replace_bg_class_color(result, val)
                elif prop == "background-color" and _first_bg_is_overlay_or_cta(result):
                    # CE-8: the first background-color is an overlay over a
                    # background image, or a button; paint the section surface.
                    result = self._upsert_first_table_bg_color(result, val)
                    result = self._replace_bg_class_color(result, val)
                elif prop == "background-color":
                    # Legacy components without _outer class.
                    replaced = self._replace_first_css_prop(result, prop, val)
                    replaced = self._replace_bg_class_color(replaced, val)
                    if replaced == result:
                        # RC-F2: bg-less seeds (the image seeds) carry no
                        # background-color to replace and no bg-class element,
                        # so the override would no-op and a dark section band
                        # flips white. Insert the surface instead.
                        replaced = self._insert_first_table_bg_color(result, val)
                    result = replaced
                elif prop == "background-image":
                    # 53.3b — reattached section gradient; Outlook keeps the
                    # solid bgcolor stamped by the background-color override.
                    result = self._apply_outer_bg_image(result, val)
                else:
                    # Legacy components without _outer class (non-bg props).
                    result = self._replace_first_css_prop(result, prop, val)
            elif target == "_inner":
                if prop == "background-color":
                    replaced = self._replace_inner_bg_color(result, val)
                    if replaced == result:
                        # RC-F7: column-layout seeds have no _inner target, so a
                        # card section's inner_bg would no-op and content renders
                        # on the bare band. Wrap the col[234]-bg cell body in a
                        # card surface (mirrors the RC-F2 insert-on-no-op).
                        replaced = self._wrap_col_bg_inner_card(result, val)
                    result = replaced
                elif prop == "border-radius":
                    result = self._replace_inner_radius(result, val)
                elif prop == "width":
                    result = self._replace_inner_width(result, val)
                elif prop == "__html_attr_align":
                    result = self._set_inner_align_attr(result, val)
                elif prop == "__html_attr_class_add":
                    result = self._add_inner_class(result, val)
            elif (
                target.startswith("_image_")
                and prop.startswith("border-")
                and prop.endswith("-radius")
            ):
                node_id = target[len("_image_") :]
                result = self._apply_image_corner_radius(result, node_id, prop, val)
            elif target.startswith("_text_") and prop in _TEXT_NODE_STYLE_PROPS:
                node_id = target[len("_text_") :]
                result = self._apply_text_node_style(result, node_id, prop, val)
            elif target == "_heading" and prop in ("padding-top", "padding-bottom"):
                heading = re.search(rf'<td\b[^>]*\bdata-slot="(?:{_HEADING_SLOTS})"[^>]*>', result)
                if heading is not None:
                    side = {prop.removeprefix("padding-"): _px_value(val)}
                    result = _pad_cell(result, *heading.span(), side)
            elif target == "_heading" and prop == "font-family":
                result = self._replace_heading_font(result, val)
            elif target == "_heading" and prop == "color":
                result = self._replace_heading_color(result, val)
            elif target == "_body" and prop == "font-family":
                result = self._replace_body_font(result, val)
            elif target == "_body" and prop == "color":
                result = self._replace_body_color(result, val)
            elif target == "_heading" and prop == "font-size":
                result = self._replace_heading_size(result, val)
            elif target == "_body" and prop == "font-size":
                result = self._replace_body_size(result, val)
            elif target == "_heading" and prop == "text-align":
                result = self._replace_heading_align(result, val)
            elif target == "_body" and prop == "text-align":
                result = self._replace_body_align(result, val)
            elif target in ("_heading", "_body") and prop in _TYPOGRAPHY_PROPS:
                result = self._apply_typography_prop(result, target, prop, val)
            elif target == "_cell" and prop.startswith("padding-"):
                section_padding[prop.removeprefix("padding-")] = _px_value(val)
            elif target == "_cta":
                if prop == "background-color":
                    result = self._replace_cta_background_color(result, val)
                    result = self._replace_cta_bgcolor_attr(result, val)
                elif prop == "color":
                    result = self._replace_cta_text_color(result, val)
                elif prop in _CTA_SHAPE_PROPS:
                    result = self._upsert_cta_shape_prop(result, prop, val)
            elif target in ("_cta_primary", "_cta_secondary"):
                # phase-53-b8-cta-pair-color-fidelity: per-button overrides
                # scoped to one cta-pair button block (class cta-primary /
                # cta-secondary).
                class_name = "cta-primary" if target == "_cta_primary" else "cta-secondary"
                result = self._apply_cta_pair_override(result, class_name, prop, val)
            elif target == "_divider" and prop == "border-top":
                # 53.5 — divider rule from the design's LINE stroke.
                result = self._replace_divider_border(result, val)

        # After the loop, so the RC-F7 card wrapper exists whatever the override order.
        return self._apply_section_padding(result, section_padding, self._container_width)

    @staticmethod
    def _apply_section_padding(html_str: str, sides: dict[str, float], width: int) -> str:
        """Put the section's padding around all of its rows and columns, once.

        The root is the section's first visible table. The RC-F7 card wrapper's cell, or
        a root of one cell (a column row, an image, a divider), takes every side. With
        several rows, top goes on the first row, bottom on the last, and each row's
        first and last cells take left and right. A side the design does not give
        keeps the cell's own value. With several rows, so does a bottom of 0: ingest
        fills a side the design does not give with 0, and the last row keeps its own
        bottom (a text block's button row: 24px), as it did before this placement.
        A fixed-width table that opens a cell taking both sides becomes fluid within
        the box they leave.
        """
        if not sides:
            return html_str
        scan = _COMMENT_SPAN_RE.sub(lambda c: " " * len(c.group(0)), html_str)
        card = _CARD_WRAPPER_CELL_RE.search(scan)
        if card is not None:
            start = scan.rfind("<td", 0, card.start(1))
            return _pad_cell(html_str, start, scan.index(">", card.end(1)) + 1, sides)
        rows = _root_rows(scan)
        if len(rows) > 1 and sides.get("bottom") == 0:
            sides = {side: v for side, v in sides.items() if side != "bottom"}
        targets: list[tuple[int, int, dict[str, float]]] = []
        for i, row in enumerate(rows):
            for j, (start, end) in enumerate(row):
                edges = {
                    "top": i == 0,
                    "bottom": i == len(rows) - 1,
                    "left": j == 0,
                    "right": j == len(row) - 1,
                }
                own = {side: v for side, v in sides.items() if edges[side]}
                if own:
                    targets.append((start, end, own))
        for start, end, own in reversed(targets):
            if own.keys() >= {"left", "right"} and own["left"] + own["right"] > 0:
                html_str = _fit_cell_table(
                    html_str, scan, end, width - int(own["left"] + own["right"])
                )
            html_str = _pad_cell(html_str, start, end, own)
        return html_str

    _DIVIDER_BORDER_RE = re.compile(
        r'(class="(?:[^"]*\s)?divider-line(?:\s[^"]*)?"[^>]*style="[^"]*?)'
        r"border-top:\s*[^;\"]+([;\"\'])"
    )

    def _replace_divider_border(self, html_str: str, value: str) -> str:
        """Replace ``border-top`` on the ``divider-line`` element (53.5).

        The divider seeds render their rule as an inline ``border-top`` on a
        ``class="divider-line"`` div; the design's LINE stroke supplies the
        real colour + thickness. No-op when the seed has no such element.
        """
        safe = html.escape(value, quote=True)
        return self._DIVIDER_BORDER_RE.sub(rf"\g<1>border-top:{safe}\g<2>", html_str)

    def _replace_first_css_prop(self, html_str: str, prop: str, value: str) -> str:
        """Replace the first occurrence of a CSS property in a style attribute."""
        pattern = rf'(style="[^"]*?){re.escape(prop)}:\s*[^;"]+(;?)'
        return re.sub(pattern, rf"\g<1>{prop}:{value}\g<2>", html_str, count=1)

    def _replace_heading_font(self, html_str: str, font: str) -> str:
        """Replace font-family on heading elements (data-slot or semantic class)."""
        safe = font_stack(font)
        repl = rf"\g<1>font-family:{safe}\g<2>"
        result = _HEADING_SLOT_FONT_RE.sub(repl, html_str)
        return _HEADING_CLASS_FONT_RE.sub(repl, result)

    def _replace_body_font(self, html_str: str, font: str) -> str:
        """Replace font-family on body elements (data-slot or semantic class)."""
        safe = font_stack(font)
        repl = rf"\g<1>font-family:{safe}\g<2>"
        result = _BODY_SLOT_FONT_RE.sub(repl, html_str)
        return _BODY_CLASS_FONT_RE.sub(repl, result)

    def _replace_heading_color(self, html_str: str, color: str) -> str:
        """Replace color on heading elements (data-slot or semantic class).

        Uses negative lookbehind to avoid matching background-color:.
        """
        safe = html.escape(color, quote=True)
        repl = rf"\g<1>color:{safe}\g<2>"
        result = _HEADING_SLOT_COLOR_RE.sub(repl, html_str)
        return _HEADING_CLASS_COLOR_RE.sub(repl, result)

    def _replace_body_color(self, html_str: str, color: str) -> str:
        """Replace color on body elements (data-slot or semantic class).

        Uses negative lookbehind to avoid matching background-color:.
        """
        safe = html.escape(color, quote=True)
        repl = rf"\g<1>color:{safe}\g<2>"
        result = _BODY_SLOT_COLOR_RE.sub(repl, html_str)
        return _BODY_CLASS_COLOR_RE.sub(repl, result)

    def _replace_heading_size(self, html_str: str, size: str) -> str:
        """Replace font-size on heading elements (data-slot or semantic class)."""
        safe = html.escape(size, quote=True)
        repl = rf"\g<1>font-size:{safe}\g<2>"
        result = _HEADING_SLOT_SIZE_RE.sub(repl, html_str)
        return _HEADING_CLASS_SIZE_RE.sub(repl, result)

    def _replace_body_size(self, html_str: str, size: str) -> str:
        """Replace font-size on body elements (data-slot or semantic class)."""
        safe = html.escape(size, quote=True)
        repl = rf"\g<1>font-size:{safe}\g<2>"
        result = _BODY_SLOT_SIZE_RE.sub(repl, html_str)
        return _BODY_CLASS_SIZE_RE.sub(repl, result)

    def _replace_heading_align(self, html_str: str, align: str) -> str:
        """Apply text-align to heading elements (data-slot or semantic class).

        Two-pass per element type: replace an existing inline ``text-align:``
        when present, otherwise inject one into the ``style=`` attribute. The
        slot pass runs before the class pass; the insert lookahead skips any
        element that already carries ``text-align:`` so a cell matched by both
        ``data-slot`` and ``class`` is not injected twice. Invalid values are
        rejected (defence-in-depth against CSS injection).
        """
        align = align.lower()
        if align not in _ALLOWED_TEXT_ALIGN:
            return html_str
        result = _HEADING_SLOT_ALIGN_RE.sub(rf"\g<1>text-align:{align}\g<2>", html_str)
        result = _HEADING_CLASS_ALIGN_RE.sub(rf"\g<1>text-align:{align}\g<2>", result)
        result = _HEADING_SLOT_ALIGN_INSERT_RE.sub(rf"\g<1>text-align:{align};", result)
        return _HEADING_CLASS_ALIGN_INSERT_RE.sub(rf"\g<1>text-align:{align};", result)

    def _replace_body_align(self, html_str: str, align: str) -> str:
        """Apply text-align to body elements (data-slot or semantic class).

        Mirrors :meth:`_replace_heading_align` — replace-or-inject across the
        slot and class element sets, double-inject-safe via the lookahead, with
        value validation.
        """
        align = align.lower()
        if align not in _ALLOWED_TEXT_ALIGN:
            return html_str
        result = _BODY_SLOT_ALIGN_RE.sub(rf"\g<1>text-align:{align}\g<2>", html_str)
        result = _BODY_CLASS_ALIGN_RE.sub(rf"\g<1>text-align:{align}\g<2>", result)
        result = _BODY_SLOT_ALIGN_INSERT_RE.sub(rf"\g<1>text-align:{align};", result)
        return _BODY_CLASS_ALIGN_INSERT_RE.sub(rf"\g<1>text-align:{align};", result)

    @staticmethod
    def _validate_typography_value(prop: str, value: str) -> str | None:
        """Sanitise a typography prop value; return ``None`` to drop it.

        Defence-in-depth against CSS injection even though the matcher already
        constrains emission. ``letter-spacing`` accepts a leading ``-``.
        """
        if prop == "font-weight":
            return value if _FONT_WEIGHT_VALUE_RE.match(value) else None
        if prop == "line-height":
            return value if _LINE_HEIGHT_VALUE_RE.match(value) else None
        if prop == "letter-spacing":
            return value if _LETTER_SPACING_VALUE_RE.match(value) else None
        if prop == "text-transform":
            lowered = value.lower()
            return lowered if lowered in _ALLOWED_TEXT_TRANSFORM else None
        if prop == "text-decoration":
            lowered = value.lower()
            return lowered if lowered in _ALLOWED_TEXT_DECORATION else None
        return None

    def _apply_typography_prop(
        self,
        html_str: str,
        target: str,
        prop: str,
        value: str,
    ) -> str:
        """Replace-or-inject a typography prop on heading/body cells (Phase 52.4).

        Generalises the ``text-align`` four-pass (slot replace, class replace,
        slot insert, class insert) over the typography prop set. The insert
        passes carry a negative lookahead so a cell matched by both ``data-slot``
        and ``class`` is never double-injected. Invalid values are dropped.
        """
        safe = self._validate_typography_value(prop, value)
        if safe is None:
            return html_str
        escaped = html.escape(safe, quote=True)
        regexes = _HEADING_PROP_RE[prop] if target == "_heading" else _BODY_PROP_RE[prop]
        result = regexes.slot_replace.sub(rf"\g<1>{prop}:{escaped}\g<2>", html_str)
        result = regexes.class_replace.sub(rf"\g<1>{prop}:{escaped}\g<2>", result)
        result = regexes.slot_insert.sub(rf"\g<1>{prop}:{escaped};", result)
        return regexes.class_insert.sub(rf"\g<1>{prop}:{escaped};", result)

    def _replace_bg_class_color(self, html_str: str, color: str) -> str:
        """Replace background-color on elements with background container classes."""
        safe = html.escape(color, quote=True)
        repl = rf"\g<1>background-color:{safe}\g<2>"
        return _BG_CLASS_BGCOLOR_RE.sub(repl, html_str)

    def _replace_outer_bg_color(self, html_str: str, color: str) -> str:
        """Apply background-color to elements carrying ``class="_outer"`` (Phase 50.4).

        Two-pass: replace inline ``background-color:`` if present, otherwise
        inject one. Stamps ``bgcolor`` attribute when missing for Outlook.
        """
        safe = html.escape(color, quote=True)
        result = _OUTER_CLASS_BGCOLOR_RE.sub(rf"\g<1>background-color:{safe}\g<2>", html_str)
        result = _OUTER_CLASS_BG_INSERT_RE.sub(rf"\g<1>background-color:{safe};", result)
        bgcolor_pattern = re.compile(
            r'(<(?:table|td)\b)((?:(?!\bbgcolor=)[^>])*?\bclass="(?:[^"]*\s)?_outer'
            r'(?:\s[^"]*)?"(?:(?!\bbgcolor=)[^>])*?)(/?>)'
        )
        return bgcolor_pattern.sub(rf'\g<1>\g<2> bgcolor="{safe}"\g<3>', result)

    def _insert_first_table_bg_color(self, html_str: str, color: str) -> str:
        """Insert ``background-color`` onto the first visible presentation table.

        RC-F2: bg-less seeds (the image seeds) have no ``_outer`` class and no
        ``background-color`` declaration for the ``_outer`` override to replace,
        so a dark section band would otherwise flip white. Inject the surface
        into the first ``<table role="presentation" width="100%">`` — the
        section's outer table; the MSO ghost is fixed-width, so ``width="100%"``
        skips it — and stamp a matching ``bgcolor`` attribute for Outlook,
        mirroring :meth:`_replace_outer_bg_color`. Only the first such table is
        touched (``count=1``).
        """
        safe = html.escape(color, quote=True)

        def _inject(match: re.Match[str]) -> str:
            tag = match.group(0)
            if 'style="' in tag:
                tag = tag.replace('style="', f'style="background-color:{safe};', 1)
            else:
                tag = f'{tag[:-1]} style="background-color:{safe};">'
            if "bgcolor=" not in tag:
                tag = f'{tag[:-1]} bgcolor="{safe}">'
            return tag

        # First VISIBLE presentation table: role="presentation" + width="100%"
        # in any attribute order (the fixed-width MSO ghost is skipped).
        return _FIRST_VISIBLE_TABLE_RE.sub(_inject, html_str, count=1)

    def _upsert_first_table_bg_color(self, html_str: str, color: str) -> str:
        """Replace-or-insert ``background-color`` on the first visible presentation table (CE-8).

        The legacy ``_outer`` target when the first ``background-color`` in the
        seed is an overlay or CTA chrome (:func:`_first_bg_is_overlay_or_cta`).
        Stamps ``bgcolor`` for Outlook (replacing an existing one), as
        :meth:`_insert_first_table_bg_color`.
        """
        safe = html.escape(color, quote=True)

        def _inject(match: re.Match[str]) -> str:
            tag = match.group(0)
            style_match = re.search(r'style="([^"]*)"', tag)
            if style_match is None:
                tag = f'{tag[:-1]} style="background-color:{safe};">'
            else:
                body = self._upsert_style_decl(style_match.group(1), "background-color", safe)
                tag = tag[: style_match.start(1)] + body + tag[style_match.end(1) :]
            if "bgcolor=" in tag:
                return re.sub(r'\bbgcolor="[^"]*"', lambda _m: f'bgcolor="{safe}"', tag, count=1)
            return f'{tag[:-1]} bgcolor="{safe}">'

        return _FIRST_VISIBLE_TABLE_RE.sub(_inject, html_str, count=1)

    def _apply_outer_bg_image(self, html_str: str, value: str) -> str:
        """Upsert ``background-image`` onto the section's outer surface (53.3b).

        Targets the ``class="_outer"`` element when present (replace-or-insert,
        mirroring :meth:`_replace_outer_bg_color`); otherwise upserts into the
        first visible presentation table — the section's outer table; the
        fixed-width MSO ghost is skipped. Outlook ignores CSS gradients and
        keeps the solid ``bgcolor`` stamped by the background-color override
        (no VML gradient in v1 — ceiling doc §2).
        """
        safe = html.escape(value, quote=True)
        if _OUTER_CLASS_PRESENT_RE.search(html_str):
            result = _OUTER_CLASS_BGIMG_RE.sub(rf"\g<1>background-image:{safe}\g<2>", html_str)
            return _OUTER_CLASS_BGIMG_INSERT_RE.sub(rf"\g<1>background-image:{safe};", result)

        def _inject(match: re.Match[str]) -> str:
            tag = match.group(0)
            style_match = re.search(r'style="([^"]*)"', tag)
            if style_match is None:
                return f'{tag[:-1]} style="background-image:{safe};">'
            new_body = self._upsert_style_decl(style_match.group(1), "background-image", safe)
            return tag[: style_match.start(1)] + new_body + tag[style_match.end(1) :]

        pattern = re.compile(r'<table\b(?=[^>]*\brole="presentation")(?=[^>]*\bwidth="100%")[^>]*>')
        return pattern.sub(_inject, html_str, count=1)

    def _wrap_col_bg_inner_card(self, html_str: str, color: str) -> str:
        """Wrap a column-layout section's body in an inner card surface (RC-F7).

        column-layout-{2,3,4} seeds carry no ``class="_inner"`` element, so a
        section with ``inner_bg`` set — a card floating on a coloured band (LEGO
        benefit cards) — loses its surface: the ``_inner`` bg override no-ops and
        content renders on the bare band. Mirroring RC-F2's insert-on-no-op
        (:meth:`_insert_first_table_bg_color`), when the ``_inner`` bg override
        finds no target AND the section rendered through a ``col[234]-bg`` cell,
        wrap that cell's whole body in ONE ``<table class="product-card _inner">``
        painted with the card colour. A single per-section wrapper spans every
        column so the surface is uniform — per-column wrapping would leave the
        band exposed below the shorter column (col_1 image vs col_2 text differ
        in height). ``product-card`` is a static dark-mode class
        (``converter_service.py`` -> ``#2d2d44``), so the card flips to the
        nested-card shade in dark mode with no dark-CSS change. Byte-identical
        no-op when no ``col[234]-bg`` cell is present (non-column seed).
        """
        safe = html.escape(color, quote=True)
        cell_match = _COL_BG_CELL_OPEN_RE.search(html_str)
        if cell_match is None:
            return html_str  # not a column-layout seed -> byte-identical no-op
        content_start = cell_match.end()
        close = _find_matching_close(html_str, "td", content_start)
        if close is None:
            return html_str  # unbalanced markup -> leave untouched
        body = html_str[content_start:close]
        # NB: no ``border-collapse`` in the base style. When ``inner_radius`` is
        # set, :meth:`_replace_inner_radius` PREPENDS ``border-collapse:separate;
        # overflow:hidden`` (needed to clip rounded corners); a base
        # ``border-collapse:collapse`` would sit LATER in the value and win,
        # defeating the rounding. ``cellspacing="0"`` already kills cell spacing,
        # so the browser default (separate) is safe for the square case.
        wrapper_open = (
            '<table role="presentation" class="product-card _inner" width="100%" '
            'cellpadding="0" cellspacing="0" border="0" '
            f'style="mso-table-lspace:0pt;mso-table-rspace:0pt;background-color:{safe};" '
            f'bgcolor="{safe}"><tr><td style="padding:0;">'
        )
        return (
            html_str[:content_start] + wrapper_open + body + "</td></tr></table>" + html_str[close:]
        )

    def _replace_inner_bg_color(self, html_str: str, color: str) -> str:
        """Apply background-color to elements carrying ``class="_inner"``.

        Two-pass:
        * If an inline ``background-color:`` already exists on the ``_inner``
          element, replace it.
        * Otherwise, inject a ``background-color:`` declaration into the
          existing style attribute.

        Also stamps a matching ``bgcolor=`` attribute when none is present —
        Outlook reads the attribute, modern clients prefer the inline style.
        """
        safe = html.escape(color, quote=True)
        result = _INNER_CLASS_BGCOLOR_RE.sub(rf"\g<1>background-color:{safe}\g<2>", html_str)
        # Inject when the _inner element has a style attr but no background-color
        result = _INNER_CLASS_BG_INSERT_RE.sub(rf"\g<1>background-color:{safe};", result)
        # Stamp bgcolor attribute on the same element when missing (Outlook)
        bgcolor_pattern = re.compile(
            r'(<(?:table|td)\b)((?:(?!\bbgcolor=)[^>])*?\bclass="(?:[^"]*\s)?_inner'
            r'(?:\s[^"]*)?"(?:(?!\bbgcolor=)[^>])*?)(/?>)'
        )
        return bgcolor_pattern.sub(rf'\g<1>\g<2> bgcolor="{safe}"\g<3>', result)

    def _replace_inner_radius(self, html_str: str, value: str) -> str:
        """Apply border-radius to elements carrying ``class="_inner"``.

        Replaces an existing inline ``border-radius:`` when present; otherwise
        injects one alongside ``border-collapse:separate; overflow:hidden;`` so
        rounded corners actually clip in clients that support them.
        """
        safe = html.escape(value, quote=True)
        result = _INNER_CLASS_RADIUS_RE.sub(rf"\g<1>border-radius:{safe}\g<2>", html_str)
        result = _INNER_CLASS_RADIUS_INSERT_RE.sub(
            rf"\g<1>border-radius:{safe};border-collapse:separate;overflow:hidden;",
            result,
        )
        return result

    def _replace_inner_width(self, html_str: str, value: str) -> str:
        """Apply width to elements carrying ``class="_inner"`` (Rule 11)."""
        safe = html.escape(value, quote=True)
        result = _INNER_CLASS_WIDTH_RE.sub(rf"\g<1>width:{safe}\g<2>", html_str)
        result = _INNER_CLASS_WIDTH_INSERT_RE.sub(rf"\g<1>width:{safe};", result)
        return result

    def _set_inner_align_attr(self, html_str: str, value: str) -> str:
        """Set ``align="<value>"`` attribute on the ``_inner`` element (Rule 11)."""
        if value not in ("left", "center", "right"):
            return html_str
        safe = html.escape(value, quote=True)
        result, replaced = _INNER_CLASS_ALIGN_REPLACE_RE.subn(
            rf'\g<1>align="{safe}"',
            html_str,
        )
        if replaced:
            return result
        return _INNER_CLASS_ELEMENT_RE.sub(
            rf'\g<1>\g<2> align="{safe}"\g<3>\g<4>',
            html_str,
        )

    def _add_inner_class(self, html_str: str, value: str) -> str:
        """Append a class token to ``class="_inner ..."`` (Rule 11 ``wf`` add)."""
        token = value.strip()
        if not token:
            return html_str
        safe = html.escape(token, quote=True)

        def _replace(match: re.Match[str]) -> str:
            existing = match.group(2)
            tokens = existing.split()
            if safe in tokens:
                return match.group(0)
            return f"{match.group(1)}{existing} {safe}{match.group(3)}"

        return _INNER_CLASS_ATTR_RE.sub(_replace, html_str)

    def _apply_image_corner_radius(
        self,
        html_str: str,
        node_id: str,
        prop: str,
        value: str,
    ) -> str:
        """Apply per-corner border-radius to ``<img data-node-id="X">`` (Rule 10).

        Per-corner longhand survives more legacy renderers (Outlook 2016, AOL)
        than the shorthand. Also stamps ``overflow:hidden`` on the parent
        ``<td>`` so WebKit clients clip the corners.
        """
        safe_prop = re.escape(prop)
        safe_val = html.escape(value, quote=True)
        safe_node = re.escape(node_id)

        # Merge the longhand into the matching <img>'s own style attribute,
        # regardless of whether ``style=`` precedes or follows ``data-node-id``
        # (attribute order varies by template). Operating on the whole tag is
        # what prevents emitting a second ``style=`` attribute — the prior
        # ``data-node-id"[^>]*style="`` form silently missed when ``style``
        # came first and fell through to appending a duplicate attribute.
        img_tag = re.compile(rf'<img\b[^>]*\bdata-node-id="{safe_node}"[^>]*?/?>')
        style_decl = re.compile(r'(style=")([^"]*)(")')
        prop_in_style = re.compile(rf'{safe_prop}:\s*[^;"]+;?')

        def _merge_into_img(m: re.Match[str]) -> str:
            tag = m.group(0)
            sm = style_decl.search(tag)
            if sm is None:
                # No style attr at all — add one before the closing > / />
                return re.sub(r"(/?>)\Z", rf' style="{prop}:{safe_val};"\g<1>', tag, count=1)
            body = sm.group(2)
            if prop_in_style.search(body):
                new_body = prop_in_style.sub(f"{prop}:{safe_val};", body, count=1)
            else:
                sep = "" if (body == "" or body.rstrip().endswith(";")) else ";"
                new_body = f"{body}{sep}{prop}:{safe_val};"
            return tag[: sm.start(2)] + new_body + tag[sm.end(2) :]

        result = img_tag.sub(_merge_into_img, html_str)

        # Stamp overflow:hidden on the wrapping <td> when missing
        td_pattern = re.compile(
            rf'(<td\b[^>]*style=")((?:(?!overflow:)[^"])*)(")'
            rf'((?:(?!<td\b)(?!</td>).)*?<img\b[^>]*\bdata-node-id="{safe_node}")',
            re.DOTALL,
        )
        result = td_pattern.sub(
            r"\g<1>\g<2>overflow:hidden;\g<3>\g<4>",
            result,
        )
        return result

    @staticmethod
    def _upsert_style_decl(body: str, prop: str, safe_val: str) -> str:
        """Replace ``prop`` in a style-attribute body, or append it.

        The lookbehind keeps compound names apart: ``color`` must not match
        inside ``background-color``, nor ``line-height`` inside
        ``mso-line-height-rule``.
        """
        prop_in_style = re.compile(rf'(?<![-\w]){re.escape(prop)}:\s*[^;"]+;?')
        if prop_in_style.search(body):
            return prop_in_style.sub(f"{prop}:{safe_val};", body, count=1)
        sep = "" if (body == "" or body.rstrip().endswith(";")) else ";"
        return f"{body}{sep}{prop}:{safe_val};"

    def _color_footer_legal(self, html_str: str, section: EmailSection) -> str:
        """Give the links, separators and legal lines the converter adds to a footer one colour.

        The first of the design's own text colours that reads on all the colours the
        footer shows, else white, else black. On one colour, one of the last two always
        reaches 4.5:1. Only the colour of a whole text counts; a run's is an accent, not
        the footer's text.
        """
        scan = _COMMENT_SPAN_RE.sub(lambda c: " " * len(c.group(0)), html_str)
        cell = _FOOTER_LEGAL_CELL_RE.search(scan)
        if cell is None:
            return html_str
        end = _find_matching_close(scan, "td", cell.end())
        if end is None:
            return html_str
        # One colour for both clients: judged on the gradient browsers show, not the solid
        # under it. An image can hide the fill; then white, the page, is the best known.
        surface = _surface_behind(scan, cell.start(), {}, gradient_stops=True) or ["#ffffff"]
        own = (_safe_color(text.text_color, "") for text in section.texts)
        color = next(
            (
                c
                for c in (*own, "#ffffff")
                if c and is_readable(c, surface, minimum=_MIN_TEXT_CONTRAST)
            ),
            "#000000",
        )
        lines = _FOOTER_LEGAL_STYLE_RE.sub(
            lambda m: m[1] + self._upsert_style_decl(m[2], "color", color),
            html_str[cell.end() : end],
        )
        return html_str[: cell.end()] + lines + html_str[end:]

    def _apply_text_node_style(self, html_str: str, node_id: str, prop: str, value: str) -> str:
        """Upsert one typography declaration into ``<td data-node-id="X">`` (RC-D-prime).

        Mirrors the ``_image_<node_id>`` arm: the matcher stamps one per-node
        ``<td>`` anchor per body text, ``_fill_text_slot`` stamps a text slot's
        cell from its fill's recorded id (#431), and each ``_text_<node_id>`` override
        lands on its own anchor so every text node keeps its own design
        typography. ``<img>`` tags carry the same attribute and are excluded
        by matching ``<td`` only.
        """
        safe_val = font_stack(value) if prop == "font-family" else html.escape(value, quote=True)
        safe_node = re.escape(node_id)
        td_tag = re.compile(rf'<td\b[^>]*\bdata-node-id="{safe_node}"[^>]*>')
        style_decl = re.compile(r'(style=")([^"]*)(")')

        def _merge_into_td(m: re.Match[str]) -> str:
            tag = m.group(0)
            sm = style_decl.search(tag)
            if sm is None:
                return re.sub(r"(>)\Z", rf' style="{prop}:{safe_val};"\g<1>', tag, count=1)
            new_body = self._upsert_style_decl(sm.group(2), prop, safe_val)
            return tag[: sm.start(2)] + new_body + tag[sm.end(2) :]

        return td_tag.sub(_merge_into_td, html_str)

    _CTA_LINK_COLOR_RE = re.compile(
        r'(<a\b[^>]*data-slot="cta_url"[^>]*style="[^"]*?)(?<!background-)color:\s*[^;"]+(;?)'
    )

    def _replace_cta_text_color(self, html_str: str, color: str) -> str:
        """Replace color on <a> elements with data-slot='cta_url'."""
        safe = html.escape(color, quote=True)
        return self._CTA_LINK_COLOR_RE.sub(rf"\g<1>color:{safe}\g<2>", html_str)

    # A CTA element: a tag with class ``cta-btn``/``cta-ghost`` (the standalone
    # button seeds) or ``<a data-slot="cta_url">`` (inline CTAs in card seeds).
    # Both need ``class``/``data-slot`` before ``style`` on the same tag, as in
    # every component template today; the regression test
    # ``test_cta_override_skips_style_before_data_slot_regression`` locks that down.
    _CTA_TAG_RE = re.compile(
        r'<(?:[^>]*\bclass="(?:[^"]*\s)?cta-(?:btn|ghost)(?:\s[^"]*)?"|a\b[^>]*\bdata-slot="cta_url")'
        r'[^>]*\bstyle="([^"]*)"[^>]*>'
    )
    # The button's visible surface declares a background or a border; a link
    # inside a ``cta-btn`` table declares neither and is left alone (D5).
    _CTA_SURFACE_DECL_RE = re.compile(r"(?<![-\w])(?:background-color|border[-a-z]*)\s*:")
    _CTA_BORDER_DECL_RE = re.compile(r"(?<![-\w])border(?:-style)?\s*:")

    def _upsert_cta_shape_prop(self, html_str: str, prop: str, value: str) -> str:
        """Set a border or corner property on each CTA element's visible surface (#431).

        Replaces the declaration when the seed has it and inserts it when not,
        so a design's corners and stroke reach seeds that declare only the
        ``border-radius`` shorthand. A border colour on an element with no
        ``border``/``border-style`` also gets ``border-style:solid``, or it
        would not show.
        """
        safe = html.escape(value, quote=True)

        def _merge(m: re.Match[str]) -> str:
            body = m.group(1)
            if not self._CTA_SURFACE_DECL_RE.search(body):
                return m.group(0)
            if prop == "border-color" and not self._CTA_BORDER_DECL_RE.search(body):
                body = self._upsert_style_decl(body, "border-style", "solid")
            body = self._upsert_style_decl(body, prop, safe)
            tag = m.group(0)
            start, end = m.start(1) - m.start(0), m.end(1) - m.start(0)
            return tag[:start] + body + tag[end:]

        return self._CTA_TAG_RE.sub(_merge, html_str)

    _CTA_CLASS_BG_RE = re.compile(
        r'(<[^>]*\bclass="(?:[^"]*\s)?cta-(?:btn|ghost)(?:\s[^"]*)?"[^>]*style="[^"]*?)'
        r'background-color:\s*[^;"]+(;?)'
    )
    _CTA_LINK_BG_RE = re.compile(
        r'(<a\b[^>]*data-slot="cta_url"[^>]*style="[^"]*?)background-color:\s*[^;"]+(;?)'
    )

    def _replace_cta_background_color(self, html_str: str, color: str) -> str:
        """Replace background-color on CTA elements only."""
        safe = html.escape(color, quote=True)
        repl = rf"\g<1>background-color:{safe}\g<2>"
        result = self._CTA_CLASS_BG_RE.sub(repl, html_str)
        return self._CTA_LINK_BG_RE.sub(repl, result)

    _CTA_BGCOLOR_ATTR_RE = re.compile(
        r'(<[^>]*\bclass="(?:[^"]*\s)?cta-(?:btn|ghost)(?:\s[^"]*)?"[^>]*)\bbgcolor="[^"]*"'
    )

    def _replace_cta_bgcolor_attr(self, html_str: str, color: str) -> str:
        """Replace bgcolor="..." on tags carrying cta-btn/cta-ghost class."""
        safe = html.escape(color, quote=True)
        return self._CTA_BGCOLOR_ATTR_RE.sub(rf'\g<1>bgcolor="{safe}"', html_str)

    # Per-button cta-pair override (phase-53-b8-cta-pair-color-fidelity).
    # The cta-pair seed encodes button color as a bgcolor="" attribute (filled
    # primary only) plus a `border:Npx solid <hex>` shorthand — not the
    # `background-color:`/`border-color:` declarations the _cta helpers target.
    _CTA_BORDER_SHORTHAND_COLOR_RE = re.compile(r"(border:\s*\d+px\s+solid\s+)#[0-9a-fA-F]{3,8}")
    _CTA_BORDER_SHORTHAND_WIDTH_RE = re.compile(r"(border:\s*)\d+px(\s+solid)")

    def _apply_cta_pair_override(
        self, html_str: str, class_name: str, prop: str, value: str
    ) -> str:
        """Apply one color/shape override scoped to a single cta-pair button.

        The cta-pair seed renders two buttons distinguished by ``class_name``
        (``cta-primary``/``cta-secondary``); each is a self-contained,
        non-nested ``<table class="…cta-x…">…</table>``. Replacements are
        confined to that block so the primary and secondary buttons cannot
        bleed into each other (a global ``re.sub`` would paint both).

        Color surfaces per property:
          * ``background-color`` -> the ``bgcolor`` attribute (filled primary)
            AND the ``border:Npx solid <hex>`` shorthand. The shorthand sync is
            load-bearing: the outlined secondary has no ``bgcolor`` attribute,
            so its border is the only surface carrying its fill color.
          * ``color`` -> text color on the inner ``<td>`` and ``<a>``.
          * ``border-color`` / ``border-width`` -> the border shorthand (emitted
            after ``background-color`` so an explicit stroke wins the border).
          * ``border-radius`` -> the ``border-radius`` declaration.
          * the four corner properties -> upserted into the button table's
            style, so a design whose corners differ keeps them (#431).
        """
        block_re = re.compile(
            rf'(<table\b[^>]*\bclass="[^"]*\b{re.escape(class_name)}\b[^"]*"[^>]*>)'
            r"(.*?)(</table>)",
            re.DOTALL,
        )
        m = block_re.search(html_str)
        if not m:
            return html_str
        open_tag, body, close_tag = m.group(1), m.group(2), m.group(3)
        safe = html.escape(value, quote=True)

        if prop == "background-color":
            open_tag = re.sub(r'\bbgcolor="[^"]*"', f'bgcolor="{safe}"', open_tag)
            open_tag = self._CTA_BORDER_SHORTHAND_COLOR_RE.sub(rf"\g<1>{safe}", open_tag)
        elif prop == "color":
            body = re.sub(r'(?<!-)color:\s*[^;"]+', f"color:{safe}", body)
        elif prop == "border-color":
            open_tag = self._CTA_BORDER_SHORTHAND_COLOR_RE.sub(rf"\g<1>{safe}", open_tag)
        elif prop == "border-width":
            open_tag = self._CTA_BORDER_SHORTHAND_WIDTH_RE.sub(rf"\g<1>{safe}\g<2>", open_tag)
        elif prop == "border-radius":
            open_tag = re.sub(r'border-radius:\s*[^;"]+', f"border-radius:{safe}", open_tag)
        elif prop in _CTA_CORNER_PROPS:
            open_tag = re.sub(
                r'(\bstyle=")([^"]*)',
                lambda sm: sm[1] + self._upsert_style_decl(sm[2], prop, safe),
                open_tag,
                count=1,
            )

        return html_str[: m.start()] + open_tag + body + close_tag + html_str[m.end() :]

    # A converter-emitted real image always resolves to a RELATIVE
    # ``/api/v1/design-sync/assets/…`` src (both the corpus fallback in
    # ``_resolve_image_url`` and the production asset map in import_service). So
    # ANY absolute ``http(s)://`` img src is an unfilled seed placeholder
    # (fakeimg.pl, via.placeholder.com, …). F4b (RC-F4) drops the whole ``<img>``
    # — and a sole-child wrapping ``<a>`` — rather than blanking the src, so the
    # placeholder's "Feature icon"-class alt is removed with it (blanking src
    # alone leaks the alt).
    _PLACEHOLDER_LINKED_IMG_RE = re.compile(
        r'<a\b[^>]*>\s*<img\b[^>]*\bsrc="https?://[^"]*"[^>]*>\s*</a>', re.IGNORECASE
    )
    _PLACEHOLDER_IMG_RE = re.compile(r'<img\b[^>]*\bsrc="https?://[^"]*"[^>]*>', re.IGNORECASE)
    # Non-img placeholder hrefs keep the blank-to-empty behaviour.
    _PLACEHOLDER_HREF_RE = re.compile(
        r'(href)="https?://(?:via\.placeholder\.com|placehold\.co|placeholder\.com|fakeimg\.pl)[^"]*"'
    )

    def _strip_placeholder_urls(self, html_str: str) -> str:
        """Drop leftover placeholder images; blank placeholder-host hrefs."""
        result = self._PLACEHOLDER_LINKED_IMG_RE.sub("", html_str)
        result = self._PLACEHOLDER_IMG_RE.sub("", result)
        return self._PLACEHOLDER_HREF_RE.sub(r'\1=""', result)

    def _fit_full_bleed_widths(self, html_str: str, width: int, *, keep_cap: bool = False) -> str:
        """Fit a seed's full-bleed (600/640) table widths to where it renders.

        Seeds hardcode a full-bleed width of 600/640 as a ``width="…"``
        attribute or a ``[max-]width:…px`` style. Only those two values are
        touched (never column sub-widths, ``height``, or URL digits).

        - ``<!--[if mso]>`` blocks: both forms become the container ``width``.
          Outlook ignores ``max-width`` and honours the fixed width, so a 640
          declaration inside a narrower container overflows (Mode D).
        - Visible ``<table>`` tags, outside every Outlook-only block: a fixed
          width becomes ``100%``, so the table takes the width of the padded cell
          that holds it unless fixed columns inside hold it open (the document
          shell caps it at the container width), and ``max-width`` becomes the
          container ``width`` unless ``keep_cap``. ``<img>`` widths belong to ``_fill_image_slot``.
        - A card the design sized (Rule 11) keeps that width as its cap.
        """

        def _fit(match: re.Match[str]) -> str:
            block = match.group(0)
            if block.startswith("<table"):
                if card := _DESIGN_CARD_RE.search(block):
                    cap = card.group(1)
                    tag = re.sub(r'\bwidth="[^"]*"', f'width="{cap}"', block)
                    tag = re.sub(r"(?<![-\w])width:\s*(?:600|640)px;?", "", tag)
                    return tag.replace('style="', f'style="width:100%;max-width:{cap}px;', 1)
                tag = re.sub(r'\bwidth="(?:600|640)"', 'width="100%"', block)
                tag = re.sub(r"(?<![-\w])width:(\s*)(?:600|640)px", r"width:\g<1>100%", tag)
                if keep_cap:
                    return tag
                return re.sub(r"max-width:(\s*)(?:600|640)px", rf"max-width:\g<1>{width}px", tag)
            # A VML button's width is the design's, already clamped (CE-11).
            if not block.startswith("<!--[if mso]>") or "<v:roundrect" in block:
                return block
            # Attribute form: width="600" / width="640".
            block = re.sub(r'width="(?:600|640)"', f'width="{width}"', block)
            # Style form: width:600px / width:640px / max-width:…px — the
            # ``max-``/``min-`` prefix and any spacing are preserved.
            block = re.sub(
                r"(max-width:|width:)(\s*)(?:600|640)px",
                rf"\g<1>\g<2>{width}px",
                block,
            )
            return block

        return _OUTLOOK_ONLY_BLOCK_OR_TABLE_RE.sub(_fit, html_str)

    def _apply_column_width_fractions(self, html_str: str, match: ComponentMatch) -> str:
        """Rewrite column seed widths from measured design fractions (A8, 53 D2).

        Column seeds hardcode equal per-column widths. When the analyzer
        measured an asymmetric split, redistribute the seed's own width total
        (sum of its ghost-``<td>`` widths) by the fractions, on both the MSO
        ghost ``<td width`` and the inline-block div ``max-width`` surfaces.

        Equal-within-tolerance fractions are a no-op so existing equal-column
        baselines stay byte-stable. Any count mismatch between fractions and
        either surface is also a no-op — both surfaces rewrite together or not
        at all, so MSO and non-MSO widths cannot diverge.
        """
        fractions = match.section.column_width_fractions
        if not match.component_slug.startswith("column-layout") or not fractions:
            return html_str

        equal = 1.0 / len(fractions)
        if all(abs(f - equal) <= _COLUMN_FRACTION_TOLERANCE for f in fractions):
            return html_str

        td_matches = list(_COLUMN_TD_WIDTH_RE.finditer(html_str))
        div_matches = list(_COLUMN_DIV_MAXWIDTH_RE.finditer(html_str))
        if len(td_matches) != len(fractions) or len(div_matches) != len(fractions):
            return html_str

        total = sum(int(m.group(2)) for m in td_matches)
        widths = _distribute_widths(total, fractions)

        def _rewrite(pattern: re.Pattern[str], source: str) -> str:
            counter = iter(widths)

            def _sub(m: re.Match[str]) -> str:
                return f"{m.group(1)}{next(counter)}{m.group(3)}"

            return pattern.sub(_sub, source)

        return _rewrite(_COLUMN_DIV_MAXWIDTH_RE, _rewrite(_COLUMN_TD_WIDTH_RE, html_str))

    def _shrink_column_ghost_widths(self, html_str: str, inset_px: int) -> str:
        """Rescale column widths into a content box narrowed by ``inset_px`` (F9).

        Column seeds hardcode per-column pixel widths summing to the full
        600px context; a horizontal inset the renderer applies around them —
        a repeating-group row's cell padding, the section's own side padding
        (on its root cell or the RC-F7 card wrapper) — shrinks the live box below that total,
        so the ``display:inline-block`` divs wrap and every multi-column
        section renders stacked. Shrink the CURRENT ghost total by the inset,
        redistributing by the current widths' own fractions (an A8
        redistribution survives untouched), across all three surfaces
        together: ghost ``<td width``, div ``max-width``, and the ghost
        ``<table width>`` total. A8's all-or-nothing invariant holds — any
        surface-count mismatch no-ops the whole rewrite, so MSO and non-MSO
        widths cannot diverge. Zero/degenerate insets return the input
        byte-identical.
        """
        if inset_px <= 0:
            return html_str
        td_matches = list(_COLUMN_TD_WIDTH_RE.finditer(html_str))
        div_matches = list(_COLUMN_DIV_MAXWIDTH_RE.finditer(html_str))
        ghost_tables = list(_COLUMN_GHOST_TABLE_WIDTH_RE.finditer(html_str))
        if not td_matches or len(td_matches) != len(div_matches) or len(ghost_tables) != 1:
            return html_str
        current = [int(m.group(2)) for m in td_matches]
        total = sum(current)
        target = total - inset_px
        if target < len(current):
            return html_str  # degenerate box — keep the seed widths

        widths = _distribute_widths(target, tuple(w / total for w in current))

        def _rewrite(pattern: re.Pattern[str], source: str) -> str:
            counter = iter(widths)

            def _sub(m: re.Match[str]) -> str:
                return f"{m.group(1)}{next(counter)}{m.group(3)}"

            return pattern.sub(_sub, source)

        result = _rewrite(_COLUMN_DIV_MAXWIDTH_RE, _rewrite(_COLUMN_TD_WIDTH_RE, html_str))
        return _COLUMN_GHOST_TABLE_WIDTH_RE.sub(rf"\g<1>{target}\g<3>", result, count=1)

    def _is_hug_row(self, match: ComponentMatch) -> bool:
        """True when a column-layout section is an auto-layout HUG row (G7, M6).

        Its design columns sum to at most ``_HUG_MAX_FRACTION`` of the section's
        own width, so it renders at content width centered — the F9
        column-width-budget shrink (which fits FULL-width column seeds into a
        narrowed inset box) must NOT apply to it, or it would compress the
        content strip below its design px. A missing column width declines the
        row (the measurement can't be trusted).
        """
        if not match.component_slug.startswith("column-layout"):
            return False
        groups = match.section.column_groups
        width = match.section.width
        if not groups or not width or width <= 0:
            return False
        col_px = [g.width for g in groups if g.width and g.width > 0]
        if len(col_px) != len(groups):
            return False
        return sum(col_px) <= width * _HUG_MAX_FRACTION

    def _apply_hug_column_widths(self, html_str: str, match: ComponentMatch) -> str:
        """Render a hug-content column row at its design widths, centered (G7, M6).

        c7's ``Andy | 0`` user-info strip is 4 x 60px columns in a 440px section;
        the equal-split seed spreads them to 4 x 150px. Pin each ghost
        ``<td>``/div to its design px and set the ghost table total to their sum,
        so the seed's own ``text-align:center`` (non-MSO) / ghost ``align="center"``
        (MSO) centers the content strip. Gated by :meth:`_is_hug_row`, which also
        gates the F9 shrink sites off so the design widths are final. All-or-
        nothing like A8: a surface-count mismatch no-ops the whole rewrite so
        MSO and non-MSO widths never diverge.
        """
        if not self._is_hug_row(match):
            return html_str
        # _is_hug_row guarantees every width is present (the None-filter is a no-op
        # here, but keeps mypy narrowed and avoids a falsy-default anti-pattern).
        col_px = [round(g.width) for g in match.section.column_groups if g.width is not None]

        td_matches = list(_COLUMN_TD_WIDTH_RE.finditer(html_str))
        div_matches = list(_COLUMN_DIV_MAXWIDTH_RE.finditer(html_str))
        ghost_tables = list(_COLUMN_GHOST_TABLE_WIDTH_RE.finditer(html_str))
        if (
            len(td_matches) != len(col_px)
            or len(div_matches) != len(col_px)
            or len(ghost_tables) != 1
        ):
            return html_str

        def _rewrite(pattern: re.Pattern[str], source: str) -> str:
            counter = iter(col_px)

            def _sub(m: re.Match[str]) -> str:
                return f"{m.group(1)}{next(counter)}{m.group(3)}"

            return pattern.sub(_sub, source)

        result = _rewrite(_COLUMN_DIV_MAXWIDTH_RE, _rewrite(_COLUMN_TD_WIDTH_RE, html_str))
        return _COLUMN_GHOST_TABLE_WIDTH_RE.sub(rf"\g<1>{sum(col_px)}\g<3>", result, count=1)

    def _apply_column_dividers(self, html_str: str, match: ComponentMatch) -> str:
        """Emit a hug-row column's captured Figma stroke as a ``border-left`` divider (G7, M6).

        In a compact centered hug row (c7's ``Andy | 0`` user-info strip) a
        per-column stroke reads as a vertical divider between cells — emit it as
        ``border-left`` on that column's content cell (``data-slot="col_N"``,
        1-indexed), NOT a full ``border`` box (which would draw a rectangle). The
        color is hex-validated before it reaches CSS.

        Scoped to hug rows: a full-width column layout's stroke is ambiguous (a
        box border, or a stroke that shouldn't paint a left edge on the first
        column — c9's ``Place | Temperature`` columns carry a #545454 stroke that
        must NOT become a border), and disambiguating needs true per-side
        ``individualStrokeWeights`` — ledgered as phase-53g-g7-per-side-stroke-capture.
        """
        if not self._is_hug_row(match):
            return html_str
        result = html_str
        for idx, group in enumerate(match.section.column_groups, start=1):
            color = group.stroke_color
            if not color or not _HEX_COLOR_RE.match(color):
                continue
            weight = int(group.stroke_weight) if group.stroke_weight else 1
            pattern = re.compile(rf'(<td data-slot="col_{idx}"[^>]*?style=")')
            result = pattern.sub(rf"\g<1>border-left:{weight}px solid {color};", result, count=1)
        return result

    def _rescale_text_slot_h_padding(
        self,
        html_str: str,
        section_width: float | None,
        available_width: int,
    ) -> str:
        """Shrink text-slot h-padding to the design's content width (G2, M9).

        The text-block seed hardcodes 24px horizontal slot padding; stacked
        with a band row's inset that starved c7's 560px-wide banner down to
        504px, so it wrapped. Mirrors the F9 width budget: per-side padding
        clamps to ``max(0, (available - section_width) / 2)`` — shrink-only,
        so narrow cards (budget >> seed) and already-tight seeds are
        byte-identical. Non-px or missing padding shorthands are left alone.
        """
        if not section_width or section_width <= 0:
            return html_str
        budget = max(0.0, float(int(available_width - section_width) // 2))

        def _shrink_style(m: re.Match[str]) -> str:
            style = m.group(2)
            pad_m = _PADDING_SHORTHAND_VALUE_RE.search(style)
            if pad_m is None:
                return m.group(0)
            sides = _expand_padding_shorthand(pad_m.group(1))
            if sides is None:
                return m.group(0)
            top, right, bottom, left = sides
            new_right = min(right, budget)
            new_left = min(left, budget)
            if new_right == right and new_left == left:
                return m.group(0)
            new_value = _format_padding_shorthand(top, new_right, bottom, new_left)
            new_style = style[: pad_m.start(1)] + new_value + style[pad_m.end(1) :]
            return f"{m.group(1)}{new_style}{m.group(3)}"

        return _TEXT_SLOT_HB_STYLE_RE.sub(_shrink_style, html_str)

    def _add_annotations(self, html_str: str, match: ComponentMatch) -> str:
        """Add builder annotations for visual builder sync."""
        result = html_str

        # Add data-section-id on the outermost element
        section_id = f"section_{match.section_idx}"
        # Wrap in a comment-based section marker (preserves MSO conditionals)
        result = f"<!-- section:{section_id} -->\n{result}\n<!-- /section:{section_id} -->"

        # Add data-component-name on the first <table element
        component_name = html.escape(match.section.node_name, quote=True)
        result = re.sub(
            r"(<table\b)",
            rf'\g<1> data-component-name="{component_name}"',
            result,
            count=1,
        )

        return result

    def _extract_dark_mode_classes(self, html_str: str) -> list[str]:
        """Extract dark mode CSS classes from the rendered HTML."""
        classes: set[str] = set()
        # Find all class="..." attributes
        for match in re.finditer(r'class="([^"]*)"', html_str):
            for cls in match.group(1).split():
                if any(
                    cls.endswith(suffix)
                    for suffix in (
                        "-bg",
                        "-text",
                        "-link",
                        "-btn",
                        "-ghost",
                        "-line",
                        "-caption",
                        "-overlay",
                    )
                ):
                    classes.add(cls)
        return sorted(classes)

    def _extract_images(self, html_str: str) -> list[dict[str, str]]:
        """Extract image metadata from rendered HTML."""
        images: list[dict[str, str]] = []
        for match in re.finditer(r"<img\b([^>]*)>", html_str):
            attrs = match.group(1)
            src_match = re.search(r'src="([^"]*)"', attrs)
            alt_match = re.search(r'alt="([^"]*)"', attrs)
            if src_match:
                images.append(
                    {
                        "src": src_match.group(1),
                        "alt": alt_match.group(1) if alt_match else "",
                    }
                )
        return images

    def _fallback_render(self, match: ComponentMatch) -> RenderedSection:
        """Fallback: render section as a plain text-block with raw content."""
        texts = " ".join(t.content for t in match.section.texts)
        escaped = html.escape(texts) if texts else "&nbsp;"

        fallback_html = (
            f"<!--[if mso]>\n"
            f'<table role="presentation" width="{self._container_width}" align="center" '
            f'cellpadding="0" cellspacing="0" border="0"><tr><td>\n'
            f"<![endif]-->\n"
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'border="0" style="background-color:#ffffff;">\n'
            f"  <tr>\n"
            f'    <td style="padding:24px;font-family:Arial,sans-serif;font-size:16px;'
            f'color:#333333;line-height:1.6;">\n'
            f"      {escaped}\n"
            f"    </td>\n"
            f"  </tr>\n"
            f"</table>\n"
            f"<!--[if mso]>\n"
            f"</td></tr></table>\n"
            f"<![endif]-->"
        )

        return RenderedSection(
            html=fallback_html,
            component_slug="text-block",
            section_idx=match.section_idx,
        )
