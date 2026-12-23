"""Tests for structure-aware column detection and ColumnGroup preservation."""

from __future__ import annotations

import dataclasses
import re

import pytest

from app.design_sync.converter_service import DesignConverterService
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import (
    ColumnGroup,
    ColumnLayout,
    EmailSection,
    NamingConvention,
    _build_column_groups,
    _detect_column_layout_with_groups,
    _detect_mj_columns,
    _detect_naming_convention,
    _get_section_candidates,
    analyze_layout,
)
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedTokens,
)


def _node(
    name: str,
    *,
    ntype: DesignNodeType = DesignNodeType.FRAME,
    children: list[DesignNode] | None = None,
    width: float | None = 600,
    height: float | None = 200,
    x: float | None = 0,
    y: float | None = 0,
    text_content: str | None = None,
    fill_color: str | None = None,
    font_size: float | None = None,
    layout_mode: str | None = None,
    image_ref: str | None = None,
) -> DesignNode:
    return DesignNode(
        id=f"id-{name}",
        name=name,
        type=ntype,
        children=children or [],
        width=width,
        height=height,
        x=x,
        y=y,
        text_content=text_content,
        fill_color=fill_color,
        font_size=font_size,
        layout_mode=layout_mode,
        image_ref=image_ref,
    )


def _text_node(name: str, text: str, *, font_size: float = 16) -> DesignNode:
    return _node(
        name,
        ntype=DesignNodeType.TEXT,
        text_content=text,
        width=200,
        height=font_size * 1.5,
        font_size=font_size,
    )


def _image_node(name: str, *, width: float = 300, height: float = 200) -> DesignNode:
    return _node(name, ntype=DesignNodeType.IMAGE, width=width, height=height)


def _make_structure(sections: list[DesignNode]) -> DesignFileStructure:
    page = _node("Page 1", ntype=DesignNodeType.PAGE, children=sections, height=None)
    return DesignFileStructure(file_name="test.fig", pages=[page])


def _sized(node: DesignNode, sizing: str) -> DesignNode:
    return dataclasses.replace(node, layout_sizing_horizontal=sizing)


# CE-16: two 280px tiles around a 12px FIXED gutter (sum 572).
_GUTTER_FRACTIONS = (280 / 572, 12 / 572, 280 / 572)


def _gutter_row_structure() -> DesignFileStructure:
    """CE-16 T1 tree: generic HORIZONTAL row [FILL 280 text+image, FIXED 12 empty, FILL 280 text].

    The sibling header keeps the page from unwrapping the row into separate sections.
    """
    header = _node("Header", y=0, height=80, children=[_text_node("header-text", "Header copy")])
    row = _node(
        "Content",
        y=80,
        height=200,
        width=572,
        layout_mode="HORIZONTAL",
        children=[
            _sized(
                _node(
                    "Left",
                    width=280,
                    x=0,
                    children=[
                        _image_node("left-image", width=280, height=150),
                        _text_node("left-text", "Left tile copy"),
                    ],
                ),
                "FILL",
            ),
            _sized(_node("Gutter", width=12, x=280), "FIXED"),
            _sized(
                _node(
                    "Right",
                    width=280,
                    x=292,
                    children=[_text_node("right-text", "Right tile copy")],
                ),
                "FILL",
            ),
        ],
    )
    return _make_structure([header, row])


def _mj_gutter_row_structure() -> DesignFileStructure:
    """CE-16 T2 tree: T1's row mj-named; the middle mj-column holds only an mj-spacer."""
    header = _node(
        "mj-section-header",
        y=0,
        height=80,
        children=[
            _node("mj-column-header", children=[_text_node("mj-text-header", "Header copy")]),
        ],
    )
    row = _node(
        "mj-section-row",
        y=80,
        height=200,
        width=572,
        layout_mode="HORIZONTAL",
        children=[
            _sized(
                _node(
                    "mj-column-left",
                    width=280,
                    x=0,
                    children=[
                        _image_node("mj-image-left", width=280, height=150),
                        _text_node("mj-text-left", "Left tile copy"),
                    ],
                ),
                "FILL",
            ),
            _sized(
                _node(
                    "mj-column-gutter",
                    width=12,
                    x=280,
                    children=[_node("mj-spacer-gutter", width=12, height=20)],
                ),
                "FIXED",
            ),
            _sized(
                _node(
                    "mj-column-right",
                    width=280,
                    x=292,
                    children=[_text_node("mj-text-right", "Right tile copy")],
                ),
                "FILL",
            ),
        ],
    )
    return _make_structure([header, row])


