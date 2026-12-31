"""Compile the DSL body tree to MJML (spec ``docs/architecture/dsl-compiler.md`` S4).

Pure and deterministic: no network, filesystem, clock or Figma access, and the
same document gives byte-identical MJML. The output is the content of
``<mj-body>``; :func:`app.design_sync.mjml_template_engine.render_shell` adds the
document around it.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import assert_never

from app.core.exceptions import CompilationError
from app.design_sync.assets import fill_image_urls
from app.design_sync.component_matcher import (
    _safe_color,  # pyright: ignore[reportPrivateUsage]
    _safe_url,  # pyright: ignore[reportPrivateUsage]
)
from app.design_sync.dsl.cells import (
    leaf_td,
    padding_css,
    radius_css,
    text_html,
    text_props,
)
from app.design_sync.dsl.nodes import (
    BodyNode,
    ButtonNode,
    ColumnChild,
    ColumnNode,
    ContainerStyle,
    DividerNode,
    DslWarning,
    ImageNode,
    Padding,
    RawNode,
    SectionNode,
    Sizing,
    SpacerNode,
    TextNode,
    WrapperNode,
)
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import EmailSectionType

_NO_IMAGES: Mapping[str, str] = MappingProxyType({})
_NO_PADDING: Padding = (0, 0, 0, 0)
_EMPTY_SRC_RE = re.compile(r'<img src="" data-node-id="([^"]*)"')


@dataclass(frozen=True)
class CompileResult:
    """MJML for ``<mj-body>``; marker ``section_<i>`` wraps ``section_node_ids[i]``."""

    mjml: str
    warnings: tuple[DslWarning, ...]
    section_node_ids: tuple[str, ...]


def compile_tree(
    doc: EmailDesignDocument, *, image_urls: Mapping[str, str] = _NO_IMAGES
) -> CompileResult:
    """Compile ``doc.body``. ``image_urls`` maps an image's node id to its URL.

    Raises ``CompilationError`` when the tree breaks an invariant: column widths
    that do not sum to their section, or a document section that is not on
    exactly one container.
    """
    sections = [s.id for s in doc.sections if s.type != EmailSectionType.PREHEADER.value]
    compiler = _Compiler(sections, image_urls)
    mjml = compiler.body(doc.body, doc.layout.container_width)
    return CompileResult(mjml, tuple(compiler.warnings), tuple(compiler.marked))


class _Compiler:
    def __init__(self, sections: Sequence[str], image_urls: Mapping[str, str]) -> None:
        self._sections = frozenset(sections)
        self._urls = {
            node_id: html.escape(safe, quote=True)
            for node_id, url in image_urls.items()
            if (safe := _safe_url(url)) != "#"
        }
        self._open: str | None = None  # the section whose marker pair is open
        self._widths: set[int] = set()  # of columns that share a row
        self.warnings: list[DslWarning] = []
        self.marked: list[str] = []

    # ── Containers ──────────────────────────────────────────────

    def body(self, nodes: Sequence[BodyNode], width: int) -> str:
        parts: list[str] = []
        for node in nodes:
            match node:
                case WrapperNode():
                    parts.append(self._marked(node, self._wrapper, width))
                case SectionNode():
                    parts.append(self._marked(node, self._section, width))
                case RawNode():
                    parts.append(_raw(self._filled(node.html)))
                case _:
                    assert_never(node)
        if missing := self._sections - set(self.marked):
            raise CompilationError(f"Sections without a container: {sorted(missing)}")
        return "\n".join([*self._column_style(), *parts])

    def _marked[T: (WrapperNode, SectionNode, ColumnNode)](
        self, node: T, emit: Callable[[T, int], str], width: int
    ) -> str:
        """``node``, inside the fidelity gate's marker pair when it carries a section id."""
        if node.id not in self._sections:
            return emit(node, width)
        if self._open is not None or node.id in self.marked:
            raise CompilationError(f"Section {node.id} is repeated or inside {self._open}")
        marker = f"section:section_{len(self.marked)}"
        self.marked.append(node.id)
        self._open = node.id
        inner = emit(node, width)
        self._open = None
        return f"{_raw(f'<!-- {marker} -->')}\n{inner}\n{_raw(f'<!-- /{marker} -->')}"

    def _wrapper(self, node: WrapperNode, width: int) -> str:
        inner = width - _sides(node.style)
        parts = [
            _raw(self._filled(child.html))
            if isinstance(child, RawNode)
            else self._marked(child, self._section, inner)
            for child in node.children
        ]
        return _element("mj-wrapper", self._surface(node), "\n".join(parts))

    def _section(self, node: SectionNode, width: int) -> str:
        inner = width - _sides(node.style)
        columns = [child for child in node.children if isinstance(child, ColumnNode)]
        # A lone column without a width takes the whole section.
        widths = [column.width for column in columns if column.width is not None]
        if len(columns) == 1 and not widths:
            widths = [inner]
        if len(widths) != len(columns) or sum(widths) != inner:
            raise CompilationError(
                f"{len(columns)} columns {widths} of section {node.id} do not sum to {inner}px"
            )
        if len(columns) > 1:
            self._widths.update(widths)
        parts = [
            _raw(self._filled(child.html))
            if isinstance(child, RawNode)
            else self._marked(
                child, self._column, child.width if child.width is not None else inner
            )
            for child in node.children
        ]
        return _element("mj-section", self._surface(node), "\n".join(parts))

    def _column(self, node: ColumnNode, width: int) -> str:
        style = node.style or ContainerStyle()
        self._check_background(node)
        color, radius = _paint(style)
        # Space outside a painted column sits between the paint and the column box.
        inner = "inner-" if color and style.padding else ""
        attrs = {
            "width": f"{width}px",
            "vertical-align": style.vertical_align.value if style.vertical_align else "top",
            f"{inner}background-color": color,
            f"{inner}border-radius": radius,
            "padding": padding_css(style.padding or _NO_PADDING),
        }
        content = width - _sides(style)
        children = "\n".join(self._leaf(child, content) for child in node.children)
        return _element("mj-column", attrs, children)

    def _surface(self, node: WrapperNode | SectionNode) -> dict[str, str | None]:
        style = node.style or ContainerStyle()
        self._check_background(node)
        color, radius = _paint(style)
        return {
            "background-color": color,
            "border-radius": radius,
            "padding": padding_css(style.padding or _NO_PADDING),
            "full-width": "full-width" if style.full_width else None,
        }

    def _check_background(self, node: WrapperNode | SectionNode | ColumnNode) -> None:
        if node.style is not None and node.style.background_image is not None:
            self.warnings.append(DslWarning("dsl.paint_dropped", node.id, "background image"))

    def _column_style(self) -> list[str]:
        """Column widths repeated in the body, for clients that drop the head (kill test 4)."""
        if not self._widths:
            return []
        rules = "".join(
            f".mj-column-px-{w}{{width:{w}px !important;max-width:{w}px;}}"
            for w in sorted(self._widths)
        )
        css = f"@media only screen and (min-width:480px){{{rules}}}"
        return [_raw(f'<style type="text/css">{css}</style>')]

    # ── Leaves ──────────────────────────────────────────────────

    def _leaf(self, node: ColumnChild, width: int) -> str:
        """One column child; ``width`` is the column's content width."""
        padding = _NO_PADDING if isinstance(node, SpacerNode) else node.padding or _NO_PADDING
        match node:
            case TextNode():
                props = text_props(node)
                align = props.pop("text-align")
                attrs = {**props, "align": align, "padding": padding_css(padding)}
                return _element("mj-text", attrs, text_html(node))
            case ImageNode():
                return self._image(node, padding, width)
            case DividerNode():
                return _element(
                    "mj-divider",
                    {
                        "border-width": f"{node.thickness}px",
                        "border-style": node.style.value,
                        "border-color": _safe_color(node.color),
                        "padding": padding_css(padding),
                    },
                )
            case SpacerNode():
                color = _safe_color(node.background_color, "") or None
                return _element(
                    "mj-spacer",
                    {"height": f"{node.height}px", "container-background-color": color},
                )
            case ButtonNode():
                return _raw(f"<tr>{leaf_td(node, width - padding[1] - padding[3])}</tr>")
            case RawNode():
                markup = self._filled(node.html)
                return _raw(f'<tr><td style="padding:{padding_css(padding)};">{markup}</td></tr>')
            case _:
                assert_never(node)

    def _image(self, node: ImageNode, padding: Padding, width: int) -> str:
        src = self._urls.get(node.id)
        if src is None:
            self._unresolved(node.id)
        top, right, bottom, left = padding
        align = px = None
        if node.sizing is not Sizing.FILL and node.image.width is not None:
            px = f"{min(round(node.image.width), width)}px"
            # The width is explicit, so one side places the image and the rest may shrink.
            if abs(left - right) <= 1:
                align, left, right = "center", 0, 0
            elif left < right:
                align, right = "left", 0
            else:
                align, left = "right", 0
        attrs = {
            "src": src or "",
            "alt": html.escape(node.alt, quote=True),
            "href": html.escape(_safe_url(node.href), quote=True) if node.href else None,
            "align": align,
            "width": px,
            "border-radius": radius_css(node),
            "padding": padding_css((top, right, bottom, left)),
        }
        return _element("mj-image", attrs)

    def _filled(self, markup: str) -> str:
        """Raw markup with its image sources set."""
        filled = fill_image_urls(markup, self._urls)
        for node_id in _EMPTY_SRC_RE.findall(filled):
            self._unresolved(html.unescape(node_id))
        return filled

    def _unresolved(self, node_id: str) -> None:
        self.warnings.append(DslWarning("dsl.image_unresolved", node_id, "no URL for this image"))


def _sides(style: ContainerStyle | None) -> int:
    padding = style.padding if style is not None else None
    return padding[1] + padding[3] if padding is not None else 0


def _paint(style: ContainerStyle) -> tuple[str | None, str | None]:
    """Background colour and radius as attribute values; no colour means no visible radius."""
    color = _safe_color(style.background_color, "") or None
    if color is None or style.radius is None:
        return color, None
    corners = (style.radius,) if isinstance(style.radius, int) else style.radius
    return color, " ".join(f"{corner}px" for corner in corners)


def _element(tag: str, attrs: Mapping[str, str | None], content: str = "") -> str:
    """An MJML element. Attributes keep their given order; ``None`` leaves one out."""
    listed = "".join(f' {name}="{value}"' for name, value in attrs.items() if value is not None)
    return f"<{tag}{listed}>{content}</{tag}>" if content else f"<{tag}{listed} />"


def _raw(markup: str) -> str:
    return f"<mj-raw>{markup}</mj-raw>"
