"""Tests for layout analyzer and brief generator — pure unit tests, no DB/IO."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.design_sync.brief_generator import generate_brief
from app.design_sync.diagnose.report import load_structure_from_json
from app.design_sync.figma.layout_analyzer import (
    ButtonElement,
    ColumnGroup,
    ColumnLayout,
    DesignLayoutDescription,
    EmailSection,
    EmailSectionType,
    TextBlock,
    _calculate_spacing,
    _classify_by_name,
    _detect_content_hierarchy,
    _has_large_image_child,
    _walk_for_buttons,
    analyze_layout,
    compute_column_width_fractions,
)
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedColor,
    ExtractedSpacing,
    ExtractedTokens,
    ExtractedTypography,
)

# ── Fixtures ──


def make_email_structure() -> DesignFileStructure:
    """Create a realistic email design structure for testing."""
    return DesignFileStructure(
        file_name="Campaign Email",
        pages=[
            DesignNode(
                id="page1",
                name="Email",
                type=DesignNodeType.PAGE,
                children=[
                    DesignNode(
                        id="f1",
                        name="Header",
                        type=DesignNodeType.FRAME,
                        x=0,
                        y=0,
                        width=600,
                        height=80,
                        children=[
                            DesignNode(
                                id="img0",
                                name="Logo",
                                type=DesignNodeType.IMAGE,
                                x=20,
                                y=20,
                                width=120,
                                height=40,
                            ),
                        ],
                    ),
                    DesignNode(
                        id="f2",
                        name="Hero",
                        type=DesignNodeType.FRAME,
                        x=0,
                        y=80,
                        width=600,
                        height=300,
                        children=[
                            DesignNode(
                                id="img1",
                                name="hero-image",
                                type=DesignNodeType.IMAGE,
                                x=0,
                                y=80,
                                width=600,
                                height=200,
                            ),
                            DesignNode(
                                id="t2",
                                name="headline",
                                type=DesignNodeType.TEXT,
                                x=20,
                                y=290,
                                width=560,
                                height=40,
                                text_content="Summer Sale is Here!",
                            ),
                            DesignNode(
                                id="t3",
                                name="subhead",
                                type=DesignNodeType.TEXT,
                                x=20,
                                y=330,
                                width=560,
                                height=20,
                                text_content="Get 50% off everything",
                            ),
                        ],
                    ),
                    DesignNode(
                        id="f3",
                        name="Content Section",
                        type=DesignNodeType.FRAME,
                        x=0,
                        y=400,
                        width=600,
                        height=200,
                        children=[
                            DesignNode(
                                id="t4",
                                name="body",
                                type=DesignNodeType.TEXT,
                                x=20,
                                y=410,
                                width=560,
                                height=16,
                                text_content="Check out our latest collection.",
                            ),
                        ],
                    ),
                    DesignNode(
                        id="f4",
                        name="CTA Section",
                        type=DesignNodeType.FRAME,
                        x=0,
                        y=620,
                        width=600,
                        height=60,
                        children=[
                            DesignNode(
                                id="btn1",
                                name="button-cta",
                                type=DesignNodeType.FRAME,
                                x=200,
                                y=630,
                                width=200,
                                height=48,
                                children=[
                                    DesignNode(
                                        id="btn1-text",
                                        name="button-label",
                                        type=DesignNodeType.TEXT,
                                        x=220,
                                        y=640,
                                        width=160,
                                        height=20,
                                        text_content="Shop Now",
                                    ),
                                ],
                            ),
                        ],
                    ),
                    DesignNode(
                        id="f5",
                        name="Footer",
                        type=DesignNodeType.FRAME,
                        x=0,
                        y=700,
                        width=600,
                        height=100,
                        children=[
                            DesignNode(
                                id="t5",
                                name="legal",
                                type=DesignNodeType.TEXT,
                                x=20,
                                y=710,
                                width=560,
                                height=14,
                                text_content="Unsubscribe | Privacy Policy",
                            ),
                        ],
                    ),
                ],
            )
        ],
    )


# ── LayoutAnalyzer tests ──


class TestNameBasedDetection:
    def test_header_detected(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        assert layout.sections[0].section_type == EmailSectionType.HEADER

    def test_hero_detected(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        assert layout.sections[1].section_type == EmailSectionType.HERO

    def test_content_detected(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        assert layout.sections[2].section_type == EmailSectionType.CONTENT

    def test_cta_detected(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        assert layout.sections[3].section_type == EmailSectionType.CTA

    def test_footer_detected(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        assert layout.sections[4].section_type == EmailSectionType.FOOTER


class TestPositionBasedFallback:
    def test_first_frame_is_header(self) -> None:
        """Unnamed frames: first -> HEADER."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="a",
                            name="Section A",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="b",
                            name="Section B",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=100,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="c",
                            name="Section C",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=200,
                            width=600,
                            height=80,
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert layout.sections[0].section_type == EmailSectionType.HEADER

    def test_last_frame_is_footer(self) -> None:
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="a",
                            name="Section A",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="b",
                            name="Section B",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=100,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="c",
                            name="Section C",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=200,
                            width=600,
                            height=80,
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert layout.sections[-1].section_type == EmailSectionType.FOOTER

    def test_middle_with_large_image_is_hero(self) -> None:
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="a",
                            name="Section A",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="b",
                            name="Section B",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=100,
                            width=600,
                            height=300,
                            children=[
                                DesignNode(
                                    id="img",
                                    name="big-img",
                                    type=DesignNodeType.IMAGE,
                                    x=0,
                                    y=100,
                                    width=500,
                                    height=280,
                                ),
                            ],
                        ),
                        DesignNode(
                            id="c",
                            name="Section C",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=400,
                            width=600,
                            height=80,
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert layout.sections[1].section_type == EmailSectionType.HERO


class TestColumnDetection:
    def test_two_column(self) -> None:
        """Two sibling frames at same y -> TWO_COLUMN.

        Uses two top-level frames so the wrapper-unwrap heuristic doesn't
        collapse the structure (single wrapper with >=2 inner frames gets
        unwrapped into separate sections).
        """
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="header",
                            name="Header",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="row",
                            name="Content Row",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=80,
                            width=600,
                            height=200,
                            children=[
                                DesignNode(
                                    id="col1",
                                    name="Left",
                                    type=DesignNodeType.FRAME,
                                    x=0,
                                    y=0,
                                    width=290,
                                    height=200,
                                ),
                                DesignNode(
                                    id="col2",
                                    name="Right",
                                    type=DesignNodeType.FRAME,
                                    x=310,
                                    y=0,
                                    width=290,
                                    height=200,
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        # Second section (Content Row) should detect 2-column layout
        assert layout.sections[1].column_layout == ColumnLayout.TWO_COLUMN
        assert layout.sections[1].column_count == 2

    def test_three_column(self) -> None:
        """Three sibling frames at same y -> THREE_COLUMN.

        Uses two top-level frames to prevent single-wrapper unwrapping.
        """
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="header",
                            name="Header",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="row",
                            name="Content Row",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=80,
                            width=600,
                            height=200,
                            children=[
                                DesignNode(
                                    id="c1",
                                    name="Col1",
                                    type=DesignNodeType.FRAME,
                                    x=0,
                                    y=0,
                                    width=190,
                                    height=200,
                                ),
                                DesignNode(
                                    id="c2",
                                    name="Col2",
                                    type=DesignNodeType.FRAME,
                                    x=200,
                                    y=0,
                                    width=190,
                                    height=200,
                                ),
                                DesignNode(
                                    id="c3",
                                    name="Col3",
                                    type=DesignNodeType.FRAME,
                                    x=400,
                                    y=0,
                                    width=190,
                                    height=200,
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert layout.sections[1].column_layout == ColumnLayout.THREE_COLUMN

    def test_single_column_vertical_stack(self) -> None:
        """Children stacked vertically -> SINGLE."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="stack",
                            name="Content Stack",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=400,
                            children=[
                                DesignNode(
                                    id="r1",
                                    name="Row1",
                                    type=DesignNodeType.FRAME,
                                    x=0,
                                    y=0,
                                    width=600,
                                    height=100,
                                ),
                                DesignNode(
                                    id="r2",
                                    name="Row2",
                                    type=DesignNodeType.FRAME,
                                    x=0,
                                    y=120,
                                    width=600,
                                    height=100,
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert layout.sections[0].column_layout == ColumnLayout.SINGLE


class TestTextExtraction:
    def test_text_nodes_yield_blocks(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        # Hero section should have text blocks
        hero = layout.sections[1]
        assert len(hero.texts) >= 2
        texts = [t.content for t in hero.texts]
        assert "Summer Sale is Here!" in texts

    def test_content_hierarchy(self) -> None:
        """Largest font size text marked as heading."""
        structure = make_email_structure()
        layout = analyze_layout(structure)
        hero = layout.sections[1]
        headings = [t for t in hero.texts if t.is_heading]
        assert len(headings) >= 1
        assert headings[0].content == "Summer Sale is Here!"


class TestImageDetection:
    def test_image_node_detected(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        hero = layout.sections[1]
        assert len(hero.images) >= 1
        assert hero.images[0].node_name == "hero-image"

    def test_frame_wrapping_image(self) -> None:
        """FRAME with single IMAGE child -> also detected."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="f1",
                            name="Image Wrapper",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=300,
                            children=[
                                DesignNode(
                                    id="wrapper",
                                    name="wrapper-frame",
                                    type=DesignNodeType.FRAME,
                                    x=0,
                                    y=0,
                                    width=600,
                                    height=300,
                                    children=[
                                        DesignNode(
                                            id="img",
                                            name="photo",
                                            type=DesignNodeType.IMAGE,
                                            x=0,
                                            y=0,
                                            width=600,
                                            height=300,
                                        ),
                                    ],
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert len(layout.sections[0].images) >= 1


class TestButtonDetection:
    def test_button_detected(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        cta = layout.sections[3]
        assert len(cta.buttons) >= 1
        assert cta.buttons[0].text == "Shop Now"


class TestSectionSpacing:
    def test_spacing_calculated(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        # Header (y=0, h=80) -> Hero (y=80) => spacing = 0
        assert layout.sections[0].spacing_after == 0.0


class TestBandFrameSpacing:
    """Track G G1 (M1): a band's y-extent is the wrapper FRAME, not its child
    bboxes, so the wrapper's internal padding stays inside the band instead of
    surfacing as a phantom white ``spacing_after`` gap between bands.
    """

    @staticmethod
    def _sec(node_id: str, y: float, h: float, wid: str | None = None) -> EmailSection:
        return EmailSection(
            section_type=EmailSectionType.CONTENT,
            node_id=node_id,
            node_name=node_id,
            y_position=y,
            height=h,
            parent_wrapper_id=wid,
        )

    def test_solo_before_band_collapses_to_frame_top(self) -> None:
        # Solo section [100,140]; the following band's wrapper FRAME starts at
        # 140 (butts the solo section) but its first child starts at 160 — the
        # wrapper's 20px paddingTop. Frame-aware spacing must be 0, not 20.
        solo = self._sec("solo", 100, 40)  # bottom = 140
        first_child = self._sec("child", 160, 80, wid="W")  # child top = 160
        out = _calculate_spacing([solo, first_child], {"W": (140.0, 300.0)})
        assert out[0].spacing_after == 0.0

    def test_without_bounds_keeps_phantom_child_gap(self) -> None:
        # Same geometry, no frame map: the child-bbox gap (the M1 bug) survives.
        solo = self._sec("solo", 100, 40)
        first_child = self._sec("child", 160, 80, wid="W")
        out = _calculate_spacing([solo, first_child], None)
        assert out[0].spacing_after == 20.0

    def test_band_to_band_uses_both_frame_edges(self) -> None:
        # Last child of band A [.., bottom 240] → first child of band B; both
        # gaps are wrapper padding, so the true inter-band gap is 0.
        a_last = self._sec("a", 160, 80, wid="A")  # bottom 240
        b_first = self._sec("b", 280, 80, wid="B")  # top 280
        bounds = {"A": (140.0, 260.0), "B": (260.0, 400.0)}
        out = _calculate_spacing([a_last, b_first], bounds)
        assert out[0].spacing_after == 0.0

    def test_intra_band_keeps_child_spacing(self) -> None:
        # Two members of the SAME band keep child-based spacing (absorbed later
        # by group_by_wrapper) — the frame edge is never substituted here.
        a = self._sec("a", 160, 80, wid="W")  # bottom 240
        b = self._sec("b", 260, 80, wid="W")  # top 260
        out = _calculate_spacing([a, b], {"W": (140.0, 340.0)})
        assert out[0].spacing_after == 20.0


class TestPreheaderDetection:
    def test_preheader_by_name(self) -> None:
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="ph",
                            name="Preheader",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=20,
                            children=[
                                DesignNode(
                                    id="pt",
                                    name="preview-text",
                                    type=DesignNodeType.TEXT,
                                    x=0,
                                    y=0,
                                    width=600,
                                    height=12,
                                    text_content="Preview text goes here",
                                ),
                            ],
                        ),
                        DesignNode(
                            id="f2",
                            name="Main",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=30,
                            width=600,
                            height=400,
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert layout.sections[0].section_type == EmailSectionType.PREHEADER


class TestEmptyStructure:
    def test_no_pages(self) -> None:
        structure = DesignFileStructure(file_name="Empty")
        layout = analyze_layout(structure)
        assert layout.sections == []
        assert layout.total_text_blocks == 0
        assert layout.total_images == 0


class TestDeepNesting:
    def test_text_in_nested_frames(self) -> None:
        """Text 3+ levels deep still extracted."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="f1",
                            name="Content",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=400,
                            children=[
                                DesignNode(
                                    id="g1",
                                    name="Group",
                                    type=DesignNodeType.GROUP,
                                    x=0,
                                    y=0,
                                    width=600,
                                    height=400,
                                    children=[
                                        DesignNode(
                                            id="g2",
                                            name="Inner",
                                            type=DesignNodeType.GROUP,
                                            x=0,
                                            y=0,
                                            width=600,
                                            height=400,
                                            children=[
                                                DesignNode(
                                                    id="t1",
                                                    name="deep-text",
                                                    type=DesignNodeType.TEXT,
                                                    x=20,
                                                    y=20,
                                                    width=560,
                                                    height=20,
                                                    text_content="Deep nested text",
                                                ),
                                            ],
                                        ),
                                    ],
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert layout.total_text_blocks == 1
        assert layout.sections[0].texts[0].content == "Deep nested text"


# ── BriefGenerator tests ──


class TestBriefGeneratorFull:
    def test_full_brief(self) -> None:
        """Layout with all sections -> valid markdown."""
        structure = make_email_structure()
        layout = analyze_layout(structure)
        brief = generate_brief(layout)
        assert "# Campaign Email Brief" in brief
        assert "## Sections" in brief
        assert "Header" in brief
        assert "Hero" in brief
        assert "Footer" in brief

    def test_with_tokens(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        tokens = ExtractedTokens(
            colors=[ExtractedColor(name="Primary", hex="#FF5733")],
            typography=[
                ExtractedTypography(
                    name="Body", family="Inter", weight="400", size=16, line_height=24
                )
            ],
            spacing=[ExtractedSpacing(name="s-16", value=16)],
        )
        brief = generate_brief(layout, tokens=tokens)
        assert "## Design Tokens" in brief
        assert "#FF5733" in brief
        assert "Inter" in brief

    def test_with_asset_urls(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        brief = generate_brief(layout, asset_url_prefix="/api/v1/design-sync/assets/5")
        # Verify proper Markdown link format: [name](url)
        assert "(/api/v1/design-sync/assets/5/" in brief

    def test_truncation(self) -> None:
        """Brief exceeding 4000 chars is truncated."""
        # Create a structure with many text-heavy sections
        children: list[DesignNode] = []
        for i in range(30):
            children.append(
                DesignNode(
                    id=f"f{i}",
                    name=f"Content {i}",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=i * 200,
                    width=600,
                    height=180,
                    children=[
                        DesignNode(
                            id=f"t{i}",
                            name=f"text-{i}",
                            type=DesignNodeType.TEXT,
                            x=20,
                            y=i * 200 + 10,
                            width=560,
                            height=20,
                            text_content=f"This is a very long text block number {i} with lots of content "
                            * 5,
                        ),
                    ],
                )
            )
        structure = DesignFileStructure(
            file_name="Long",
            pages=[DesignNode(id="p1", name="Page", type=DesignNodeType.PAGE, children=children)],
        )
        layout = analyze_layout(structure)
        brief = generate_brief(layout)
        assert len(brief) <= 4000
        assert "# Campaign Email Brief" in brief

    def test_two_column_brief(self) -> None:
        """2-column section -> '2-column' in brief.

        Uses two top-level frames to prevent single-wrapper unwrapping.
        """
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="header",
                            name="Header",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=80,
                        ),
                        DesignNode(
                            id="row",
                            name="Content Row",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=80,
                            width=600,
                            height=200,
                            children=[
                                DesignNode(
                                    id="c1",
                                    name="Left",
                                    type=DesignNodeType.FRAME,
                                    x=0,
                                    y=0,
                                    width=290,
                                    height=200,
                                ),
                                DesignNode(
                                    id="c2",
                                    name="Right",
                                    type=DesignNodeType.FRAME,
                                    x=310,
                                    y=0,
                                    width=290,
                                    height=200,
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        brief = generate_brief(layout)
        assert "2-column" in brief

    def test_empty_layout(self) -> None:
        """No sections -> minimal valid brief."""
        layout = DesignLayoutDescription(file_name="Empty")
        brief = generate_brief(layout)
        assert "# Campaign Email Brief" in brief
        assert "no sections" in brief


class TestFilterStructure:
    def test_matching_node_returned(self) -> None:
        from app.design_sync.service import _filter_structure

        structure = make_email_structure()
        filtered = _filter_structure(structure, ["f2"])  # Hero frame
        # Page should be preserved, only f2 child kept
        assert len(filtered.pages) == 1
        assert len(filtered.pages[0].children) == 1
        assert filtered.pages[0].children[0].id == "f2"

    def test_no_match_returns_empty(self) -> None:
        from app.design_sync.service import _filter_structure

        structure = make_email_structure()
        filtered = _filter_structure(structure, ["nonexistent"])
        assert filtered.pages == []

    def test_multiple_matches(self) -> None:
        from app.design_sync.service import _filter_structure

        structure = make_email_structure()
        filtered = _filter_structure(structure, ["f1", "f5"])
        assert len(filtered.pages) == 1
        children_ids = [c.id for c in filtered.pages[0].children]
        assert "f1" in children_ids
        assert "f5" in children_ids


class TestLayoutOverallWidth:
    def test_width_from_widest_frame(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        assert layout.overall_width == 600.0


class TestTypographyFromDesignNode:
    def test_actual_font_size_used(self) -> None:
        """TextBlock uses DesignNode.font_size (actual), not bounding box height."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="f1",
                            name="Content",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=200,
                            children=[
                                DesignNode(
                                    id="t1",
                                    name="text",
                                    type=DesignNodeType.TEXT,
                                    x=20,
                                    y=20,
                                    width=560,
                                    height=50,  # bounding box
                                    text_content="Hello World",
                                    font_size=32.0,  # actual font size
                                    font_family="Inter",
                                    font_weight=700,
                                    line_height_px=40.0,
                                    letter_spacing_px=0.5,
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        text = layout.sections[0].texts[0]
        assert text.font_size == 32.0  # actual, not 50 (height)
        assert text.font_family == "Inter"
        assert text.font_weight == 700
        assert text.line_height == 40.0
        assert text.letter_spacing == 0.5

    def test_fallback_to_height_without_font_size(self) -> None:
        """TextBlock falls back to bounding box height when font_size is None."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="f1",
                            name="Content",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=200,
                            children=[
                                DesignNode(
                                    id="t1",
                                    name="text",
                                    type=DesignNodeType.TEXT,
                                    x=20,
                                    y=20,
                                    width=560,
                                    height=20,
                                    text_content="Legacy text",
                                ),
                            ],
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        text = layout.sections[0].texts[0]
        assert text.font_size == 20.0  # falls back to height


class TestSectionSpacingFromDesignNode:
    def test_padding_captured(self) -> None:
        """EmailSection captures padding from DesignNode auto-layout."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="f1",
                            name="Content",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=200,
                            padding_top=32.0,
                            padding_right=24.0,
                            padding_bottom=32.0,
                            padding_left=24.0,
                            item_spacing=16.0,
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        section = layout.sections[0]
        assert section.padding_top == 32.0
        assert section.padding_right == 24.0
        assert section.item_spacing == 16.0


class TestGenerateSpacingMap:
    def test_spacing_map_generated(self) -> None:
        """generate_spacing_map produces per-section dict."""
        structure = DesignFileStructure(
            file_name="Test",
            pages=[
                DesignNode(
                    id="p1",
                    name="Page",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="f1",
                            name="Content",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=200,
                            padding_top=32.0,
                            item_spacing=16.0,
                        ),
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert "f1" in layout.spacing_map
        assert layout.spacing_map["f1"]["padding_top"] == 32.0
        assert layout.spacing_map["f1"]["item_spacing"] == 16.0


class TestSortByYPosition:
    def test_sections_sorted_top_to_bottom(self) -> None:
        structure = make_email_structure()
        layout = analyze_layout(structure)
        y_positions = [s.y_position for s in layout.sections if s.y_position is not None]
        assert y_positions == sorted(y_positions)


# ── 38.3 Bug Fix Tests ──


def _make_text_node(
    node_id: str,
    text: str,
    font_size: float = 16.0,
    **kw: object,
) -> DesignNode:
    return DesignNode(
        id=node_id,
        name=f"text-{node_id}",
        type=DesignNodeType.TEXT,
        text_content=text,
        font_size=font_size,
        **kw,  # type: ignore[arg-type]
    )


def _make_button_frame(
    node_id: str,
    text: str,
    *,
    fill_color: str | None = "#FF0000",
    width: float = 200,
    height: float = 50,
) -> DesignNode:
    text_child = _make_text_node(f"{node_id}-text", text)
    return DesignNode(
        id=node_id,
        name="button",
        type=DesignNodeType.FRAME,
        children=[text_child],
        fill_color=fill_color,
        width=width,
        height=height,
    )


def _make_section_structure(
    sections: list[DesignNode],
) -> DesignFileStructure:
    return DesignFileStructure(
        file_name="test",
        pages=[
            DesignNode(
                id="page1",
                name="Email",
                type=DesignNodeType.PAGE,
                children=sections,
            )
        ],
    )


class TestHeadingDetectionFixes:
    """Bug 11-12: heading threshold uses 1.3x median, uniform sizes → no headings."""

    def test_uniform_sizes_no_headings(self) -> None:
        texts = [
            TextBlock(node_id="a", content="One", font_size=16.0),
            TextBlock(node_id="b", content="Two", font_size=16.0),
            TextBlock(node_id="c", content="Three", font_size=16.0),
        ]
        result = _detect_content_hierarchy(texts)
        assert all(not t.is_heading for t in result)

    def test_small_ratio_not_heading(self) -> None:
        """18px vs 16px body = 1.125x median — NOT heading (< 1.3x)."""
        texts = [
            TextBlock(node_id="a", content="Body text", font_size=16.0),
            TextBlock(node_id="b", content="Slightly larger", font_size=18.0),
        ]
        result = _detect_content_hierarchy(texts)
        assert not any(t.is_heading for t in result)

    def test_large_ratio_is_heading(self) -> None:
        """32px vs 16px body → median=16, threshold=20.8 → IS heading."""
        texts = [
            TextBlock(node_id="a", content="Body text", font_size=16.0),
            TextBlock(node_id="b", content="More body", font_size=16.0),
            TextBlock(node_id="c", content="Title", font_size=32.0),
        ]
        result = _detect_content_hierarchy(texts)
        headings = [t for t in result if t.is_heading]
        assert len(headings) == 1
        assert headings[0].content == "Title"

    def test_median_based_threshold(self) -> None:
        """[12, 14, 16, 16, 32] → median=16, threshold=20.8 → only 32 is heading."""
        texts = [
            TextBlock(node_id="a", content="Small", font_size=12.0),
            TextBlock(node_id="b", content="Medium", font_size=14.0),
            TextBlock(node_id="c", content="Body", font_size=16.0),
            TextBlock(node_id="d", content="Body2", font_size=16.0),
            TextBlock(node_id="e", content="Heading", font_size=32.0),
        ]
        result = _detect_content_hierarchy(texts)
        headings = [t for t in result if t.is_heading]
        assert len(headings) == 1
        assert headings[0].content == "Heading"


class TestUniformHeadingRule:
    """Track G G2 (M2): single-text / uniform-size sections get a heading when
    their font size is heading-scale (>=24px absolute floor).

    The relative 1.3x-median rule has no signal when every text shares one
    size, so 30px banner headlines ("Expect lots of treats this Halloween!")
    landed in the body slot while the seed's heading slot ghosted empty.
    """

    def test_single_large_text_is_heading(self) -> None:
        # c7 s8 — 30px/600 centered banner, the M2 evidence case.
        texts = [
            TextBlock(
                node_id="a",
                content="Expect lots of treats this Halloween!",
                font_size=30.0,
            )
        ]
        result = _detect_content_hierarchy(texts)
        assert result[0].is_heading

    def test_single_small_text_stays_body(self) -> None:
        # c7 s0 — the 10px preheader must NOT flip.
        texts = [TextBlock(node_id="a", content="Special Preview", font_size=10.0)]
        result = _detect_content_hierarchy(texts)
        assert not result[0].is_heading

    def test_single_text_just_below_floor_stays_body(self) -> None:
        # c9 s5/s6 — 20px lead paragraphs stay body (validated on all 6 fixtures).
        texts = [TextBlock(node_id="a", content="A lead paragraph", font_size=20.0)]
        result = _detect_content_hierarchy(texts)
        assert not result[0].is_heading

    def test_single_text_at_floor_is_heading(self) -> None:
        # >=24px boundary is inclusive (c10 s4 carries exactly 24.0).
        texts = [TextBlock(node_id="a", content="Shop the range", font_size=24.0)]
        result = _detect_content_hierarchy(texts)
        assert result[0].is_heading

    def test_uniform_large_texts_all_headings(self) -> None:
        # c5 s6 — six 40px display texts share one size: all heading-scale.
        texts = [
            TextBlock(node_id="a", content="BRISBANE", font_size=40.0),
            TextBlock(node_id="b", content="MELBOURNE", font_size=40.0),
        ]
        result = _detect_content_hierarchy(texts)
        assert all(t.is_heading for t in result)

    def test_uniform_body_size_stays_body(self) -> None:
        # 16px uniform body copy keeps the Bug-11 contract (no headings).
        texts = [
            TextBlock(node_id="a", content="One", font_size=16.0),
            TextBlock(node_id="b", content="Two", font_size=16.0),
        ]
        result = _detect_content_hierarchy(texts)
        assert not any(t.is_heading for t in result)


class TestFooterClassificationFixes:
    """Bug 13: footer requires position near bottom AND legal text."""

    def test_legal_text_mid_email_not_footer(self) -> None:
        """© text at index 1 of 5 → should NOT be FOOTER."""
        structure = _make_section_structure(
            [
                DesignNode(
                    id="s0",
                    name="Frame 0",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=80,
                ),
                DesignNode(
                    id="s1",
                    name="Frame 1",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=100,
                    width=600,
                    height=200,
                    children=[_make_text_node("t1", "© 2024 Company. All rights reserved.")],
                ),
                DesignNode(
                    id="s2",
                    name="Frame 2",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=300,
                    width=600,
                    height=200,
                ),
                DesignNode(
                    id="s3",
                    name="Frame 3",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=500,
                    width=600,
                    height=200,
                ),
                DesignNode(
                    id="s4",
                    name="Frame 4",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=700,
                    width=600,
                    height=100,
                ),
            ]
        )
        layout = analyze_layout(structure)
        section_1 = next(s for s in layout.sections if s.node_id == "s1")
        assert section_1.section_type != EmailSectionType.FOOTER

    def test_legal_text_bottom_is_footer(self) -> None:
        """© text at last position → FOOTER."""
        structure = _make_section_structure(
            [
                DesignNode(
                    id="s0",
                    name="Frame 0",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=80,
                ),
                DesignNode(
                    id="s1",
                    name="Frame 1",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=100,
                    width=600,
                    height=200,
                ),
                DesignNode(
                    id="s2",
                    name="Frame 2",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=300,
                    width=600,
                    height=100,
                    children=[_make_text_node("t1", "© 2024 Company. Unsubscribe")],
                ),
            ]
        )
        layout = analyze_layout(structure)
        section_2 = next(s for s in layout.sections if s.node_id == "s2")
        assert section_2.section_type == EmailSectionType.FOOTER

    def test_unsubscribe_mid_not_footer(self) -> None:
        """'unsubscribe' at index 2 of 6 → not FOOTER."""
        sections = [
            DesignNode(
                id=f"s{i}",
                name=f"Frame {i}",
                type=DesignNodeType.FRAME,
                x=0,
                y=i * 100,
                width=600,
                height=80,
            )
            for i in range(6)
        ]
        # Add unsubscribe text to section at index 2
        sections[2] = DesignNode(
            id="s2",
            name="Frame 2",
            type=DesignNodeType.FRAME,
            x=0,
            y=200,
            width=600,
            height=80,
            children=[_make_text_node("t1", "Click here to unsubscribe from updates")],
        )
        structure = _make_section_structure(sections)
        layout = analyze_layout(structure)
        section_2 = next(s for s in layout.sections if s.node_id == "s2")
        assert section_2.section_type != EmailSectionType.FOOTER


class TestPatternMatchingFixes:
    """Bug 14: word-boundary matching prevents false substring matches."""

    def test_text_not_matches_context(self) -> None:
        """'context-block' should NOT match pattern 'text'."""
        result, _conf = _classify_by_name("context-block")
        assert result != EmailSectionType.CONTENT

    def test_exact_word_matches(self) -> None:
        """'content-block' should match pattern 'content'."""
        result, _conf = _classify_by_name("content-block")
        assert result == EmailSectionType.CONTENT


class TestImageChildDetectionFixes:
    """Bug 15: _has_large_image_child recurses 2 levels deep."""

    def test_nested_image_detected(self) -> None:
        """IMAGE 2 levels deep should be detected."""
        inner_frame = DesignNode(
            id="inner",
            name="inner-frame",
            type=DesignNodeType.FRAME,
            width=500,
            height=300,
            children=[
                DesignNode(
                    id="img",
                    name="hero-img",
                    type=DesignNodeType.IMAGE,
                    width=500,
                    height=300,
                ),
            ],
        )
        outer = DesignNode(
            id="outer",
            name="outer-frame",
            type=DesignNodeType.FRAME,
            width=600,
            height=400,
            children=[inner_frame],
        )
        assert _has_large_image_child(outer)

    def test_shallow_image_still_works(self) -> None:
        """Direct child IMAGE should still be detected."""
        node = DesignNode(
            id="frame",
            name="hero",
            type=DesignNodeType.FRAME,
            width=600,
            height=300,
            children=[
                DesignNode(
                    id="img",
                    name="hero-img",
                    type=DesignNodeType.IMAGE,
                    width=500,
                    height=300,
                ),
            ],
        )
        assert _has_large_image_child(node)

    def test_multiple_images_still_detected(self) -> None:
        """Multiple IMAGE children — largest still triggers detection."""
        node = DesignNode(
            id="frame",
            name="gallery",
            type=DesignNodeType.FRAME,
            width=600,
            height=300,
            children=[
                DesignNode(
                    id="img1",
                    name="large-img",
                    type=DesignNodeType.IMAGE,
                    width=400,
                    height=200,
                ),
                DesignNode(
                    id="img2",
                    name="small-img",
                    type=DesignNodeType.IMAGE,
                    width=100,
                    height=100,
                ),
            ],
        )
        assert _has_large_image_child(node)


class TestColumnGroupingFixes:
    """Bug 16: deterministic column grouping regardless of input order."""

    def test_deterministic_2x2_grid(self) -> None:
        """2x2 grid → same result regardless of input order."""
        children = [
            DesignNode(
                id="a",
                name="A",
                type=DesignNodeType.FRAME,
                x=0,
                y=0,
                width=280,
                height=200,
                children=[_make_text_node("ta", "Col A")],
            ),
            DesignNode(
                id="b",
                name="B",
                type=DesignNodeType.FRAME,
                x=300,
                y=0,
                width=280,
                height=200,
                children=[_make_text_node("tb", "Col B")],
            ),
            DesignNode(
                id="c",
                name="C",
                type=DesignNodeType.FRAME,
                x=0,
                y=220,
                width=280,
                height=200,
                children=[_make_text_node("tc", "Col C")],
            ),
            DesignNode(
                id="d",
                name="D",
                type=DesignNodeType.FRAME,
                x=300,
                y=220,
                width=280,
                height=200,
                children=[_make_text_node("td", "Col D")],
            ),
        ]
        # Forward order
        s1 = _make_section_structure(
            [
                DesignNode(
                    id="row",
                    name="grid",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=440,
                    children=children,
                ),
            ]
        )
        l1 = analyze_layout(s1)

        # Reversed order
        s2 = _make_section_structure(
            [
                DesignNode(
                    id="row",
                    name="grid",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=440,
                    children=list(reversed(children)),
                ),
            ]
        )
        l2 = analyze_layout(s2)

        # Column groups should be identical
        g1 = l1.sections[0].column_groups
        g2 = l2.sections[0].column_groups
        assert len(g1) == len(g2)
        for a, b in zip(g1, g2, strict=True):
            assert a.node_id == b.node_id

    def test_sorted_by_x_within_row(self) -> None:
        """Columns should be sorted left-to-right by x position."""
        children = [
            DesignNode(
                id="right",
                name="Right",
                type=DesignNodeType.FRAME,
                x=300,
                y=0,
                width=280,
                height=200,
            ),
            DesignNode(
                id="left", name="Left", type=DesignNodeType.FRAME, x=0, y=0, width=280, height=200
            ),
        ]
        structure = _make_section_structure(
            [
                DesignNode(
                    id="row",
                    name="row",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=200,
                    children=children,
                ),
                DesignNode(
                    id="footer",
                    name="Footer",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=200,
                    width=600,
                    height=80,
                ),
            ]
        )
        layout = analyze_layout(structure)
        row_section = next(s for s in layout.sections if s.node_id == "row")
        groups = row_section.column_groups
        assert len(groups) >= 2
        assert groups[0].node_id == "left"
        assert groups[1].node_id == "right"


class TestButtonTextExclusionFixes:
    """CRITICAL: button text should NOT appear in section.texts."""

    def test_button_text_not_in_section_texts(self) -> None:
        """'SHOP NOW' in buttons, NOT in texts."""
        structure = _make_section_structure(
            [
                DesignNode(
                    id="s1",
                    name="CTA Section",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=150,
                    children=[
                        _make_text_node("t1", "Check out our deals", font_size=16.0),
                        _make_button_frame("btn1", "SHOP NOW"),
                    ],
                ),
            ]
        )
        layout = analyze_layout(structure)
        section = layout.sections[0]
        text_contents = [t.content for t in section.texts]
        button_texts = [b.text for b in section.buttons]
        assert "SHOP NOW" in button_texts
        assert "SHOP NOW" not in text_contents
        assert "Check out our deals" in text_contents

    def test_body_text_preserved(self) -> None:
        """Non-button text should still be extracted."""
        structure = _make_section_structure(
            [
                DesignNode(
                    id="s1",
                    name="Content",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=300,
                    children=[
                        _make_text_node("t1", "Hello world"),
                        _make_text_node("t2", "Another paragraph"),
                        _make_button_frame("btn1", "Click me"),
                    ],
                ),
            ]
        )
        layout = analyze_layout(structure)
        section = layout.sections[0]
        text_contents = [t.content for t in section.texts]
        assert "Hello world" in text_contents
        assert "Another paragraph" in text_contents
        assert "Click me" not in text_contents

    def test_multiple_buttons_excluded(self) -> None:
        """Multiple buttons excluded, body text kept."""
        structure = _make_section_structure(
            [
                DesignNode(
                    id="s1",
                    name="Section",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=300,
                    children=[
                        _make_text_node("t1", "Body text here"),
                        _make_button_frame("btn1", "BUY NOW"),
                        _make_button_frame("btn2", "LEARN MORE"),
                    ],
                ),
                DesignNode(
                    id="s2",
                    name="Footer",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=300,
                    width=600,
                    height=80,
                ),
            ]
        )
        layout = analyze_layout(structure)
        section = next(s for s in layout.sections if s.node_id == "s1")
        text_contents = [t.content for t in section.texts]
        assert "Body text here" in text_contents
        assert "BUY NOW" not in text_contents
        assert "LEARN MORE" not in text_contents
        assert len(section.buttons) == 2


class TestGhostButtonFixes:
    """Bug 19: ghost/outline buttons detected by name even without fill."""

    def test_outline_button_by_name(self) -> None:
        """Frame 'cta-button' with no fill → detected as button."""
        structure = _make_section_structure(
            [
                DesignNode(
                    id="s1",
                    name="Section",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=200,
                    children=[
                        DesignNode(
                            id="ghost-btn",
                            name="cta-button",
                            type=DesignNodeType.FRAME,
                            width=200,
                            height=48,
                            fill_color=None,
                            children=[_make_text_node("gt", "Learn More")],
                        ),
                    ],
                ),
            ]
        )
        layout = analyze_layout(structure)
        section = layout.sections[0]
        assert len(section.buttons) == 1
        assert section.buttons[0].text == "Learn More"


class TestCTAClassificationFixes:
    """Bug 18: CTA classification requires button-like content."""

    def test_tall_frame_without_buttons_not_cta(self) -> None:
        """Frame 60-150px height with only text → NOT CTA via position fallback."""
        structure = _make_section_structure(
            [
                DesignNode(
                    id="s0",
                    name="Frame 0",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=80,
                ),
                DesignNode(
                    id="s1",
                    name="Frame 1",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=100,
                    width=600,
                    height=120,
                    children=[_make_text_node("t1", "Just a text paragraph with no button")],
                ),
                DesignNode(
                    id="s2",
                    name="Frame 2",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=300,
                    width=600,
                    height=100,
                ),
            ]
        )
        layout = analyze_layout(structure)
        section_1 = next(s for s in layout.sections if s.node_id == "s1")
        assert section_1.section_type != EmailSectionType.CTA


_LEGO_FIXTURE = Path(__file__).resolve().parents[3] / "data" / "debug" / "7" / "structure.json"


class TestNestedPhysicalCardDetection:
    """Phase 50.8 — analyze_layout surfaces nested cards via subtree fallback.

    When ``_detect_inner_bg`` cannot reach the card (LEGO's mj-wrapper →
    mj-section → mj-section chain), the fallback walker in
    ``find_physical_card_in_subtree`` runs and flips
    ``is_physical_card_surface`` on the enclosing top-level section.
    """

    def test_lego_membership_card_surfaced_on_section_seven(self) -> None:
        if not _LEGO_FIXTURE.exists():
            pytest.skip(f"LEGO fixture missing: {_LEGO_FIXTURE}")

        structure = load_structure_from_json(_LEGO_FIXTURE)
        layout = analyze_layout(structure)

        flagged = [s for s in layout.sections if s.is_physical_card_surface]
        assert len(flagged) == 1, (
            f"expected exactly one physical-card section, got "
            f"{[(layout.sections.index(s), s.physical_card_signals) for s in flagged]}"
        )

        card_section = flagged[0]
        assert layout.sections.index(card_section) == 19
        assert "barcode_child" in card_section.physical_card_signals
        assert "distinct_corner_radius" in card_section.physical_card_signals


# ── Stroke Capture (Phase 52.5) ──


class TestStrokeCapture:
    """Non-button strokes survive into EmailSection / ImagePlaceholder."""

    def test_bordered_section_and_image_keep_stroke(self) -> None:
        structure = DesignFileStructure(
            file_name="Bordered Card",
            pages=[
                DesignNode(
                    id="page1",
                    name="Email",
                    type=DesignNodeType.PAGE,
                    children=[
                        DesignNode(
                            id="f1",
                            name="Content Section",
                            type=DesignNodeType.FRAME,
                            x=0,
                            y=0,
                            width=600,
                            height=200,
                            stroke_color="#112233",
                            stroke_weight=2.0,
                            children=[
                                DesignNode(
                                    id="img1",
                                    name="product",
                                    type=DesignNodeType.IMAGE,
                                    x=20,
                                    y=20,
                                    width=200,
                                    height=100,
                                    stroke_color="#445566",
                                    stroke_weight=1.0,
                                ),
                                DesignNode(
                                    id="t1",
                                    name="body",
                                    type=DesignNodeType.TEXT,
                                    x=20,
                                    y=140,
                                    width=560,
                                    height=16,
                                    text_content="Bordered card body",
                                ),
                            ],
                        )
                    ],
                )
            ],
        )
        layout = analyze_layout(structure)
        assert len(layout.sections) == 1
        section = layout.sections[0]
        assert section.stroke_color == "#112233"
        assert section.stroke_weight == 2.0
        assert len(section.images) == 1
        assert section.images[0].stroke_color == "#445566"
        assert section.images[0].stroke_weight == 1.0


class TestColumnWidthFractions:
    """A8 (Phase 53 D2): normalized column width fractions on EmailSection."""

    def test_normalizes_asymmetric_widths(self) -> None:
        groups = [
            ColumnGroup(column_idx=1, node_id="a", node_name="A", width=400.0),
            ColumnGroup(column_idx=2, node_id="b", node_name="B", width=200.0),
        ]
        assert compute_column_width_fractions(groups) == pytest.approx((2 / 3, 1 / 3))  # pyright: ignore[reportUnknownMemberType]

    def test_missing_width_returns_empty(self) -> None:
        groups = [
            ColumnGroup(column_idx=1, node_id="a", node_name="A", width=400.0),
            ColumnGroup(column_idx=2, node_id="b", node_name="B", width=None),
        ]
        assert compute_column_width_fractions(groups) == ()

    def test_zero_width_returns_empty(self) -> None:
        groups = [
            ColumnGroup(column_idx=1, node_id="a", node_name="A", width=0.0),
            ColumnGroup(column_idx=2, node_id="b", node_name="B", width=200.0),
        ]
        assert compute_column_width_fractions(groups) == ()

    def test_single_column_returns_empty(self) -> None:
        groups = [ColumnGroup(column_idx=1, node_id="a", node_name="A", width=600.0)]
        assert compute_column_width_fractions(groups) == ()

    @staticmethod
    def _sized_groups(spec: list[tuple[str | None, float]]) -> list[ColumnGroup]:
        return [
            ColumnGroup(
                column_idx=idx,
                node_id=f"c{idx}",
                node_name=f"C{idx}",
                width=width,
                sizing_horizontal=sizing,
            )
            for idx, (sizing, width) in enumerate(spec, 1)
        ]

    def test_fill_columns_share_mean_width(self) -> None:
        """CE-16 T4a: FILL columns split the FILL total equally; FIXED keeps its px."""
        groups = self._sized_groups([("FILL", 300.0), ("FILL", 290.0), ("FIXED", 10.0)])
        assert compute_column_width_fractions(groups) == pytest.approx(  # pyright: ignore[reportUnknownMemberType]
            (295 / 600, 295 / 600, 10 / 600)
        )

    def test_hug_keeps_measured_width_beside_fill(self) -> None:
        """CE-16 T4b: HUG keeps its measured width; the two FILLs average to 250."""
        groups = self._sized_groups([("HUG", 100.0), ("FILL", 260.0), ("FILL", 240.0)])
        assert compute_column_width_fractions(groups) == pytest.approx(  # pyright: ignore[reportUnknownMemberType]
            (100 / 600, 250 / 600, 250 / 600)
        )

    def test_unknown_sizing_falls_back_to_geometry(self) -> None:
        """CE-16 T4c: one column without sizing -> plain width / sum, FILLs not averaged."""
        groups = self._sized_groups([("FILL", 300.0), ("FILL", 280.0), (None, 20.0)])
        assert compute_column_width_fractions(groups) == pytest.approx(  # pyright: ignore[reportUnknownMemberType]
            (300 / 600, 280 / 600, 20 / 600)
        )

    def test_analyze_layout_surfaces_fractions(self) -> None:
        """End-to-end: a 400/200 horizontal split lands on the EmailSection."""
        # Sibling header keeps the page from unwrapping the row frame itself
        # into per-child section candidates.
        header = DesignNode(
            id="hdr",
            name="Header",
            type=DesignNodeType.FRAME,
            x=0,
            y=0,
            width=600,
            height=80,
            children=[_make_text_node("th", "Header text")],
        )
        row = DesignNode(
            id="row",
            name="columns",
            type=DesignNodeType.FRAME,
            x=0,
            y=100,
            width=600,
            height=200,
            layout_mode="HORIZONTAL",
            children=[
                DesignNode(
                    id="a",
                    name="Left",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=400,
                    height=200,
                    children=[_make_text_node("ta", "Left column")],
                ),
                DesignNode(
                    id="b",
                    name="Right",
                    type=DesignNodeType.FRAME,
                    x=400,
                    y=0,
                    width=200,
                    height=200,
                    children=[_make_text_node("tb", "Right column")],
                ),
            ],
        )
        structure = _make_section_structure([header, row])
        layout = analyze_layout(structure)
        sections = [s for s in layout.sections if s.column_count == 2]
        assert len(sections) == 1
        assert sections[0].column_width_fractions == pytest.approx((2 / 3, 1 / 3))  # pyright: ignore[reportUnknownMemberType]


class TestSemanticPeel:
    """D3 (Phase 53): constrained one-level peel behind DESIGN_SYNC__SEMANTIC_PEEL_ENABLED."""

    @staticmethod
    def _column(node_id: str, *, height: float, with_image: bool, width: float = 200) -> DesignNode:
        children: list[DesignNode] = [
            _make_text_node(f"{node_id}-t", f"Text {node_id}"),
        ]
        if with_image:
            children.append(
                DesignNode(
                    id=f"{node_id}-img",
                    name="card-image",
                    type=DesignNodeType.IMAGE,
                    x=0,
                    y=0,
                    width=width,
                    height=height / 2,
                )
            )
        return DesignNode(
            id=node_id,
            name="mj-column",
            type=DesignNodeType.FRAME,
            x=0,
            y=0,
            width=width,
            height=height,
            children=children,
        )

    @classmethod
    def _single_section_wrapper(
        cls, *, column_height: float, with_images: bool, n_columns: int = 2
    ) -> DesignNode:
        columns = [
            cls._column(f"col{i}", height=column_height, with_image=with_images)
            for i in range(n_columns)
        ]
        section = DesignNode(
            id="sec1",
            name="mj-section",
            type=DesignNodeType.FRAME,
            x=0,
            y=0,
            width=600,
            height=column_height + 20,
            children=columns,
        )
        return DesignNode(
            id="wrap1",
            name="mj-wrapper",
            type=DesignNodeType.FRAME,
            x=0,
            y=100,
            width=600,
            height=column_height + 60,
            fill_color="#AA1733",
            children=[section],
        )

    def test_card_columns_peel(self) -> None:
        """Image-bearing columns classify as cards → grandkids returned."""
        from app.design_sync.figma.layout_analyzer import _peelable_grandkids

        wrapper = self._single_section_wrapper(column_height=232, with_images=True)
        grandkids = _peelable_grandkids(wrapper)
        assert grandkids is not None
        assert [g.id for g in grandkids] == ["col0", "col1"]

    def test_tall_imageless_columns_peel(self) -> None:
        """Card-scale height alone (no imagery) classifies as cards."""
        from app.design_sync.figma.layout_analyzer import _peelable_grandkids

        wrapper = self._single_section_wrapper(column_height=64, with_images=False)
        assert _peelable_grandkids(wrapper) is not None

    def test_short_stat_row_keeps(self) -> None:
        """Short image-free columns read as one atomic data row → keep."""
        from app.design_sync.figma.layout_analyzer import _peelable_grandkids

        wrapper = self._single_section_wrapper(column_height=30, with_images=False)
        assert _peelable_grandkids(wrapper) is None

    def test_non_wrapper_name_is_not_peelable(self) -> None:
        from app.design_sync.figma.layout_analyzer import _peelable_grandkids

        wrapper = self._single_section_wrapper(column_height=232, with_images=True)
        from dataclasses import replace

        renamed = replace(wrapper, name="content-frame")
        assert _peelable_grandkids(renamed) is None

    def test_multi_section_wrapper_is_not_peelable(self) -> None:
        """≥2 section children belong to the existing unwrap pre-pass, not the peel."""
        from app.design_sync.figma.layout_analyzer import _peelable_grandkids

        wrapper = self._single_section_wrapper(column_height=232, with_images=True)
        from dataclasses import replace

        second = replace(wrapper.children[0], id="sec2")
        two_sections = replace(wrapper, children=[wrapper.children[0], second])
        assert _peelable_grandkids(two_sections) is None

    def test_flag_off_keeps_single_section(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.core.config import get_settings

        monkeypatch.setattr(get_settings().design_sync, "semantic_peel_enabled", False)
        structure = self._structure_with_wrapper()
        layout = analyze_layout(structure)
        assert all(s.node_id != "col0" for s in layout.sections)

    def test_flag_on_peels_grandkids_as_solo_sections(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Peeled grandkids surface as sections: wrapper fill propagated, no band id."""
        from app.core.config import get_settings

        monkeypatch.setattr(get_settings().design_sync, "semantic_peel_enabled", True)
        structure = self._structure_with_wrapper()
        layout = analyze_layout(structure)
        peeled = [s for s in layout.sections if s.node_id in ("col0", "col1")]
        assert len(peeled) == 2
        for s in peeled:
            assert s.container_bg == "#AA1733"
            assert s.parent_wrapper_id is None
            # D3 follow-up: same-row siblings share a peel row id
            assert s.peel_row_id == "wrap1:r0"

    @classmethod
    def _structure_with_wrapper(cls) -> DesignFileStructure:
        header = DesignNode(
            id="hdr",
            name="mj-section",
            type=DesignNodeType.FRAME,
            x=0,
            y=0,
            width=600,
            height=80,
            children=[_make_text_node("th", "Header text")],
        )
        wrapper = cls._single_section_wrapper(column_height=232, with_images=True)
        return _make_section_structure([header, wrapper])


class TestPeelRows:
    """D3 follow-up: ``_peel_rows`` groups peeled grandkids into visual rows."""

    @staticmethod
    def _card(node_id: str, *, x: float, y: float, width: float = 200) -> DesignNode:
        return DesignNode(
            id=node_id,
            name="mj-column",
            type=DesignNodeType.FRAME,
            x=x,
            y=y,
            width=width,
            height=232,
            children=[
                DesignNode(
                    id=f"{node_id}-img",
                    name="card-image",
                    type=DesignNodeType.IMAGE,
                    x=x,
                    y=y,
                    width=width,
                    height=116,
                )
            ],
        )

    def test_groups_near_y_and_orders_by_x(self) -> None:
        """Starbucks shape: same visual row, y differs by 6px, right card first."""
        from app.design_sync.figma.layout_analyzer import _peel_rows

        right = self._card("right", x=300, y=4341)
        left = self._card("left", x=0, y=4347)
        rows = _peel_rows([right, left])
        assert len(rows) == 1
        assert [g.id for g in rows[0]] == ["left", "right"]

    def test_splits_distinct_rows(self) -> None:
        from app.design_sync.figma.layout_analyzer import _peel_rows

        a = self._card("a", x=0, y=100)
        b = self._card("b", x=300, y=100)
        c = self._card("c", x=0, y=500)
        rows = _peel_rows([c, b, a])
        assert [[g.id for g in row] for row in rows] == [["a", "b"], ["c"]]

    def test_singleton_row_gets_no_row_id(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Stacked grandkids (one per row) surface without a peel_row_id."""
        from app.core.config import get_settings
        from app.design_sync.figma.layout_analyzer import (
            NamingConvention,
            _expand_container_wrappers,
        )

        monkeypatch.setattr(get_settings().design_sync, "semantic_peel_enabled", True)
        stacked = DesignNode(
            id="wrapS",
            name="mj-wrapper",
            type=DesignNodeType.FRAME,
            x=0,
            y=0,
            width=600,
            height=600,
            fill_color="#AA1733",
            children=[
                DesignNode(
                    id="secS",
                    name="mj-section",
                    type=DesignNodeType.FRAME,
                    x=0,
                    y=0,
                    width=600,
                    height=560,
                    children=[
                        self._card("top", x=0, y=0),
                        self._card("bottom", x=0, y=300),
                    ],
                )
            ],
        )
        expanded = _expand_container_wrappers([stacked], NamingConvention.MJML)
        by_id = {node.id: row_id for node, _, _, row_id in expanded}
        assert by_id == {"top": None, "bottom": None}


class TestButtonBoxGeometryCapture:
    """Track G · G3 — ``_walk_for_buttons`` captures the button frame's
    auto-layout padding onto ``ButtonElement`` and normalizes an absent Figma
    ``cornerRadius`` (None) to a square ``0.0`` rather than leaving it None.
    """

    @staticmethod
    def _button_node(
        *,
        corner_radius: float | None,
        padding: tuple[float, float, float, float] = (5.0, 10.0, 5.0, 10.0),
    ) -> DesignNode:
        return DesignNode(
            id="btn",
            name="button-cta",
            type=DesignNodeType.FRAME,
            x=0,
            y=0,
            width=200,
            height=48,
            fill_color="#4e3092",
            corner_radius=corner_radius,
            padding_top=padding[0],
            padding_right=padding[1],
            padding_bottom=padding[2],
            padding_left=padding[3],
            children=[
                DesignNode(
                    id="btn-text",
                    name="label",
                    type=DesignNodeType.TEXT,
                    x=10,
                    y=10,
                    width=180,
                    height=28,
                    text_content="Shop now",
                ),
            ],
        )

    def test_padding_captured_and_absent_radius_becomes_square(self) -> None:
        results: list[ButtonElement] = []
        _walk_for_buttons(self._button_node(corner_radius=None), results)
        assert len(results) == 1
        btn = results[0]
        assert (btn.padding_top, btn.padding_right, btn.padding_bottom, btn.padding_left) == (
            5.0,
            10.0,
            5.0,
            10.0,
        )
        # Absent Figma radius (None) is a square frame → normalized to 0.0.
        assert btn.border_radius == 0.0

    def test_explicit_radius_survives_capture(self) -> None:
        results: list[ButtonElement] = []
        _walk_for_buttons(
            self._button_node(corner_radius=25.0, padding=(12.0, 20.0, 12.0, 20.0)), results
        )
        assert len(results) == 1
        assert results[0].border_radius == 25.0
        assert results[0].padding_right == 20.0


_C6_STRUCTURE = Path(__file__).resolve().parents[3] / "data" / "debug" / "6" / "structure.json"


@pytest.mark.skipif(not _C6_STRUCTURE.exists(), reason="data/debug/6 fixture not present")
class TestContentGroupContentOrder:
    """F5 — ContentGroup carries its design-order node ids (real c6 data)."""

    def test_c6_section_1470_groups_carry_content_order(self) -> None:
        layout = analyze_layout(load_structure_from_json(_C6_STRUCTURE))
        section = next(s for s in layout.sections if s.node_id == "2833:1470")
        orders = [g.content_order for g in section.child_content_groups]
        assert orders == [("2833:1472",), ("2833:1474",)]