def _assert_gutter_row(section: EmailSection) -> None:
    """The CE-16 gutter row: 3 cells, empty FIXED middle, measured fractions."""
    groups = section.column_groups
    assert [g.sizing_horizontal for g in groups] == ["FILL", "FIXED", "FILL"]
    middle = groups[1]
    assert not (middle.texts or middle.images or middle.buttons)
    assert [g.column_idx for g in groups] == [1, 2, 3]
    assert section.column_layout == ColumnLayout.THREE_COLUMN
    assert section.column_count == 3
    assert section.column_width_fractions == pytest.approx(_GUTTER_FRACTIONS)  # pyright: ignore[reportUnknownMemberType]


# ── MJML Column Detection ──


class TestDetectMjColumns:
    def test_finds_mj_column_children(self) -> None:
        node = _node(
            "mj-section",
            children=[
                _node(
                    "mj-column",
                    children=[
                        _text_node("mj-text", "Column 1 text"),
                        _image_node("mj-image"),
                    ],
                    width=280,
                ),
                _node(
                    "mj-column",
                    children=[
                        _text_node("mj-text", "Column 2 text"),
                    ],
                    width=280,
                ),
            ],
        )
        columns = _detect_mj_columns(node)
        assert len(columns) == 2
        assert columns[0].column_idx == 1
        assert columns[1].column_idx == 2
        assert len(columns[0].texts) == 1
        assert len(columns[0].images) == 1
        assert len(columns[1].texts) == 1
        assert len(columns[1].images) == 0

    def test_unwraps_nested_mj_section(self) -> None:
        node = _node(
            "mj-wrapper",
            children=[
                _node(
                    "mj-section",
                    children=[
                        _node("mj-column", children=[_text_node("t1", "A")], width=200),
                        _node("mj-column", children=[_text_node("t2", "B")], width=200),
                    ],
                ),
            ],
        )
        columns = _detect_mj_columns(node)
        assert len(columns) == 2

    def test_no_mj_columns_returns_empty(self) -> None:
        node = _node("mj-section", children=[_text_node("t1", "Just text")])
        columns = _detect_mj_columns(node)
        assert columns == []


# ── Auto-Layout Column Detection ──


class TestAutoLayoutColumns:
    def test_horizontal_layout_detects_columns(self) -> None:
        node = _node(
            "Section",
            layout_mode="HORIZONTAL",
            children=[
                _node("Col 1", width=280, height=200, x=0, y=0),
                _node("Col 2", width=280, height=200, x=300, y=0),
            ],
        )
        layout, count, groups = _detect_column_layout_with_groups(node)
        assert layout == ColumnLayout.TWO_COLUMN
        assert count == 2
        assert len(groups) == 2

    def test_horizontal_with_single_wide_child_is_single(self) -> None:
        """Only one child total (no narrow children) → single column."""
        node = _node(
            "Section",
            layout_mode="HORIZONTAL",
            children=[
                _node("Col 1", width=280, height=200, x=0, y=0),
            ],
        )
        layout, _count, _groups = _detect_column_layout_with_groups(node)
        assert layout == ColumnLayout.SINGLE


# ── Position-Based Column Detection ──


class TestPositionColumns:
    def test_y_position_grouping(self) -> None:
        node = _node(
            "Section",
            children=[
                _node("Left", x=0, y=100, width=280, height=200),
                _node("Right", x=300, y=100, width=280, height=200),
            ],
        )
        layout, count, groups = _detect_column_layout_with_groups(node)
        assert layout == ColumnLayout.TWO_COLUMN
        assert count == 2
        assert groups[0].node_name == "Left"
        assert groups[1].node_name == "Right"

    def test_three_columns(self) -> None:
        node = _node(
            "Section",
            children=[
                _node("Col A", x=0, y=100, width=180, height=200),
                _node("Col B", x=200, y=100, width=180, height=200),
                _node("Col C", x=400, y=100, width=180, height=200),
            ],
        )
        layout, count, _groups = _detect_column_layout_with_groups(node)
        assert layout == ColumnLayout.THREE_COLUMN
        assert count == 3

    def test_single_child_no_columns(self) -> None:
        node = _node("Section", children=[_node("Only", x=0, y=0, width=600)])
        layout, count, groups = _detect_column_layout_with_groups(node)
        assert layout == ColumnLayout.SINGLE
        assert count == 1
        assert groups == []


