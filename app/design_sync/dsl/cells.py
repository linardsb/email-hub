"""Inline HTML for DSL leaves: the content of a table cell, and whole cells and rows.

The compiler uses it for buttons (MJML's ``mj-button`` has no Outlook VML) and
the tree builder for FR5 rows (spec ``docs/architecture/dsl-compiler.md`` S2).
Output is table-only and XML-well-formed: the MJML importer parses strictly.
Colours and URLs go through the template path's own validators.
"""

from __future__ import annotations

import dataclasses
import html
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never

from app.design_sync.component_matcher import (
    _ALLOWED_TEXT_ALIGN,  # pyright: ignore[reportPrivateUsage]
    _ALLOWED_TEXT_DECORATION,  # pyright: ignore[reportPrivateUsage]
    _ALLOWED_TEXT_TRANSFORM,  # pyright: ignore[reportPrivateUsage]
    _DEFAULT_BUTTON_FILL,  # pyright: ignore[reportPrivateUsage]
    _button_fill,  # pyright: ignore[reportPrivateUsage]
    _cta_label_typography,  # pyright: ignore[reportPrivateUsage]
    _cta_padding_css,  # pyright: ignore[reportPrivateUsage]
    _cta_radius_css,  # pyright: ignore[reportPrivateUsage]
    _multiline_to_br,  # pyright: ignore[reportPrivateUsage]
    _render_text_runs,  # pyright: ignore[reportPrivateUsage]
    _safe_color,  # pyright: ignore[reportPrivateUsage]
    _safe_url,  # pyright: ignore[reportPrivateUsage]
    _vml_button_spec,  # pyright: ignore[reportPrivateUsage]
)
from app.design_sync.dsl.nodes import (
    ButtonNode,
    DividerNode,
    HorizontalAlign,
    ImageNode,
    Padding,
    Sizing,
    SpacerNode,
    TextNode,
    TextRole,
    VerticalAlign,
)
from app.design_sync.vml_button import render_vml_button

CellLeaf = TextNode | ImageNode | ButtonNode | DividerNode | SpacerNode

_NO_LINE_BOX = "font-size:0;line-height:0;"
_TABLE = '<table role="presentation" cellpadding="0" cellspacing="0" border="0"'


@dataclass(frozen=True)
class Cell:
    """One cell of an FR5 row. ``width`` ``None`` = as wide as its content or the rest."""

    leaves: tuple[CellLeaf, ...]
    valign: VerticalAlign
    width: int | None = None
    nowrap: bool = False


def padding_css(padding: Padding) -> str:
    """``(top, right, bottom, left)`` as a CSS and MJML padding value."""
    return " ".join(f"{side}px" for side in padding)


def text_props(node: TextNode) -> dict[str, str]:
    """CSS typography of a text leaf, for a ``style`` attribute or ``mj-text`` attributes."""
    text = node.text
    heading = node.role is TextRole.HEADING
    size = text.font_size if text.font_size is not None and text.font_size > 0 else 14
    props = {
        "font-family": ", ".join(
            f"'{f}'" if " " in f or f[0].isdigit() else f for f in node.font_stack
        ),
        "font-size": f"{round(size)}px",
        "font-weight": str(text.font_weight) if text.font_weight is not None else "400",
        "color": _safe_color(text.color),
        "line-height": (
            f"{round(text.line_height)}px"
            if text.line_height is not None
            else ("130%" if heading else "150%")
        ),
        "text-align": text.text_align if text.text_align in _ALLOWED_TEXT_ALIGN else "left",
    }
    if text.letter_spacing not in (None, 0.0):
        props["letter-spacing"] = f"{text.letter_spacing:.2f}px"
    if text.text_transform in _ALLOWED_TEXT_TRANSFORM:
        props["text-transform"] = str(text.text_transform)
    if text.text_decoration in _ALLOWED_TEXT_DECORATION:
        props["text-decoration"] = str(text.text_decoration)
    return props


def text_css(node: TextNode) -> str:
    """:func:`text_props` as an inline style for a ``<td>``."""
    decls = "".join(f"{name}:{value};" for name, value in text_props(node).items())
    return f"{decls}mso-line-height-rule:exactly;"


