"""Build the DSL body tree from ``DesignNode`` (spec ``docs/architecture/dsl-compiler.md``).

Section boundaries are the analyser's: only ``node_id`` and ``section_type`` are
read from ``EmailSection``. Structure below and above each boundary comes from
the Figma tree, and leaf payloads from the analyser's own extractors, so
"what is a button, image or divider" has one owner.

Every rule keys on Figma structure (node type, auto-layout fields, geometry).
What the tree cannot carry becomes a ``DslWarning``, never a silent loss.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import TypeVar

from app.design_sync.component_matcher import (
    _derive_image_alt,  # pyright: ignore[reportPrivateUsage]
    _safe_color,  # pyright: ignore[reportPrivateUsage]
)
from app.design_sync.dsl.cells import Cell, CellLeaf, row_html
from app.design_sync.dsl.nodes import (
    BodyNode,
    ButtonNode,
    ColumnChild,
    ColumnNode,
    ContainerStyle,
    DividerNode,
    DividerStyle,
    DslWarning,
    HorizontalAlign,
    ImageNode,
    Padding,
    Radius,
    RawNode,
    SectionNode,
    Sizing,
    SpacerNode,
    TextNode,
    TextRole,
    VerticalAlign,
    WrapperNode,
)
from app.design_sync.email_design_document import DocumentButton, DocumentImage, DocumentText
from app.design_sync.figma.layout_analyzer import (
    _BACKDROP_COVERAGE,  # pyright: ignore[reportPrivateUsage]
    ButtonElement,
    ColumnDivider,
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
    _assign_role_hints,  # pyright: ignore[reportPrivateUsage]
    _button_align,  # pyright: ignore[reportPrivateUsage]
    _collect_button_node_ids,  # pyright: ignore[reportPrivateUsage]
    _column_divider_lines,  # pyright: ignore[reportPrivateUsage]
    _extract_buttons,  # pyright: ignore[reportPrivateUsage]
    _extract_images,  # pyright: ignore[reportPrivateUsage]
    _extract_texts,  # pyright: ignore[reportPrivateUsage]
    _find_primary_page,  # pyright: ignore[reportPrivateUsage]
    _get_section_candidates,  # pyright: ignore[reportPrivateUsage]
    _overlapping_children,  # pyright: ignore[reportPrivateUsage]
    resolved_column_widths,
)
from app.design_sync.font_stacks import FontCategory, font_stack
from app.design_sync.protocol import DesignFileStructure, DesignNode, DesignNodeType
from app.design_sync.sanitizers import sanitize_web_tags_for_email

_FRAMES = frozenset(
    {
        DesignNodeType.FRAME,
        DesignNodeType.GROUP,
        DesignNodeType.COMPONENT,
        DesignNodeType.INSTANCE,
    }
)
_VERTICAL_ALIGN = {
    "start": VerticalAlign.TOP,
    "center": VerticalAlign.MIDDLE,
    "end": VerticalAlign.BOTTOM,
}
_MAX_SURFACES = 2  # FR3: a third nested surface has no MJML element to sit on
_WHITE = "#ffffff"
_MAX_NAME = 200  # schema cap on a node name
_NO_PADDING: Padding = (0, 0, 0, 0)
_GENERIC = frozenset(c.value for c in FontCategory)


_Container = TypeVar("_Container", bound=WrapperNode | SectionNode)


@dataclass(frozen=True)
class _Ctx:
    """What a node inherits from the containers around it."""

    width: int  # content width in the email, px
    left: float | None = None  # content box in Figma canvas px; None = no geometry
    right: float | None = None
    path: tuple[DesignNode, ...] = ()  # frames around a leaf, from its column down
    backdrop: str | None = None  # nearest painted ancestor's colour
    depth: int = 0  # painted surfaces around this node
    opacity: float = 1.0


def build_body(
    structure: DesignFileStructure,
    sections: Sequence[EmailSection],
    *,
    container_width: int = 600,
    button_name_hints: list[str] | None = None,
) -> tuple[tuple[BodyNode, ...], tuple[DslWarning, ...]]:
    """The typed layout tree for the analysed ``sections``, and what it could not carry.

    ``structure`` is the normalised tree ``analyze_layout`` read. Preheader
    sections are left out; every other section id lands on one container.
    """
    if not structure.pages:
        return (), ()
    builder = _Builder(sections, button_name_hints)
    body = builder.body(_find_primary_page(structure.pages), container_width)
    return body, tuple(builder.warnings)


class _Builder:
    def __init__(
        self, sections: Sequence[EmailSection], button_name_hints: list[str] | None
    ) -> None:
        preheader = EmailSectionType.PREHEADER
        self._skipped = {s.node_id for s in sections if s.section_type == preheader}
        self._roots = {s.node_id for s in sections if s.section_type != preheader}
        self._hints = button_name_hints
        self.warnings: list[DslWarning] = []
        self._buttons: dict[str, ButtonElement] = {}
        self._images: dict[str, ImagePlaceholder] = {}  # keyed by the node the export renders
        self._texts: dict[str, TextBlock] = {}
        self._dividers: dict[str, ColumnDivider] = {}
        self._kid_cache: dict[str, list[DesignNode]] = {}

    def _warn(self, code: str, node: DesignNode, detail: str) -> None:
        self.warnings.append(DslWarning(code, node.id, detail))

    # ── Reading the Figma tree ──────────────────────────────────

    def _index(self, node: DesignNode) -> None:
        """Record the analyser's leaf payloads for ``node`` and every section root below it.

        Roots are read again on their own because text roles are relative to the section.
        """
        buttons = _extract_buttons(node, extra_hints=self._hints)
        button_ids = _collect_button_node_ids(buttons)
        self._buttons.update({b.node_id: b for b in buttons})
        for image in _extract_images(node, exclude_node_ids=button_ids):
            self._images[image.export_node_id or image.node_id] = image
        texts = _extract_texts(node, exclude_node_ids=button_ids)
        self._texts.update({t.node_id: t for t in _assign_role_hints(texts, node.id)})
        self._dividers.update({d.node_id: d for d in _column_divider_lines(node)})
        for root in _descendants(node):
            if root.id in self._roots:
                self._index(root)

    def _is_leaf(self, node: DesignNode) -> bool:
        image = self._images.get(node.id)
        if image is not None and image.is_background and node.children:
            return False  # a container over a background image
        return (
            image is not None
            or node.id in self._buttons
            or node.id in self._texts
            or node.id in self._dividers
        )

    def _kids(self, node: DesignNode) -> list[DesignNode]:
        """Visible children along the frame's axis, without overlapping layers (FR6)."""
        if node.id not in self._kid_cache:
            self._kid_cache[node.id] = self._read_kids(node)
        return self._kid_cache[node.id]

    def _read_kids(self, node: DesignNode) -> list[DesignNode]:
        kids = [k for k in node.children if k.visible and k.id not in self._skipped]
        lifted = {k.id: "absolutely positioned" for k in kids if k.layout_positioning == "ABSOLUTE"}
        in_flow = [k for k in kids if k.id not in lifted]
        while pair := _overlapping_children(dataclasses.replace(node, children=in_flow)):
            lifted[pair[1]] = f"overlaps {pair[0]}"
            in_flow = [k for k in in_flow if k.id != pair[1]]
        for kid in kids:
            if kid.id in lifted:
                self._warn("dsl.overlap", kid, lifted[kid.id])
        # A section the analyser marked is never lost: it takes a place in the flow.
        kids = [k for k in kids if k.id not in lifted or self._holds_root(k)]
        if node.layout_mode is None and len(kids) > 1:
            for kid in kids:
                if _area(kid) >= _BACKDROP_COVERAGE * _area(node) > 0:
                    self._warn("dsl.overlap", kid, "layers over it follow it instead")
        placed = [(p, k) for k in kids if (p := k.x if _is_row(node) else k.y) is not None]
        if len(placed) != len(kids):
            return kids
        return [kid for _, kid in sorted(placed, key=lambda pair: pair[0])]

    def _holds_root(self, node: DesignNode) -> bool:
        return node.id in self._roots or any(d.id in self._roots for d in _descendants(node))

    # ── Values (spec S3) ────────────────────────────────────────

    def _color(self, color: str | None, node: DesignNode, ctx: _Ctx) -> str | None:
        """Lowercase ``#rrggbb``, blended against the nearest paint in a translucent container.

        The Figma parser has already blended ``node``'s own opacity into its colours.
        """
        solid = _hex(color)
        if solid is None or ctx.opacity >= 1.0:
            return solid
        self._warn("dsl.alpha_blended", node, f"{solid} at {ctx.opacity:.2f}")
        return _blend(solid, ctx.backdrop or _WHITE, ctx.opacity)

    def _paint(self, node: DesignNode, ctx: _Ctx) -> tuple[str | None, Radius | None, _Ctx]:
        """A frame's fill, its radius, and the context inside it (FR3)."""
        fill = self._color(node.fill_color, node, ctx)
        inside = dataclasses.replace(ctx, opacity=ctx.opacity * node.opacity)
        if node.image_ref is not None:
            self._warn("dsl.paint_dropped", node, "background image")
        if node.stroke_color is not None or (fill is not None and fill != ctx.backdrop):
            if ctx.depth >= _MAX_SURFACES:
                self._warn("dsl.surface_depth_exceeded", node, f"surface {ctx.depth + 1}")
                return None, None, inside
            inside = dataclasses.replace(inside, depth=ctx.depth + 1)
            if node.stroke_color is not None:
                self._warn("dsl.paint_dropped", node, f"stroke {node.stroke_color}")
        if fill is None:
            return None, None, inside
        return fill, _radius(node), dataclasses.replace(inside, backdrop=fill)

    # ── Containers ──────────────────────────────────────────────

    def body(self, page: DesignNode, container_width: int) -> tuple[BodyNode, ...]:
        bands = [b for b in _get_section_candidates(page) if b.visible]
        bands.sort(key=lambda band: band.y if band.y is not None else 0.0)  # as the analyser does
        root = next((f for f in page.children if any(c in bands for c in f.children)), None)
        ctx = _Ctx(container_width)
        if root is not None:
            left, right = _content_box(root)
            paint = _hex(root.fill_color)
            ctx = _Ctx(container_width, left, right, backdrop=paint, opacity=root.opacity)
        nodes: list[BodyNode] = []
        for band in bands:
            if band.id in self._skipped:
                continue
            self._index(band)
            node = self._band(band, ctx)
            if nodes and root is not None:
                node = self._after_gap(node, root.item_spacing, band)
            nodes.append(node)
        return tuple(nodes)

    def _band(self, node: DesignNode, ctx: _Ctx) -> WrapperNode | SectionNode:
        """A VERTICAL frame is a wrapper of sections; anything else is one section."""
        if self._is_leaf(node) or _is_row(node) or not self._kids(node):
            return self._section(node, ctx)
        style, inner = self._container(node, ctx)
        return WrapperNode(node.id, _name(node), self._sections_in(node, inner), style)

    def _sections_in(self, node: DesignNode, ctx: _Ctx) -> tuple[SectionNode, ...]:
        """A band's children as sections, with its item spacing between them."""
        sections: list[SectionNode] = []
        for kid in self._kids(node):
            built = self._sections_of(kid, ctx)
            if sections and built:
                built[0] = self._after_gap(built[0], node.item_spacing, kid)
            sections.extend(built)
        return tuple(sections)

    def _sections_of(self, node: DesignNode, ctx: _Ctx) -> list[SectionNode]:
        """One section, or several when section roots sit inside a nested band (FR4)."""
        if self._is_leaf(node) or _is_row(node) or not self._kids(node):
            return [self._section(node, ctx)]
        self._warn("dsl.wrapper_merged", node, "band inside a band")
        if not any(d.id in self._roots for d in _descendants(node)):
            return [self._section(node, ctx)]
        style, inner = self._container(node, ctx)
        sections = list(self._sections_in(node, inner))
        top, right, bottom, left = style.padding or _NO_PADDING
        if style.radius is not None:
            self._warn("dsl.paint_dropped", node, "corner radius of a merged band")
        for i, section in enumerate(sections):
            pads = (top if i == 0 else 0, right, bottom if i == len(sections) - 1 else 0, left)
            own = section.style or ContainerStyle()
            if own.background_color is not None and any(pads):
                self._warn("dsl.surface_widened", node, f"{section.id} paints the band's padding")
            paint = own.background_color or style.background_color
            own = dataclasses.replace(own, background_color=paint, padding=_add(own.padding, pads))
            sections[i] = dataclasses.replace(section, style=own)
        return sections

    def _section(self, node: DesignNode, ctx: _Ctx) -> SectionNode:
        """A HORIZONTAL frame's children are columns; anything else gets one column (FR1)."""
        if self._is_leaf(node) or node.type not in _FRAMES:
            self._warn("dsl.implicit_column", node, "leaf without a section")
            section_id = node.id if node.id in self._roots else f"{node.id}/section"
            leaves = _finished(self._content(node, ctx))
            column = ColumnNode(f"{node.id}/column", _name(node), leaves, width=ctx.width)
            return SectionNode(section_id, _name(node), (column,))
        style, inner = self._container(node, ctx)
        if _is_row(node) and self._kids(node):
            columns, slack = self._columns(node, inner)
            style = dataclasses.replace(style, padding=_add(style.padding, slack))
            return SectionNode(node.id, _name(node), columns, style)
        self._warn("dsl.implicit_column", node, "content without a column")
        # The section already carries the frame's padding.
        top, _, bottom, _ = _frame_padding(node)
        height = node.height - top - bottom if node.height is not None else None
        frame = dataclasses.replace(node, padding_top=None, padding_bottom=None, height=height)
        leaves = _finished(self._stack(frame, inner))
        column = ColumnNode(f"{node.id}/column", _name(node), leaves, width=inner.width)
        return SectionNode(node.id, _name(node), (column,), style)

    def _container(self, node: DesignNode, ctx: _Ctx) -> tuple[ContainerStyle, _Ctx]:
        """A wrapper's or section's style, and the context inside its padding."""
        paint, radius, inner = self._paint(node, ctx)
        left, right = _insets(node, ctx) if _sizing(node) is not Sizing.FILL else (0, 0)
        if paint is not None and (left or right):
            self._warn("dsl.surface_widened", node, f"insets {left}px and {right}px are painted")
        top, pad_right, bottom, pad_left = _frame_padding(node)
        if left + right + pad_left + pad_right >= ctx.width:
            self._warn("dsl.columns_scaled", node, f"side space wider than {ctx.width}px dropped")
            left = right = pad_left = pad_right = 0
        padding = _add(None, (top, right + pad_right, bottom, left + pad_left))
        box_left, box_right = _content_box(node)
        inner = dataclasses.replace(
            inner,
            width=ctx.width - left - right - pad_left - pad_right,
            left=box_left,
            right=box_right,
            path=(node,),
        )
        style = ContainerStyle(
            background_color=paint, radius=radius, padding=padding, sizing=_sizing(node)
        )
        return style, inner

    def _after_gap(self, node: _Container, spacing: float | None, figma: DesignNode) -> _Container:
        """``node`` with its parent's item spacing on top."""
        gap = _px(spacing)
        if gap == 0:
            return node
        style = node.style or ContainerStyle()
        if style.background_color is not None:
            self._warn("dsl.gap_on_surface", figma, f"{gap}px item spacing is painted")
        style = dataclasses.replace(style, padding=_add(style.padding, (gap, 0, 0, 0)))
        return dataclasses.replace(node, style=style)

    # ── Columns ─────────────────────────────────────────────────

    def _columns(self, node: DesignNode, ctx: _Ctx) -> tuple[tuple[ColumnNode, ...], Padding]:
        """One column per child, and the row's unused width as section side padding."""
        kids = self._kids(node)
        spaces = len(kids) - 1
        sizings = [k.layout_sizing_horizontal for k in kids]
        measured = [k.width if k.width is not None else ctx.width / len(kids) for k in kids]
        resolved = resolved_column_widths(measured, sizings)
        fills = [i for i, sizing in enumerate(sizings) if sizing == "FILL"]
        if fills:
            gap, before, after = _px(node.item_spacing), 0, 0
        else:
            used = sum(round(w) for w in resolved)
            gap, before, after = _spread(node, ctx.width - used, spaces)
        room = ctx.width - before - after - gap * spaces
        widths = self._integer_widths(node, resolved, fills, room)
        columns: list[ColumnNode] = []
        for i, (kid, width) in enumerate(zip(kids, widths, strict=True)):
            # MJML columns have no gap, so each neighbour carries half of it.
            left = gap - gap // 2 if i else 0
            right = gap // 2 if i < spaces else 0
            columns.append(self._column(kid, width, (0, right, 0, left), node, ctx))
        return tuple(columns), (0, after, 0, before)

    def _integer_widths(
        self, node: DesignNode, resolved: list[float], fills: list[int], room: int
    ) -> list[int]:
        """Integer widths summing to ``room``: the last FILL column, else the last, takes the rest."""
        widths = [round(w) for w in resolved]
        if fills:
            share = (room - sum(w for i, w in enumerate(widths) if i not in fills)) // len(fills)
            if share > 0:
                widths = [share if i in fills else w for i, w in enumerate(widths)]
                widths[fills[-1]] += room - sum(widths)
                return widths
        if sum(widths) - room > len(widths):
            self._warn("dsl.columns_scaled", node, f"{sum(widths)}px of columns in {room}px")
        if sum(widths) != room:
            total = sum(resolved)
            widths = [max(1, int(w * room / total)) for w in resolved]
            widths[-1] += room - sum(widths)
        return widths

    def _column(
        self, node: DesignNode, width: int, gap: Padding, row: DesignNode, ctx: _Ctx
    ) -> ColumnNode:
        """A column of leaves, ``width`` px wide plus its share of the row's gaps.

        The style's padding is only the gap outside the frame. The frame's own
        padding moves onto the leaves, inside any paint.
        """
        left, right = _box(node)
        if self._is_leaf(node) or node.type not in _FRAMES:
            self._warn("dsl.implicit_column", node, "leaf without a column")
            column_id = node.id if node.id in self._roots else f"{node.id}/column"
            paint, radius = None, None
            inner = dataclasses.replace(ctx, width=width, left=left, right=right, path=())
            leaves = self._content(node, inner)
        else:
            column_id = node.id
            paint, radius, inner = self._paint(node, ctx)
            inner = dataclasses.replace(inner, width=width, left=left, right=right, path=())
            leaves = [
                dataclasses.replace(leaf, id=f"{node.id}/row") if leaf.id == node.id else leaf
                for leaf in self._stack(node, inner)
            ]
        style = ContainerStyle(
            background_color=paint,
            radius=radius,
            padding=_add(None, gap),
            vertical_align=_VERTICAL_ALIGN.get(row.counter_axis_align or "", VerticalAlign.TOP),
            sizing=_sizing(node),
        )
        return ColumnNode(
            column_id, _name(node), _finished(leaves), style, width=width + gap[1] + gap[3]
        )

    # ── Column content ──────────────────────────────────────────

    def _content(self, node: DesignNode, ctx: _Ctx) -> list[ColumnChild]:
        """``node`` as column children: a leaf, a table row, or a hoisted frame (FR2, FR5)."""
        leaf = self._leaf(node, ctx) if self._is_leaf(node) else None
        if leaf is not None:
            return [leaf]
        if node.type not in _FRAMES:
            self._warn("dsl.node_dropped", node, f"{node.type.value} has no leaf in the tree")
            return []
        paint, _, inner = self._paint(node, ctx)
        kids = self._kids(node)
        if not kids:
            height = _px(node.height)
            return [SpacerNode(node.id, _name(node), height, paint)] if height else []
        if not (_is_row(node) and len(kids) > 1):
            self._warn("dsl.frame_hoisted", node, "children moved into the column")
        if paint is not None and paint != ctx.backdrop:
            self._warn("dsl.paint_dropped", node, f"fill {paint}")
        return self._stack(node, dataclasses.replace(ctx, opacity=inner.opacity))

    def _stack(self, node: DesignNode, ctx: _Ctx) -> list[ColumnChild]:
        """A frame's children in order, with its item spacing and vertical padding on them."""
        kids = self._kids(node)
        ctx = dataclasses.replace(ctx, path=(*ctx.path, node))
        if not kids:
            height = _px(node.height)
            return [SpacerNode(node.id, _name(node), height)] if height else []
        row = self._row(node, kids, ctx) if _is_row(node) and len(kids) > 1 else None
        items: list[ColumnChild] = [row] if row is not None else []
        if row is None:
            if _is_row(node) and len(kids) > 1:
                self._warn("dsl.row_in_column_stacked", node, "a cell nests another row")
                ctx = dataclasses.replace(ctx, left=None, right=None)  # x no longer applies
            for kid in kids:
                built = self._content(kid, ctx)
                if items and built:
                    built[0] = _pad(built[0], _px(node.item_spacing), 0)
                items.extend(built)
        if items:
            top, _, bottom, _ = _frame_padding(node)
            items[0] = _pad(items[0], top, 0)
            items[-1] = _pad(items[-1], 0, bottom)
        return items

    def _row(self, node: DesignNode, kids: list[DesignNode], ctx: _Ctx) -> RawNode | None:
        """FR5: the frame as one table row, or ``None`` when a cell nests another row."""
        before = len(self.warnings)
        cells: list[Cell] = []
        for kid in kids:
            left, right = _box(kid)
            width = _px(kid.width) or ctx.width
            inner = dataclasses.replace(ctx, width=width, left=left, right=right)
            leaves: list[CellLeaf] = []
            for leaf in _finished(self._content(kid, inner)):
                if isinstance(leaf, RawNode):
                    # The children are read again, except for their cached overlap check.
                    self.warnings[before:] = [
                        w for w in self.warnings[before:] if w.code == "dsl.overlap"
                    ]
                    return None
                leaves.append(leaf)
            valign = node.counter_axis_align
            if kid.layout_sizing_vertical == "FILL" and not _is_row(kid):
                valign = kid.primary_axis_align
            cells.append(
                Cell(
                    tuple(leaves),
                    _VERTICAL_ALIGN.get(valign or "", VerticalAlign.TOP),
                    width=width if _sizing(kid) in (None, Sizing.FIXED) else None,
                    nowrap=_sizing(kid) is Sizing.HUG,
                )
            )
        self._warn("dsl.row_in_column_raw", node, f"{len(cells)} cells")
        fills = any(_sizing(kid) is Sizing.FILL for kid in kids)
        top, pad_right, bottom, pad_left = _frame_padding(node)
        gap = _px(node.item_spacing)
        if not fills and node.width is not None:
            used = pad_left + pad_right + sum(_px(k.width) for k in kids)
            gap, _, _ = _spread(node, _px(node.width) - used, len(kids) - 1)
        align = None if fills else _button_align(kids[0], ctx.path)
        # The row is placed as one box around its children.
        first, last = _box(kids[0])[0], _box(kids[-1])[1]
        left_inset, right_inset = _sided(_edges(first, last, ctx), align)
        height = None
        if node.layout_sizing_vertical == "FIXED" and node.height is not None:
            height = max(1, _px(node.height) - top - bottom)
        markup = row_html(
            cells,
            gap=gap,
            align=HorizontalAlign(align) if align else None,
            full_width=fills,
            max_width=max(1, ctx.width - left_inset - right_inset),
            height=height,
        )
        return RawNode(
            node.id,
            _name(node),
            sanitize_web_tags_for_email(markup),
            "dsl.row_in_column_raw",
            padding=_add(None, (0, right_inset, 0, left_inset)),
        )

    # ── Leaves ──────────────────────────────────────────────────

    def _leaf(self, node: DesignNode, ctx: _Ctx) -> CellLeaf | None:
        if node.id in self._buttons:
            return self._button(node, self._buttons[node.id], ctx)
        if node.id in self._images:
            return self._image(node, self._images[node.id], ctx)
        if node.id in self._texts:
            return self._text(node, self._texts[node.id], ctx)
        return self._divider(node, self._dividers[node.id], ctx)

    def _placed(self, node: DesignNode, ctx: _Ctx) -> tuple[str | None, Padding | None]:
        """A leaf's alignment and side padding. Only a HUG leaf has an alignment."""
        align = None
        if _sizing(node) is Sizing.HUG:
            align = _button_align(node, ctx.path)
        left, right = _sided(_insets(node, ctx), align)
        return align, _add(None, (0, right, 0, left))

    def _text(self, node: DesignNode, block: TextBlock, ctx: _Ctx) -> TextNode:
        align, padding = self._placed(node, ctx)
        text = DocumentText.from_text_block(block)
        runs = tuple(
            dataclasses.replace(run, color_hex=self._color(run.color_hex, node, ctx))
            for run in text.style_runs
        )
        stack = tuple(n.strip("'") for n in font_stack(text.font_family or "Arial").split(", "))
        if stack[-1] not in _GENERIC:
            stack = (*stack, FontCategory.SANS.value)
        return TextNode(
            node.id,
            _name(node),
            text=dataclasses.replace(
                text,
                color=self._color(text.color, node, ctx),
                text_align=align or text.text_align,
                style_runs=runs,
            ),
            role=TextRole(text.role_hint or TextRole.BODY),
            font_stack=stack,
            padding=padding,
        )

    def _image(self, node: DesignNode, image: ImagePlaceholder, ctx: _Ctx) -> ImageNode:
        """``node`` is the exported node, which may be a frame around the displayed image."""
        fill = _sizing(node) is Sizing.FILL
        left, right = _insets(node, ctx)
        if ctx.opacity * node.opacity < 1.0:
            self._warn("dsl.paint_dropped", node, "image opacity")
        if image.stroke_color is not None:
            self._warn("dsl.paint_dropped", node, f"image stroke {image.stroke_color}")
        return ImageNode(
            image.node_id,
            image.node_name[:_MAX_NAME],
            image=DocumentImage.from_image_placeholder(image),
            alt=_derive_image_alt(image),
            href=node.hyperlink,
            sizing=Sizing.FILL if fill else Sizing.FIXED,
            padding=_add(None, (0, right, 0, left)),
        )

    def _button(self, node: DesignNode, button: ButtonElement, ctx: _Ctx) -> ButtonNode:
        if button.icon_node_id is not None:
            self._warn("dsl.button_icon_dropped", node, f"icon {button.icon_node_id}")
        sizing = _sizing(node)
        align = button.align if sizing is not Sizing.FILL else None
        left, right = _sided(_insets(node, ctx), align)
        inside = dataclasses.replace(ctx, opacity=ctx.opacity * node.opacity)  # around the label
        payload = dataclasses.replace(
            button,
            fill_color=self._color(button.fill_color, node, ctx),
            text_color=self._color(button.text_color, node, inside),
            stroke_color=self._color(button.stroke_color, node, ctx),
        )
        return ButtonNode(
            node.id,
            _name(node),
            button=DocumentButton.from_button_element(payload),
            align=HorizontalAlign(align) if align else None,
            sizing=sizing,
            padding=_add(None, (0, right, 0, left)),
        )

    def _divider(self, node: DesignNode, line: ColumnDivider, ctx: _Ctx) -> DividerNode | None:
        color = self._color(line.stroke_color, node, ctx)
        if color is None or (node.width is not None and node.width <= 1.0):
            return None  # no colour to draw, or a vertical line
        thickness = max(1, _px(line.stroke_weight))
        left, right = _insets(node, ctx) if _sizing(node) is not Sizing.FILL else (0, 0)
        return DividerNode(
            node.id,
            _name(node),
            thickness=thickness,
            color=color,
            style=DividerStyle.SOLID,
            # A Figma line has no height and is drawn above its y, inside the space there.
            padding=(-thickness, right, 0, left),
        )