# ── ColumnGroup Content Preservation ──


class TestColumnGroupContentPreservation:
    def test_column_groups_preserve_per_column_content(self) -> None:
        """Key test: image in column 1 stays in column 1, not round-robin shuffled."""
        col1 = _node(
            "Col 1",
            width=280,
            height=200,
            x=0,
            y=0,
            children=[
                _image_node("product-img"),
                _text_node("caption", "Product A"),
            ],
        )
        col2 = _node(
            "Col 2",
            width=280,
            height=200,
            x=300,
            y=0,
            children=[
                _text_node("desc", "Description text"),
            ],
        )
        groups = _build_column_groups([col1, col2])

        assert len(groups) == 2
        # Column 1: has image + text
        assert len(groups[0].images) == 1
        assert groups[0].images[0].node_name == "product-img"
        assert len(groups[0].texts) == 1
        assert groups[0].texts[0].content == "Product A"
        # Column 2: only text
        assert len(groups[1].images) == 0
        assert len(groups[1].texts) == 1
        assert groups[1].texts[0].content == "Description text"


class TestColumnGroupSizing:
    def test_groups_carry_source_horizontal_sizing(self) -> None:
        """CE-6: each column keeps its frame's layoutSizingHorizontal for CE-16."""
        cols = [
            dataclasses.replace(
                _node(name, width=180, x=x, children=[_text_node(f"t-{name}", name)]),
                layout_sizing_horizontal=sizing,
            )
            for name, x, sizing in (("A", 0, "FILL"), ("B", 200, "FILL"), ("C", 400, "FIXED"))
        ]
        groups = _build_column_groups(cols)
        assert [g.sizing_horizontal for g in groups] == ["FILL", "FILL", "FIXED"]

    def test_section_carries_source_horizontal_sizing(self) -> None:
        sections = [
            _node("Header", y=0, height=80),
            dataclasses.replace(
                _node("Body", y=80, height=200, children=[_text_node("t", "Body copy")]),
                layout_sizing_horizontal="FILL",
            ),
        ]
        layout = analyze_layout(_make_structure(sections))
        assert layout.sections[1].sizing_horizontal == "FILL"


# ── Gutter Columns (CE-16) ──


def _horizontal_row(columns: list[DesignNode]) -> DesignFileStructure:
    header = _node("Header", y=0, height=80, children=[_text_node("header-text", "Header copy")])
    row = _node("Content", y=80, height=200, layout_mode="HORIZONTAL", children=columns)
    return _make_structure([header, row])


def _row_section(layout_sections: list[EmailSection]) -> EmailSection:
    (section,) = [s for s in layout_sections if s.node_id in ("id-Content", "id-mj-section-row")]
    return section