def text_html(node: TextNode) -> str:
    """Escaped text with its style runs, links and line breaks."""
    text = node.text
    color = _safe_color(text.color)
    if text.style_runs:
        inner = _render_text_runs(
            text.to_text_block(), link_fallback=color, collapse_breaks=False, styled=True
        )
    else:
        inner = _multiline_to_br(text.content)
    if text.hyperlink and not any(run.link_url for run in text.style_runs):
        href = html.escape(_safe_url(text.hyperlink), quote=True)
        decoration = "none"
        if text.text_decoration in _ALLOWED_TEXT_DECORATION:
            decoration = str(text.text_decoration)
        return f'<a href="{href}" style="color:{color};text-decoration:{decoration};">{inner}</a>'
    return inner


def button_html(node: ButtonNode, max_width: int) -> str:
    """Anchor and its Outlook VML twin. No design fill means no background colour."""
    btn = node.button.to_button_element()
    fill = _button_fill(btn, _DEFAULT_BUTTON_FILL)
    text_color = _safe_color(btn.text_color, "#ffffff" if fill else "#000000")
    stroke = _safe_color(btn.stroke_color, "") or None
    stroke_px = 0
    if stroke:
        stroke_px = max(1, round(btn.stroke_weight)) if btn.stroke_weight is not None else 1

    pads = (btn.padding_top, btn.padding_right, btn.padding_bottom, btn.padding_left)
    # Figma leaves out a zero side, so a missing side is zero once any side is set.
    padded = any(p is not None for p in pads)
    top, right, bottom, left = (max(0.0, (p if p is not None else 0.0) - stroke_px) for p in pads)
    # Figma draws the stroke inside the box, CSS outside the padding.
    inside = btn
    if padded:
        inside = dataclasses.replace(
            btn, padding_top=top, padding_right=right, padding_bottom=bottom, padding_left=left
        )
    decls = [
        "display:block" if node.sizing is Sizing.FILL else "display:inline-block",
        f"padding:{_cta_padding_css(inside)}",
        f"color:{text_color}",
        "text-align:center",
        "text-decoration:none",
        _cta_label_typography(btn).rstrip(";"),
        _cta_radius_css(btn),
    ]
    if fill:
        decls.append(f"background-color:{fill}")
    if stroke:
        decls.append(f"border:{stroke_px}px solid {stroke}")
    label_height = 0
    if btn.height is not None and padded:
        label_height = round(btn.height - top - bottom) - 2 * stroke_px
    # Without one the label takes the cell's zero line height.
    decls.append(f"line-height:{label_height}px" if label_height > 0 else "line-height:120%")
    if node.sizing is Sizing.FIXED and btn.width is not None:
        content = round(min(btn.width, max_width) - left - right) - 2 * stroke_px
        if content > 0:
            decls.append(f"width:{content}px")
    anchor = (
        f'<a href="{html.escape(_safe_url(btn.url), quote=True)}" '
        f'style="{";".join(decls)};">{_multiline_to_br(btn.text)}</a>'
    )
    vml = _vml_button_spec(
        btn,
        fill=fill,
        text_color=text_color,
        stroke_color=stroke,
        stroke_weight_px=stroke_px or None,
        max_width=max_width,
    )
    button = render_vml_button(vml, anchor)
    # The VML sits in a comment, where XML allows no double hyphen.
    outlook = button[len("<!--[if mso]>") : button.index("<![endif]-->")]
    return button.replace(outlook, outlook.replace("--", "&#45;&#45;"), 1)


def radius_css(node: ImageNode) -> str | None:
    """An image's corner radius as a CSS and MJML value (tl tr br bl)."""
    spec = node.image.corner_radius_spec
    if spec is None:
        return None
    if spec.per_corner is not None:
        return " ".join(f"{round(corner)}px" for corner in spec.per_corner)
    return f"{round(spec.scalar)}px" if spec.scalar is not None else None