# ── Geometry and values ─────────────────────────────────────────


def _is_row(node: DesignNode) -> bool:
    return node.layout_mode == "HORIZONTAL"


def _name(node: DesignNode) -> str:
    return node.name[:_MAX_NAME]


def _sizing(node: DesignNode) -> Sizing | None:
    value = node.layout_sizing_horizontal
    return Sizing(value) if value is not None and value in Sizing else None


def _descendants(node: DesignNode) -> Iterator[DesignNode]:
    for child in node.children:
        yield child
        yield from _descendants(child)


def _px(value: float | None) -> int:
    return max(0, round(value)) if value is not None else 0


def _frame_padding(node: DesignNode) -> Padding:
    return (
        _px(node.padding_top),
        _px(node.padding_right),
        _px(node.padding_bottom),
        _px(node.padding_left),
    )


def _add(padding: Padding | None, extra: Padding) -> Padding | None:
    """The sum of two paddings, or ``None`` when it is zero on every side."""
    own = padding or _NO_PADDING
    total = (own[0] + extra[0], own[1] + extra[1], own[2] + extra[2], own[3] + extra[3])
    return total if any(total) else None


def _pad(item: ColumnChild, top: int, bottom: int) -> ColumnChild:
    """A column child with more space above and below it; a spacer grows instead."""
    if isinstance(item, SpacerNode):
        return dataclasses.replace(item, height=item.height + top + bottom)
    return dataclasses.replace(item, padding=_add(item.padding, (top, 0, bottom, 0)))