class TestGutterColumns:
    def test_auto_layout_interior_fixed_gutter_is_kept(self) -> None:
        """CE-16 T1: a FIXED empty column between two tiles is an empty ColumnGroup."""
        structure = _gutter_row_structure()
        page = structure.pages[0]
        assert _detect_naming_convention(_get_section_candidates(page)) != NamingConvention.MJML

        layout = analyze_layout(structure)

        section_ids = {s.node_id for s in layout.sections}
        assert section_ids.isdisjoint({"id-Left", "id-Gutter", "id-Right"})
        _assert_gutter_row(_row_section(layout.sections))

    def test_mj_interior_fixed_spacer_column_is_kept(self) -> None:
        """CE-16 T2: the same row mj-named; the FIXED spacer-only mj-column is a gutter."""
        structure = _mj_gutter_row_structure()
        page = structure.pages[0]
        assert _detect_naming_convention(_get_section_candidates(page)) == NamingConvention.MJML

        layout = analyze_layout(structure)

        _assert_gutter_row(_row_section(layout.sections))

    @pytest.mark.parametrize("position", ["leading", "trailing"])
    def test_edge_fixed_empty_column_is_not_a_gutter(self, position: str) -> None:
        """CE-16 T3a: a FIXED empty column before the first / after the last tile is dropped."""
        tiles = [
            _sized(_node("Left", width=280, children=[_text_node("lt", "Left")]), "FILL"),
            _sized(_node("Right", width=280, children=[_text_node("rt", "Right")]), "FILL"),
        ]
        edge = _sized(_node("Edge", width=12), "FIXED")
        columns = [edge, *tiles] if position == "leading" else [*tiles, edge]

        layout = analyze_layout(_horizontal_row(columns))

        section = _row_section(layout.sections)
        assert [g.node_name for g in section.column_groups] == ["Left", "Right"]
        assert [g.column_idx for g in section.column_groups] == [1, 2]

    def test_gutters_dropped_when_row_exceeds_four_cells(self) -> None:
        """CE-16 T3b: 3 tiles + 2 gutters would be 5 cells, so the gutters are dropped."""
        columns: list[DesignNode] = []
        for idx, name in enumerate(("A", "B", "C")):
            if idx:
                columns.append(_sized(_node(f"Gutter {idx}", width=12), "FIXED"))
            columns.append(
                _sized(_node(name, width=180, children=[_text_node(f"t-{name}", name)]), "FILL")
            )

        layout = analyze_layout(_horizontal_row(columns))

        section = _row_section(layout.sections)
        assert [g.node_name for g in section.column_groups] == ["A", "B", "C"]
        assert [g.column_idx for g in section.column_groups] == [1, 2, 3]

    def test_mj_interior_fill_spacer_column_still_skipped(self) -> None:
        """CE-16 T3c: a non-FIXED spacer-only mj-column is not a gutter."""
        header = _node(
            "mj-section-header",
            y=0,
            height=80,
            children=[
                _node("mj-column-header", children=[_text_node("mj-text-header", "Header")]),
            ],
        )
        row = _node(
            "mj-section-row",
            y=80,
            height=200,
            children=[
                _sized(
                    _node(
                        "mj-column-left",
                        width=280,
                        children=[_text_node("mj-text-left", "Left")],
                    ),
                    "FILL",
                ),
                _sized(
                    _node(
                        "mj-column-spacer",
                        width=12,
                        children=[_node("mj-spacer-mid", width=12, height=20)],
                    ),
                    "FILL",
                ),
                _sized(
                    _node(
                        "mj-column-right",
                        width=280,
                        children=[_text_node("mj-text-right", "Right")],
                    ),
                    "FILL",
                ),
            ],
        )

        layout = analyze_layout(_make_structure([header, row]))

        section = _row_section(layout.sections)
        assert [g.node_name for g in section.column_groups] == [
            "mj-column-left",
            "mj-column-right",
        ]
        assert [g.column_idx for g in section.column_groups] == [1, 2]


_SECTION_RE = re.compile(r"<!-- section:(section_\d+) -->(.*?)<!-- /section:\1 -->", re.DOTALL)
_MSO_BLOCK_RE = re.compile(r"<!--\[if mso\]>(.*?)<!\[endif\]-->", re.DOTALL)
_GHOST_TD_WIDTH_RE = re.compile(r'<td width="(\d+)" valign="top">')


class TestGutterRowRender:
    def test_gutter_row_renders_three_ghost_cells(self) -> None:
        """CE-16 T6: the gutter row renders column-layout-3 with a narrow empty middle.

        No connection_id, so convert_document never reads or writes the section
        cache; output_format "html" keeps the default (non-tree) render path.
        """
        document = EmailDesignDocument.from_legacy(_gutter_row_structure(), ExtractedTokens())
        result = DesignConverterService().convert_document(document)

        (row_html,) = [
            body for _sid, body in _SECTION_RE.findall(result.html) if "Left tile copy" in body
        ]
        widths = [
            int(w)
            for block in _MSO_BLOCK_RE.findall(row_html)
            for w in _GHOST_TD_WIDTH_RE.findall(block)
        ]
        # derived: column-layout-3's ghost total is 3 x 200 = 600 and the row has
        # no padding or card surface, so no inset. _distribute_widths gives
        # int(600*280/572)=293, int(600*12/572)=12, last = 600-305=295.
        assert widths == [293, 12, 295]
        for placeholder in ("Column 1 content", "Column 2 content", "Column 3 content"):
            assert placeholder not in result.html