def image_html(node: ImageNode) -> str:
    """``<img>`` with an empty ``src`` that ``assets.fill_image_urls`` fills by node id."""
    style = "display:block;border:0;height:auto;"
    width = ""
    if node.image.width is not None:
        px = round(node.image.width)
        width = f' width="{px}"'
        style += f"width:{px}px;max-width:100%;"
    if radius := radius_css(node):
        style += f"border-radius:{radius};"
    img = (
        f'<img src="" data-node-id="{html.escape(node.id, quote=True)}" '
        f'alt="{html.escape(node.alt, quote=True)}"{width} style="{style}" />'
    )
    if node.href is None:
        return img
    return f'<a href="{html.escape(_safe_url(node.href), quote=True)}">{img}</a>'


def _is_spacer_cell(cell: Cell) -> bool:
    return len(cell.leaves) == 1 and isinstance(cell.leaves[0], SpacerNode)


def leaf_td(leaf: CellLeaf, max_width: int, *, attrs: str = "", css: str = "") -> str:
    """A leaf as one ``<td>``: its padding and alignment on the cell, its HTML inside."""
    if isinstance(leaf, SpacerNode):
        style = f"height:{leaf.height}px;{_NO_LINE_BOX}{css}"
        if leaf.background_color:
            style += f"background-color:{_safe_color(leaf.background_color)};"
        return f'<td height="{leaf.height}"{attrs} style="{style}">&#160;</td>'
    if leaf.padding is not None:
        css = f"padding:{padding_css(leaf.padding)};{css}"
    match leaf:
        case TextNode():
            return f'<td{attrs} style="{css}{text_css(leaf)}">{text_html(leaf)}</td>'
        case ImageNode():
            return f'<td{attrs} style="{css}{_NO_LINE_BOX}">{image_html(leaf)}</td>'
        case ButtonNode():
            align = leaf.align.value if leaf.align is not None else "left"
            return (
                f'<td align="{align}"{attrs} style="{css}text-align:{align};{_NO_LINE_BOX}">'
                f"{button_html(leaf, max_width)}</td>"
            )
        case DividerNode():
            rule = f"border-top:{leaf.thickness}px {leaf.style.value} {_safe_color(leaf.color)};"
            return (
                f'<td{attrs} style="{css}{_NO_LINE_BOX}">{_TABLE} width="100%" '
                f'style="border-collapse:collapse;"><tr><td style="{rule}{_NO_LINE_BOX}">'
                "&#160;</td></tr></table></td>"
            )
        case _:
            assert_never(leaf)


def row_html(
    cells: Sequence[Cell],
    *,
    gap: int,
    align: HorizontalAlign | None,
    full_width: bool,
    max_width: int,
    height: int | None = None,
) -> str:
    """One table row holding ``cells`` side by side (FR5), one ``<td>`` per cell and gap."""
    tds: list[str] = []
    for index, cell in enumerate(cells):
        if index and gap:
            tds.append(f'<td width="{gap}" style="width:{gap}px;{_NO_LINE_BOX}">&#160;</td>')
        attrs = f' valign="{cell.valign.value}"'
        css = f"vertical-align:{cell.valign.value};"
        if height is not None and not _is_spacer_cell(cell):
            attrs += f' height="{height}"'
            css += f"height:{height}px;"
        if cell.nowrap:
            css += "white-space:nowrap;"
        if cell.width is not None:
            # A cell's CSS width excludes its padding.
            content = cell.width
            if len(cell.leaves) == 1 and not isinstance(cell.leaves[0], SpacerNode):
                _, right, _, left = cell.leaves[0].padding or (0, 0, 0, 0)
                content = max(1, content - left - right)
            attrs += f' width="{content}"'
            css += f"width:{content}px;"
        if len(cell.leaves) == 1:
            tds.append(leaf_td(cell.leaves[0], max_width, attrs=attrs, css=css))
            continue
        rows = "".join(f"<tr>{leaf_td(leaf, max_width)}</tr>" for leaf in cell.leaves)
        inner = f'{_TABLE} width="100%" style="border-collapse:collapse;">{rows}</table>'
        tds.append(f'<td{attrs} style="{css}">{inner if rows else "&#160;"}</td>')
    table = _TABLE
    if full_width:
        table += ' width="100%"'
    if align is not None and align is not HorizontalAlign.LEFT:
        table += f' align="{align.value}"'
    return f'{table} style="border-collapse:collapse;"><tr>{"".join(tds)}</tr></table>'