def _finished(items: Sequence[ColumnChild]) -> tuple[ColumnChild, ...]:
    """Column children with a line's missing space above taken from the space below it."""
    done: list[ColumnChild] = []
    owed = 0  # px of the last line that found no space above or below it yet
    for item in items:
        top, _, bottom, _ = _NO_PADDING
        if not isinstance(item, SpacerNode) and item.padding is not None:
            top, _, bottom, _ = item.padding
        if taken := min(owed, max(0, top)):
            item = _pad(item, -taken, 0)
        owed = 0
        if top < 0:
            below = min(-top, bottom)
            item = _pad(item, -top, -below)
            owed = -top - below
        done.append(item)
    return tuple(done)


def _area(node: DesignNode) -> float:
    if node.width is None or node.height is None:
        return 0.0
    return node.width * node.height


def _box(node: DesignNode) -> tuple[float | None, float | None]:
    """Left and right edge in Figma canvas px."""
    if node.x is None or node.width is None:
        return None, None
    return node.x, node.x + node.width


def _content_box(node: DesignNode) -> tuple[float | None, float | None]:
    """:func:`_box` without the frame's side padding."""
    left, right = _box(node)
    _, pad_right, _, pad_left = _frame_padding(node)
    if left is None or right is None:
        return None, None
    return left + pad_left, right - pad_right