# ── Full Pipeline Column Groups ──


class TestAnalyzeLayoutColumnGroups:
    def test_mjml_two_column_produces_groups(self) -> None:
        # Multiple sections to prevent wrapper unwrapping
        sections = [
            _node(
                "mj-section",
                y=0,
                height=200,
                children=[
                    _node(
                        "mj-column",
                        width=280,
                        children=[
                            _image_node("img-left"),
                            _text_node("t1", "Left text"),
                        ],
                    ),
                    _node(
                        "mj-column",
                        width=280,
                        children=[
                            _text_node("t2", "Right text"),
                        ],
                    ),
                ],
            ),
            _node(
                "mj-section",
                y=200,
                height=100,
                children=[
                    _node("mj-column", children=[_text_node("t3", "Footer")]),
                ],
            ),
        ]
        structure = _make_structure(sections)
        layout = analyze_layout(structure, naming_convention="mjml")

        assert len(layout.sections) >= 2
        section = layout.sections[0]
        assert section.column_layout == ColumnLayout.TWO_COLUMN
        assert section.column_count == 2
        assert len(section.column_groups) == 2
        assert len(section.column_groups[0].images) == 1
        assert len(section.column_groups[1].images) == 0

    def test_auto_layout_horizontal_produces_groups(self) -> None:
        # Need multiple top-level sections to avoid wrapper unwrapping
        sections = [
            _node("Header", y=0, height=80),
            _node(
                "Content",
                y=80,
                height=200,
                layout_mode="HORIZONTAL",
                children=[
                    _node(
                        "Left",
                        width=280,
                        height=200,
                        children=[
                            _text_node("t1", "A"),
                        ],
                    ),
                    _node(
                        "Right",
                        width=280,
                        height=200,
                        children=[
                            _text_node("t2", "B"),
                        ],
                    ),
                ],
            ),
        ]
        structure = _make_structure(sections)
        layout = analyze_layout(structure)

        # Second section is the horizontal one
        section = layout.sections[1]
        assert section.column_count == 2
        assert len(section.column_groups) == 2


# ── Component Matcher with Column Groups ──


class TestComponentMatcherColumnGroups:
    def test_column_fills_from_groups(self) -> None:
        from app.design_sync.component_matcher import _build_column_fills_from_groups
        from app.design_sync.figma.layout_analyzer import (
            ButtonElement,
            ImagePlaceholder,
            TextBlock,
        )

        groups = [
            ColumnGroup(
                column_idx=1,
                node_id="col1",
                node_name="Col 1",
                texts=[TextBlock(node_id="t1", content="Hello")],
                images=[ImagePlaceholder(node_id="img1", node_name="Logo")],
                buttons=[],
                width=280,
            ),
            ColumnGroup(
                column_idx=2,
                node_id="col2",
                node_name="Col 2",
                texts=[TextBlock(node_id="t2", content="World")],
                images=[],
                buttons=[ButtonElement(node_id="b1", text="Click")],
                width=280,
            ),
        ]
        fills = _build_column_fills_from_groups(groups)
        assert len(fills) == 2
        assert fills[0].slot_id == "col_1"
        assert "img1" in fills[0].value
        assert "Hello" in fills[0].value
        assert fills[1].slot_id == "col_2"
        assert "World" in fills[1].value
        assert "Click" in fills[1].value


# ── Image Ref on Frames ──


class TestImageRefDetection:
    def test_frame_with_image_ref_detected_as_background(self) -> None:
        frame = _node(
            "Hero Banner",
            image_ref="abc123",
            width=600,
            height=400,
            children=[
                _text_node("headline", "Welcome", font_size=36),
            ],
        )
        sections = [frame]
        structure = _make_structure(sections)
        layout = analyze_layout(structure)

        section = layout.sections[0]
        bg_images = [img for img in section.images if img.is_background]
        assert len(bg_images) == 1
        assert bg_images[0].node_name == "Hero Banner"