def _edges(left: float | None, right: float | None, ctx: _Ctx) -> tuple[int, int]:
    """Space between a box and its container's content box, left and right."""
    if left is None or right is None or ctx.left is None or ctx.right is None:
        return 0, 0
    return _px(left - ctx.left), _px(ctx.right - right)


def _insets(node: DesignNode, ctx: _Ctx) -> tuple[int, int]:
    return _edges(*_box(node), ctx)


def _sided(insets: tuple[int, int], align: str | None) -> tuple[int, int]:
    """An aligned box keeps only the inset on its own side, so it may grow on the other."""
    if align is None:
        return insets
    return (insets[0] if align == "left" else 0, insets[1] if align == "right" else 0)


def _spread(node: DesignNode, free: int, spaces: int) -> tuple[int, int, int]:
    """Gap, leading and trailing space of a row with ``free`` px beside its items."""
    gap = _px(node.item_spacing)
    slack = free - gap * spaces
    if slack <= 0:
        return gap, 0, 0
    if node.primary_axis_align == "space-between" and spaces:
        return gap + slack // spaces, 0, slack % spaces
    if node.primary_axis_align == "center":
        return gap, slack // 2, slack - slack // 2
    if node.primary_axis_align == "end":
        return gap, slack, 0
    return gap, 0, slack


def _radius(node: DesignNode) -> Radius | None:
    if node.corner_radii is not None and len(node.corner_radii) == 4:
        tl, tr, br, bl = (_px(corner) for corner in node.corner_radii)
        return (tl, tr, br, bl) if any((tl, tr, br, bl)) else None
    return _px(node.corner_radius) or None


def _hex(color: str | None) -> str | None:
    """Lowercase six-digit hex, or ``None`` for anything else."""
    valid = _safe_color(color, "").lower()
    if len(valid) == 4:
        return "#" + "".join(c * 2 for c in valid[1:])
    return valid or None


def _blend(color: str, backdrop: str, opacity: float) -> str:
    def mix(start: int) -> int:
        over, under = int(color[start : start + 2], 16), int(backdrop[start : start + 2], 16)
        return round(over * opacity + under * (1 - opacity))

    return f"#{mix(1):02x}{mix(3):02x}{mix(5):02x}"
