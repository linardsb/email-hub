"""DSL tree builder, through ``EmailDesignDocument.from_legacy(with_body=True)`` (CE-19).

Expected values come from ``docs/architecture/dsl-compiler.md`` S1-S3, or by hand
from the Figma-shaped input tree beside them. The tree helpers at the top are
shared with the compiler and converter tests.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from lxml import html as lxml_html

from app.design_sync.diagnose.report import load_structure_from_json, load_tokens_from_json
from app.design_sync.dsl.builder import build_body
from app.design_sync.dsl.nodes import (
    AnyNode,
    BodyNode,
    ButtonNode,
    ColumnNode,
    DividerNode,
    DslWarning,
    HorizontalAlign,
    ImageNode,
    RawNode,
    SectionNode,
    SpacerNode,
    TextNode,
    TextRole,
    WrapperNode,
)
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.fidelity_gate import DEBUG_DIR
from app.design_sync.figma.layout_analyzer import analyze_layout
from app.design_sync.figma.tree_normalizer import normalize_tree
from app.design_sync.protocol import (
    DesignFileStructure,
    DesignNode,
    DesignNodeType,
    ExtractedTokens,
)

GOLDEN = Path(__file__).parent / "golden" / "maap_body.json"
CASES = ["5", "6", "7", "8", "9", "10", "reframe"]
# Over 30 characters, so the analyser never reads a small painted frame as a button.
COPY = "A sentence long enough not to be a button"
Box = tuple[float, float, float, float]
BAND: Box = (0, 0, 600, 200)

# ── Figma-shaped input ──────────────────────────────────────────────


def frame(node_id: str, box: Box, *children: DesignNode, **props: Any) -> DesignNode:
    """A VERTICAL, FILL-wide frame at absolute ``(x, y, width, height)``."""
    values: dict[str, Any] = {
        "name": node_id,
        "type": DesignNodeType.FRAME,
        "layout_mode": "VERTICAL",
        "layout_sizing_horizontal": "FILL",
        **props,
    }
    x, y, width, height = box
    return DesignNode(
        id=node_id, x=x, y=y, width=width, height=height, children=list(children), **values
    )


def row(node_id: str, box: Box, *children: DesignNode, **props: Any) -> DesignNode:
    return frame(node_id, box, *children, **{"layout_mode": "HORIZONTAL", **props})


def text(node_id: str, box: Box, content: str = COPY, **props: Any) -> DesignNode:
    values: dict[str, Any] = {
        "type": DesignNodeType.TEXT,
        "layout_mode": None,
        "text_content": content,
        "text_color": "#000000",
        "font_family": "Inter",
        "font_size": 16.0,
        **props,
    }
    return frame(node_id, box, **values)


def image(node_id: str, box: Box, **props: Any) -> DesignNode:
    values = {"type": DesignNodeType.IMAGE, "layout_mode": None, "image_ref": "ref", **props}
    return frame(node_id, box, **values)


def rule(node_id: str, box: Box, **props: Any) -> DesignNode:
    """A zero-height stroked line."""
    values = {
        "type": DesignNodeType.VECTOR,
        "layout_mode": None,
        "stroke_color": "#ABCDEF",
        "stroke_weight": 1.0,
        **props,
    }
    return frame(node_id, box, **values)


def button(node_id: str, box: Box, label: str = "Shop now", **props: Any) -> DesignNode:
    """A HUG button with 20px side and 10px top and bottom padding."""
    x, y, width, height = box
    values: dict[str, Any] = {
        "name": "button",
        "fill_color": "#FF0000",
        "layout_sizing_horizontal": "HUG",
        "padding_top": 10.0,
        "padding_right": 20.0,
        "padding_bottom": 10.0,
        "padding_left": 20.0,
        **props,
    }
    return row(
        node_id,
        box,
        text(f"{node_id}-label", (x + 20, y + 10, width - 40, height - 20), label),
        **values,
    )


def pads(top: float, right: float, bottom: float, left: float) -> dict[str, float]:
    return {
        "padding_top": top,
        "padding_right": right,
        "padding_bottom": bottom,
        "padding_left": left,
    }


def in_column(*children: DesignNode, **props: Any) -> DesignNode:
    """band > row > one column holding ``children``; ``props`` go on the column."""
    return frame("band", BAND, row("row", BAND, frame("col", BAND, *children, **props)))


def columns(
    *cells: tuple[float, float, str], width: float = 552, side: float = 24, **props: Any
) -> DesignNode:
    """A padded band around one row; each cell is ``(x inside the row, width, sizing)``."""
    cols = [
        frame(
            f"c{i}",
            (side + x, 20, w, 80),
            text(f"t{i}", (side + x, 20, w, 80)),
            layout_sizing_horizontal=sizing,
        )
        for i, (x, w, sizing) in enumerate(cells)
    ]
    return frame(
        "band",
        (0, 0, width + 2 * side, 120),
        row("row", (side, 20, width, 80), *cols, **props),
        **pads(20, side, 20, side),
    )


def column_sections(*cols: DesignNode, **props: Any) -> DesignNode:
    """A band whose one row holds a section per column; ``props`` go on the row."""
    return frame(
        "band", BAND, row("row", BAND, *cols, name="mj-section", **props), name="mj-wrapper"
    )


def structure(*bands: DesignNode, width: float = 600) -> DesignFileStructure:
    """The bands in one canvas, plus a last band: a lone band would be unwrapped."""
    last_box = (0, 5000, width, 100)
    last = frame("last", last_box, text("last-text", last_box, f"Last. {COPY}"))
    canvas = frame("canvas", (0, 0, width, 5100), *bands, last)
    page = DesignNode(id="page", name="Page", type=DesignNodeType.PAGE, children=[canvas])
    return DesignFileStructure(file_name="t.fig", pages=[page])


def document(
    *bands: DesignNode, width: float = 600, config: dict[str, Any] | None = None
) -> EmailDesignDocument:
    return EmailDesignDocument.from_legacy(
        structure(*bands, width=width), ExtractedTokens(), connection_config=config, with_body=True
    )


@cache
def case_structure(case: str) -> DesignFileStructure:
    return normalize_tree(load_structure_from_json(DEBUG_DIR / case / "structure.json"))[0]


@cache
def case_document(case: str) -> EmailDesignDocument:
    return EmailDesignDocument.from_legacy(
        load_structure_from_json(DEBUG_DIR / case / "structure.json"),
        load_tokens_from_json(DEBUG_DIR / case / "tokens.json"),
        with_body=True,
    )


# ── Reading the tree ────────────────────────────────────────────────


def warnings_for(*bands: DesignNode, width: float = 600) -> Counter[tuple[str, str]]:
    """``(code, node id)`` of the builder's warnings, which a document only logs."""
    doc = document(*bands, width=width)
    tree, _ = normalize_tree(structure(*bands, width=width))
    body, warnings = build_body(
        tree, analyze_layout(tree).sections, container_width=doc.layout.container_width
    )
    assert body == doc.body
    return Counter((w.code, w.node_id) for w in warnings if not w.node_id.startswith("last"))


def tree_of(*bands: DesignNode, width: float = 600) -> tuple[BodyNode, ...]:
    """The document's tree for ``bands``, each of them one analyser section."""
    doc = document(*bands, width=width)
    assert [s.id for s in doc.sections] == [*(b.id for b in bands), "last"]
    return doc.body[: len(bands)]


def walk(nodes: Sequence[AnyNode]) -> Iterator[AnyNode]:
    for node in nodes:
        yield node
        if isinstance(node, WrapperNode | SectionNode | ColumnNode):
            yield from walk(node.children)


def find[N: AnyNode](nodes: Sequence[AnyNode], kind: type[N], node_id: str = "") -> N:
    """The only node of ``kind``, or the one with ``node_id``."""
    found = [n for n in walk(nodes) if isinstance(n, kind) and node_id in ("", n.id)]
    assert len(found) == 1, [(n.type, n.id) for n in walk(nodes)]
    return found[0]


def column_children(*children: DesignNode, **props: Any) -> list[AnyNode]:
    return list(find(tree_of(in_column(*children, **props)), ColumnNode, "col").children)


def cell_texts(markup: str) -> list[str]:
    """Text of every innermost table cell; comments (VML repeats labels) left out."""
    root = lxml_html.fragment_fromstring(markup, create_parent="div")
    cells = [td for td in root.iter("td") if td.find(".//td") is None]
    for br in list(root.iter("br")):
        br.tail = f" {br.tail or ''}"
    texts = ["".join(str(t) for t in td.xpath(".//text()")) for td in cells]
    return [" ".join(t.split()) for t in texts if t.strip()]


# ── T1: the reviewed maap tree ──────────────────────────────────────


def test_maap_tree_equals_the_reviewed_golden() -> None:
    assert [n.to_json() for n in case_document("5").body] == json.loads(GOLDEN.read_text())


# ── T2: flattening rules FR1-FR6 ────────────────────────────────────


def test_fr1_leaf_under_a_band_gets_an_implicit_column() -> None:
    band = frame("band", BAND, text("t", (0, 0, 600, 50)))
    (wrapper,) = tree_of(band)
    assert isinstance(wrapper, WrapperNode)
    (section,) = wrapper.children
    assert isinstance(section, SectionNode)
    (column,) = section.children
    assert isinstance(column, ColumnNode)
    assert column.width == 600
    assert [c.id for c in column.children] == ["t"]
    assert warnings_for(band) == {("dsl.implicit_column", "t"): 1}


def test_fr2_vertical_frame_is_hoisted_with_its_padding_and_spacing() -> None:
    inner = frame(
        "inner",
        (0, 40, 600, 74),
        text("b", (30, 50, 540, 20)),
        text("c", (30, 78, 540, 20), font_size=30.0),
        item_spacing=8.0,
        **pads(10, 30, 6, 30),
    )
    first = text("a", (0, 0, 600, 20))
    leaves = column_children(first, inner, item_spacing=20.0)
    # b: the column's 20 plus the frame's top 10; c: the frame's spacing 8 and bottom 6.
    assert [(n.id, n.padding) for n in leaves if isinstance(n, TextNode)] == [
        ("a", None),
        ("b", (30, 30, 0, 30)),
        ("c", (8, 30, 6, 30)),
    ]
    assert warnings_for(in_column(first, inner, item_spacing=20.0)) == {
        ("dsl.frame_hoisted", "inner"): 1
    }


def test_fr2_row_with_one_visible_child_is_hoisted() -> None:
    hidden = text("h", (0, 60, 600, 20), visible=False)
    inner = row("inner", (0, 0, 600, 36), text("a", (0, 10, 600, 20)), hidden, **pads(10, 0, 6, 0))
    (leaf,) = column_children(inner)
    assert isinstance(leaf, TextNode)
    assert (leaf.id, leaf.padding) == ("a", (10, 0, 6, 0))


def test_fr3_third_nested_surface_loses_its_paint_only() -> None:
    inner = frame("inner", BAND, text("t", (0, 0, 600, 50)), fill_color="#CCCCCC")
    column = frame("col", BAND, inner, fill_color="#BBBBBB")
    band = frame("band", BAND, row("card", BAND, column, fill_color="#AAAAAA"))
    tree = tree_of(band)
    card_style, column_style = (
        find(tree, SectionNode, "card").style,
        find(tree, ColumnNode, "col").style,
    )
    assert card_style is not None
    assert card_style.background_color == "#aaaaaa"
    assert column_style is not None
    assert column_style.background_color == "#bbbbbb"
    assert find(tree, TextNode).id == "t"
    assert "#cccccc" not in json.dumps([n.to_json() for n in tree])
    assert warnings_for(band)["dsl.surface_depth_exceeded", "inner"] == 1


def test_fr3_a_fill_equal_to_the_painted_ancestor_is_no_surface() -> None:
    inner = frame("inner", BAND, text("t", (0, 0, 600, 50)), fill_color="#BBBBBB")
    column = frame("col", BAND, inner, fill_color="#BBBBBB")
    band = frame("band", BAND, row("card", BAND, column, fill_color="#AAAAAA"))
    assert warnings_for(band)["dsl.surface_depth_exceeded", "inner"] == 0


def test_fr4_band_in_band_merges_and_the_inner_paint_moves_to_the_section() -> None:
    inner = frame(
        "inner",
        (20, 20, 560, 160),
        text("t", (30, 40, 540, 50)),
        fill_color="#445566",
        **pads(20, 10, 20, 10),
    )
    outer = frame("band", BAND, inner, fill_color="#112233", **pads(20, 20, 20, 20))
    (wrapper,) = tree_of(outer)
    assert isinstance(wrapper, WrapperNode)
    assert wrapper.style is not None
    assert wrapper.style.background_color == "#112233"
    assert wrapper.style.padding == (20, 20, 20, 20)
    (section,) = wrapper.children
    assert isinstance(section, SectionNode)
    assert section.style is not None
    assert section.style.background_color == "#445566"
    assert section.style.padding == (20, 10, 20, 10)
    assert find([section], ColumnNode).width == 540
    assert warnings_for(outer)["dsl.wrapper_merged", "inner"] == 1


@pytest.mark.parametrize("layout", ["VERTICAL", None])
def test_fr4_section_that_is_itself_a_band_keeps_its_id(layout: str | None) -> None:
    """Dissolving it would lose the analyser's id, and the compiler would raise."""
    band = _merged_bands("#112233", "#FFEEDD")
    rows = band.children[0].children
    rows[0] = replace(rows[0], layout_mode=layout)
    doc = document(band)
    assert [s.id for s in doc.sections] == ["r0", "r1", "last"]
    assert [n.id for n in find(doc.body, WrapperNode, "outer").children] == ["r0", "r1"]


def _merged_bands(
    outer_fill: str | None, card_fill: str | None, radius: float | None = None
) -> DesignNode:
    """Outer band > inner band (10px padding) > two rows, 12px apart, each its own section."""
    rows = [
        row(
            f"r{i}",
            (30, y, 540, 70),
            frame(f"c{i}", (30, y, 540, 70), text(f"t{i}", (30, y, 540, 70)), name="mj-column"),
            name="mj-section",
            fill_color=card_fill,
        )
        for i, y in enumerate((30, 112))
    ]
    inner = frame(
        "inner",
        (20, 20, 560, 172),
        *rows,
        name="mj-wrapper",
        fill_color="#445566",
        corner_radius=radius,
        item_spacing=12.0,
        **pads(10, 10, 10, 10),
    )
    return frame(
        "outer",
        (0, 0, 600, 212),
        inner,
        name="mj-wrapper",
        fill_color=outer_fill,
        **pads(20, 20, 20, 20),
    )


def test_fr4_merged_band_keeps_its_sections_paint_and_padding() -> None:
    doc = document(_merged_bands("#112233", None))
    assert [s.id for s in doc.sections] == ["r0", "r1", "last"]
    wrapper = find(doc.body, WrapperNode, "outer")
    sections = [n for n in wrapper.children if isinstance(n, SectionNode)]
    # The inner band's padding goes around the pair; its spacing on the second.
    assert [(n.id, n.style.background_color, n.style.padding) for n in sections if n.style] == [
        ("r0", "#445566", (10, 10, 0, 10)),
        ("r1", "#445566", (12, 10, 10, 10)),
    ]


def test_fr4_merged_band_reports_its_radius() -> None:
    counts = warnings_for(_merged_bands("#112233", None, radius=16.0))
    assert counts["dsl.paint_dropped", "inner"] == 1


def test_fr4_card_painting_over_the_merged_band_is_reported() -> None:
    """The cards' fill now covers the inner band's 10px sides, so its own fill is gone."""
    counts = warnings_for(_merged_bands(None, "#FFEEDD"))
    lost = {"dsl.surface_widened", "dsl.paint_dropped"}
    assert {node_id for code, node_id in counts if code in lost} & {"inner", "r0", "r1"}


# ── T3: FR5, a row inside a column ──────────────────────────────────


def test_fr5_row_of_leaf_and_vertical_cell_is_one_raw_row() -> None:
    stack = frame(
        "v",
        (200, 0, 400, 100),
        text("b", (200, 0, 400, 50), "B <b> & more"),
        text("c", (200, 50, 400, 50), "C", font_size=30.0),
    )
    # Frames with one child unwrap first.
    lone = row("lone", (0, 0, 200, 100), text("a", (0, 0, 200, 100), "A"))
    inner = row("inner", (0, 0, 600, 100), lone, stack)
    (raw,) = column_children(inner)
    assert isinstance(raw, RawNode)
    assert (raw.id, raw.reason) == ("inner", "dsl.row_in_column_raw")
    assert cell_texts(raw.html) == ["A", "B <b> & more", "C"]
    table = lxml_html.fragment_fromstring(raw.html)
    outer_row = table.xpath("./tr | ./tbody/tr")
    assert len(outer_row) == 1
    assert len(outer_row[0].xpath("./td")) == 2
    assert not list(table.iter("div", "p"))
    assert warnings_for(in_column(inner))["dsl.row_in_column_raw", "inner"] == 1


def test_fr5_cell_holds_a_rule_and_an_empty_frame() -> None:
    stack = frame(
        "v",
        (300, 0, 300, 100),
        rule("line", (300, 0, 300, 0), stroke_weight=3.0),
        frame("gap", (300, 0, 300, 16)),
        text("b", (300, 16, 300, 40)),
    )
    (raw,) = column_children(row("inner", BAND, text("a", (0, 0, 300, 100)), stack))
    assert isinstance(raw, RawNode)
    assert "border-top:3px solid #abcdef" in raw.html
    assert 'height="16"' in raw.html
    assert ":-" not in raw.html


def test_fr5_row_nested_in_a_cell_stacks_the_children() -> None:
    nested = row(
        "nested",
        (200, 50, 400, 50),
        text("c", (200, 50, 200, 50), "C"),
        text("d", (400, 50, 200, 50), "D"),
    )
    stack = frame("v", (200, 0, 400, 100), text("b", (200, 0, 400, 50)), nested)
    outer = row("outer", (0, 0, 600, 100), text("a", (0, 0, 200, 100)), stack)
    leaves = column_children(outer)
    assert [(n.type.value, n.id) for n in leaves] == [
        ("text", "a"),
        ("text", "b"),
        ("raw", "nested"),
    ]
    counts = warnings_for(in_column(outer))
    assert counts["dsl.row_in_column_stacked", "outer"] == 1
    assert counts["dsl.row_in_column_raw", "outer"] == 0


def test_fr5_row_carries_its_own_padding_and_the_item_spacing() -> None:
    inner = row(
        "inner",
        (20, 40, 560, 60),
        text("a", (30, 50, 200, 40)),
        text("b", (230, 50, 340, 40)),
        **pads(10, 10, 10, 10),
    )
    leaves = column_children(
        text("t", (20, 0, 560, 20)), inner, item_spacing=20.0, padding_left=20.0, padding_right=20.0
    )
    assert isinstance(leaves[1], RawNode)
    # top: 20 spacing + 10; sides: 20 to the column edge + 10.
    assert leaves[1].padding == (30, 30, 10, 30)


# ── FR6 ─────────────────────────────────────────────────────────────


def test_fr6_overlapping_child_is_dropped() -> None:
    group = frame(
        "group",
        BAND,
        text("a", (0, 0, 300, 100)),
        text("b", (50, 40, 300, 100), font_size=30.0),
        type=DesignNodeType.GROUP,
        layout_mode=None,
    )
    assert [n.id for n in column_children(group)] == ["a"]
    assert warnings_for(in_column(group))["dsl.overlap", "b"] == 1


def test_fr6_absolutely_positioned_child_is_dropped() -> None:
    floating = text("b", (0, 150, 600, 50), font_size=30.0, layout_positioning="ABSOLUTE")
    children = (text("a", (0, 0, 600, 100)), floating)
    assert [n.id for n in column_children(*children)] == ["a"]
    assert warnings_for(in_column(*children)) == {("dsl.overlap", "b"): 1}


def test_fr6_text_over_a_covering_image_follows_it_and_is_reported() -> None:
    free = frame("free", BAND, image("i", BAND), text("t", (20, 30, 300, 50)), layout_mode=None)
    assert [n.id for n in column_children(free)] == ["i", "t"]
    assert "dsl.overlap" in {code for code, _ in warnings_for(in_column(free))}


@pytest.mark.parametrize("badge_first", [True, False])
def test_fr6_absolute_badge_in_a_stacked_row_is_reported_once(badge_first: bool) -> None:
    """The row is read as cells, then again as a stack: the badge's cell may come first."""
    badge_x, nested_x = (0, 300) if badge_first else (300, 0)
    nested = row(
        "nested",
        (nested_x, 50, 300, 50),
        text("b", (nested_x, 50, 150, 50)),
        text("c", (nested_x + 150, 50, 150, 50)),
    )
    badge = text(
        "badge", (badge_x + 200, 0, 50, 20), "New", font_size=9.0, layout_positioning="ABSOLUTE"
    )
    cells = [
        frame("x", (badge_x, 0, 300, 100), text("d", (badge_x, 0, 300, 50)), badge),
        frame("y", (nested_x, 0, 300, 100), text("a", (nested_x, 0, 300, 50)), nested),
    ]
    outer = row("outer", (0, 0, 600, 100), *(cells if badge_first else reversed(cells)))
    counts = warnings_for(in_column(outer))
    assert counts["dsl.row_in_column_stacked", "outer"] == 1
    assert {key: n for key, n in counts.items() if key[0] == "dsl.overlap"} == {
        ("dsl.overlap", "badge"): 1
    }


def test_bands_follow_their_y_order_not_their_layer_order() -> None:
    low = frame("low", (0, 300, 600, 100), text("b", (0, 300, 600, 100)))
    high = frame("high", (0, 0, 600, 100), text("a", (0, 0, 600, 100)))
    assert [n.id for n in document(low, high).body] == ["high", "low", "last"]


# ── Losses are never silent (S2) ────────────────────────────────────


@pytest.mark.parametrize(
    ("band", "code", "node_id"),
    [
        pytest.param(
            in_column(frame("in", BAND, text("t", (0, 0, 600, 50)), fill_color="#CCCCCC")),
            "dsl.paint_dropped",
            "in",
            id="fill of a hoisted frame",
        ),
        pytest.param(
            in_column(text("t", (0, 0, 600, 50)), stroke_color="#FF0000", stroke_weight=2.0),
            "dsl.paint_dropped",
            "col",
            id="container stroke",
        ),
        pytest.param(
            frame("band", BAND, text("t", (0, 0, 600, 50)), image_ref="ref"),
            "dsl.paint_dropped",
            "band",
            id="background image",
        ),
        pytest.param(
            in_column(text("t", (0, 0, 600, 50)), rule("v", (0, 60, 600, 0), stroke_color=None)),
            "dsl.node_dropped",
            "v",
            id="unstroked vector",
        ),
        pytest.param(
            frame(
                "band",
                BAND,
                row(
                    "b",
                    (0, 0, 120, 40),
                    text("label", (20, 10, 60, 20), "Shop"),
                    rule("arrow", (90, 10, 20, 20), name="icon"),
                    name="button",
                    fill_color="#FF0000",
                ),
                text("t", (0, 40, 600, 50)),
            ),
            "dsl.button_icon_dropped",
            "b",
            id="button icon",
        ),
        pytest.param(
            frame(
                "band",
                BAND,
                row("r1", (0, 0, 600, 90), text("a", (0, 0, 600, 90)), fill_color="#ABCDEF"),
                row("r2", (0, 110, 600, 90), text("b", (0, 110, 600, 90)), fill_color="#ABCDEF"),
                item_spacing=20.0,
            ),
            "dsl.gap_on_surface",
            "r2",
            id="spacing before a painted card",
        ),
        pytest.param(
            frame(
                "band",
                BAND,
                row(
                    "card",
                    (100, 0, 400, 200),
                    text("t", (100, 0, 400, 50)),
                    fill_color="#ABCDEF",
                    layout_sizing_horizontal="FIXED",
                ),
                fill_color="#112233",
                counter_axis_align="center",
            ),
            "dsl.surface_widened",
            "card",
            id="card narrower than its band",
        ),
    ],
)
def test_loss_is_reported(band: DesignNode, code: str, node_id: str) -> None:
    assert warnings_for(band)[code, node_id] == 1


# ── T4: column widths (S3) ──────────────────────────────────────────

FILL, FIXED, HUG = "FILL", "FIXED", "HUG"


def _widths(band: DesignNode, width: float = 600) -> list[int | None]:
    section = find(tree_of(band, width=width), SectionNode, "row")
    return [c.width for c in section.children if isinstance(c, ColumnNode)]


@pytest.mark.parametrize(
    ("cells", "expected"),
    [
        ([(0, 272, FILL), (272, 8, FIXED), (280, 272, FILL)], [272, 8, 272]),
        ([(0, 140, FIXED), (140, 145, FIXED), (285, 267, FILL)], [140, 145, 267]),
        ([(0, 90, HUG), (90, 462, FILL)], [90, 462]),
    ],
)
def test_columns_keep_fixed_widths_and_fill_the_rest(
    cells: list[tuple[float, float, str]], expected: list[int]
) -> None:
    assert _widths(columns(*cells)) == expected


def test_last_fill_column_takes_the_odd_pixel() -> None:
    band = columns((0, 300.5, FILL), (300.5, 300.5, FILL), width=601, side=0)
    assert _widths(band, width=601) == [300, 301]


@pytest.mark.parametrize(
    ("band", "inner"),
    [
        pytest.param(
            columns((0, 266, FILL), (286, 266, FILL), item_spacing=20.0), 552, id="gap 20"
        ),
        pytest.param(
            columns(
                (0, 190, FILL),
                (205, 190, FILL),
                (410, 190, FILL),
                width=600,
                side=0,
                item_spacing=15.0,
            ),
            600,
            id="odd gap, three columns",
        ),
        pytest.param(columns((0, 100, FIXED), (100, 100, FIXED)), 552, id="slack, default"),
        pytest.param(
            columns((0, 100, FIXED), (100, 100, FIXED), primary_axis_align="start"),
            552,
            id="slack, start",
        ),
        pytest.param(
            columns((176, 100, FIXED), (276, 100, FIXED), primary_axis_align="center"),
            552,
            id="slack, centre",
        ),
        pytest.param(
            columns((352, 100, FIXED), (452, 100, FIXED), primary_axis_align="end"),
            552,
            id="slack, end",
        ),
        pytest.param(
            columns((0, 100, FIXED), (452, 100, FIXED), primary_axis_align="space-between"),
            552,
            id="space between",
        ),
    ],
)
def test_columns_sit_where_figma_put_them(band: DesignNode, inner: int) -> None:
    """Side padding plus widths fill the row; each content box keeps its Figma x and width."""
    figma_row = band.children[0]
    section = find(tree_of(band), SectionNode, "row")
    assert section.style is not None
    _, right, _, x = section.style.padding or (0, 0, 0, 0)
    boxes: list[tuple[int, int]] = []
    for column in section.children:
        assert isinstance(column, ColumnNode)
        assert column.width is not None
        assert column.style is not None
        pad = column.style.padding or (0, 0, 0, 0)
        boxes.append((x + pad[3], column.width - pad[1] - pad[3]))
        x += column.width
    assert x + right == inner
    assert figma_row.x is not None
    expected = [(c.x - figma_row.x, c.width) for c in figma_row.children if c.x is not None]
    assert boxes == expected


def test_a_gap_is_split_into_the_neighbours_padding() -> None:
    tree = tree_of(columns((0, 266, FILL), (286, 266, FILL), item_spacing=20.0))
    styles = [find(tree, ColumnNode, c).style for c in ("c0", "c1")]
    assert [s.padding for s in styles if s] == [(0, 10, 0, 0), (0, 0, 0, 10)]


def test_slack_goes_to_the_side_the_row_is_not_aligned_to() -> None:
    band = columns((176, 100, FIXED), (276, 100, FIXED), primary_axis_align="center")
    style = find(tree_of(band), SectionNode, "row").style
    assert style is not None
    assert style.padding == (0, 176, 0, 176)


def test_fixed_columns_wider_than_the_section_are_scaled_with_a_warning() -> None:
    band = columns((0, 400, FIXED), (400, 400, FIXED))
    assert _widths(band) == [276, 276]
    assert warnings_for(band)["dsl.columns_scaled", "row"] == 1


@pytest.mark.parametrize("padded", ["band", "row"])
def test_side_space_wider_than_the_container_is_dropped_with_a_warning(padded: str) -> None:
    """A 1440px frame with 420px sides: the container stops at 800px, under their 840px."""
    sides = pads(0, 420, 0, 420)
    box = (420, 0, 600, 200)
    inner = frame("col", box, text("t", box))
    full = (0, 0, 1440, 200)
    band = (
        frame("band", full, row("row", box, inner), **sides)
        if padded == "band"
        else frame("band", full, row("row", full, inner, **sides))
    )
    assert document(band, width=1440).layout.container_width == 800
    assert _widths(band, width=1440) == [800]
    assert warnings_for(band, width=1440)["dsl.columns_scaled", padded] == 1


def test_configured_container_width_reaches_the_columns() -> None:
    band = columns((0, 272, FILL), (272, 8, FIXED), (280, 272, FILL))
    doc = document(band, config={"container_width": 640})
    section = find(doc.body, SectionNode, "row")
    # 640 - 2 x 24 = 592; (592 - 8) / 2 = 292.
    assert [c.width for c in section.children if isinstance(c, ColumnNode)] == [292, 8, 292]
    assert find(doc.body, ColumnNode, "last-text/column").width == 640


# ── T5: surfaces ────────────────────────────────────────────────────


def test_column_fill_and_radius_land_on_the_column() -> None:
    left = frame(
        "left",
        (0, 0, 300, 200),
        text("a", (0, 0, 300, 50)),
        fill_color="#FF0000",
        corner_radius=12.0,
    )
    right = frame(
        "right",
        (300, 0, 300, 200),
        text("b", (300, 0, 300, 50)),
        fill_color="#00FF00",
        corner_radii=(1.0, 2.0, 3.0, 4.0),
    )
    tree = tree_of(frame("band", BAND, row("row", BAND, left, right)))
    styles = [find(tree, ColumnNode, c).style for c in ("left", "right")]
    assert [(s.background_color, s.radius) for s in styles if s] == [
        ("#ff0000", 12),
        ("#00ff00", (1, 2, 3, 4)),
    ]


def test_card_on_a_band_is_a_wrapper_around_a_section() -> None:
    card = row(
        "card",
        (24, 20, 552, 160),
        frame("col", (24, 20, 552, 160), text("t", (24, 20, 552, 50))),
        fill_color="#FFEEDD",
        corner_radius=16.0,
    )
    (wrapper,) = tree_of(frame("band", BAND, card, fill_color="#112233", **pads(20, 24, 20, 24)))
    assert isinstance(wrapper, WrapperNode)
    assert wrapper.style is not None
    assert (wrapper.style.background_color, wrapper.style.padding) == ("#112233", (20, 24, 20, 24))
    (section,) = wrapper.children
    assert isinstance(section, SectionNode)
    assert section.style is not None
    assert (section.style.background_color, section.style.radius) == ("#ffeedd", 16)


# ── Values (S3) ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("band_fill", "fill", "expected"),
    # 0.2 x 255 = 51 = 0x33 over black; 0.8 x 255 = 204 = 0xcc of the white body left.
    [("#000000", "#FFFFFF", "#333333"), (None, "#000000", "#cccccc")],
    ids=["over the painted band", "over the white body"],
)
def test_opacity_blends_a_fill_with_what_is_behind_it(
    band_fill: str | None, fill: str, expected: str
) -> None:
    column = frame("col", BAND, text("t", (0, 0, 600, 50)), fill_color=fill)
    band = frame("band", BAND, row("row", BAND, column, opacity=0.2), fill_color=band_fill)
    style = find(tree_of(band), ColumnNode, "col").style
    assert style is not None
    assert style.background_color == expected
    assert warnings_for(band)["dsl.alpha_blended", "col"] == 1


def test_opacity_blends_text_colour() -> None:
    white = text("t", (0, 0, 600, 50), text_color="#FFFFFF")
    band = frame("band", BAND, frame("group", BAND, white, opacity=0.2), fill_color="#000000")
    assert find(tree_of(band), TextNode).text.color == "#333333"
    assert warnings_for(band)["dsl.alpha_blended", "t"] == 1


def test_button_opacity_blends_its_label_but_not_its_own_fill() -> None:
    """The parser blended the fill (red at 50%), not the black label inside the frame."""
    cta = button("b", (0, 0, 140, 40), fill_color="#FF8080", opacity=0.5)
    payload = find(tree_of(in_column(cta)), ButtonNode).button
    assert (payload.fill_color, payload.text_color) == ("#ff8080", "#808080")


@pytest.mark.parametrize(
    ("weight", "above", "below", "expected"),
    # (top, thickness, bottom): the stroke comes off the space above, then the space below.
    [
        pytest.param(1.0, 10, 10, (9, 1, 10), id="1px"),
        pytest.param(3.0, 10, 10, (7, 3, 10), id="3px"),
        pytest.param(1.6, 10, 10, (8, 2, 10), id="rounded thickness"),
        pytest.param(3.0, 1, 10, (0, 3, 8), id="1px above, 2px from below"),
        pytest.param(3.0, 0, 10, (0, 3, 7), id="nothing above"),
        pytest.param(3.0, 0, 0, (0, 3, 0), id="no space on either side"),
    ],
)
def test_divider_stroke_comes_off_the_space_around_the_line(
    weight: float, above: int, below: int, expected: tuple[int, int, int]
) -> None:
    height = above + below
    line = row(
        "d",
        (0, 0, 600, height),
        rule("v", (0, above, 600, 0), stroke_weight=weight),
        **pads(above, 0, below, 0),
    )
    divider = column_children(line, text("t", (0, height, 600, 50)))[0]
    assert isinstance(divider, DividerNode)
    assert (divider.color, divider.style.value) == ("#abcdef", "solid")
    top, _, bottom, _ = divider.padding or (0, 0, 0, 0)
    assert (top, divider.thickness, bottom) == expected


def test_divider_stroke_comes_off_the_item_spacing_above_it() -> None:
    _, divider, after = column_children(
        text("a", (0, 0, 600, 20)),
        rule("v", (0, 40, 600, 0), stroke_weight=3.0),
        text("b", (0, 60, 600, 20)),
        item_spacing=20.0,
    )
    assert isinstance(divider, DividerNode)
    assert isinstance(after, TextNode)
    assert (divider.padding, after.padding) == ((17, 0, 0, 0), (20, 0, 0, 0))


def test_divider_with_no_space_above_takes_the_item_spacing_below_it() -> None:
    divider, after = column_children(
        rule("v", (0, 0, 600, 0), stroke_weight=3.0),
        text("b", (0, 20, 600, 20)),
        item_spacing=20.0,
    )
    assert isinstance(divider, DividerNode)
    assert isinstance(after, TextNode)
    top, _, bottom, _ = divider.padding or (0, 0, 0, 0)
    # Figma leaves 20px between the line and the text; the 3px stroke uses some of it.
    assert after.padding is not None
    assert top + divider.thickness + bottom + after.padding[0] == 20


def test_spacing_grows_a_spacer_and_pads_the_next_leaf() -> None:
    a, gap, b = column_children(
        text("a", (0, 0, 600, 20)),
        frame("gap", (0, 40, 600, 32)),
        text("b", (0, 92, 600, 20)),
        item_spacing=20.0,
    )
    assert isinstance(gap, SpacerNode)
    assert gap.height == 52
    assert isinstance(a, TextNode)
    assert isinstance(b, TextNode)
    assert (a.padding, b.padding) == (None, (20, 0, 0, 0))


@pytest.mark.parametrize("sides", [(20, 20), (0, 0)])
def test_empty_section_is_as_tall_as_its_frame(sides: tuple[int, int]) -> None:
    empty = row("row", (0, 0, 600, 40), **pads(sides[0], 0, sides[1], 0))
    (wrapper,) = tree_of(frame("band", (0, 0, 600, 40), empty))
    assert _height(wrapper, {}) == 40


@pytest.mark.parametrize("x", [200, 100])
def test_text_without_sizing_sits_where_figma_put_it(x: int) -> None:
    """The box may be centred in its column; the words in it are left-aligned."""
    unsized = text("t", (x, 0, 200, 50), layout_sizing_horizontal=None)
    leaf = column_children(unsized, text("u", (0, 50, 600, 50), font_size=20.0))[0]
    assert isinstance(leaf, TextNode)
    assert leaf.padding == (0, 400 - x, 0, x)
    assert leaf.text.text_align in (None, "left")


def test_cells_without_sizing_keep_their_measured_width() -> None:
    cells = [
        text(i, (x, 0, w, 50), layout_sizing_horizontal=None)
        for i, x, w in (("a", 0, 200), ("b", 200, 250))
    ]
    (raw,) = column_children(row("r", (0, 0, 600, 50), *cells, layout_sizing_horizontal=None))
    assert isinstance(raw, RawNode)
    assert "nowrap" not in raw.html
    tds = lxml_html.fragment_fromstring(raw.html).findall(".//td")
    assert [td.get("width") for td in tds] == ["200", "250"]


@pytest.mark.parametrize(
    ("x", "align", "sides"),
    [
        (0, HorizontalAlign.LEFT, (0, 0)),
        (240, HorizontalAlign.CENTER, (0, 0)),
        (480, HorizontalAlign.RIGHT, (0, 0)),
        (100, HorizontalAlign.LEFT, (0, 100)),
    ],
)
def test_hug_button_keeps_its_place(x: int, align: HorizontalAlign, sides: tuple[int, int]) -> None:
    leaf = column_children(button("b", (x, 0, 120, 40)), text("t", (0, 40, 600, 50)))[0]
    assert isinstance(leaf, ButtonNode)
    pad = leaf.padding or (0, 0, 0, 0)
    assert (leaf.align, (pad[1], pad[3])) == (align, sides)


def test_frame_exported_as_an_image_is_the_leaf() -> None:
    """B3: the export already holds the frame's padding, so the leaf adds none."""
    picture = row("f", (0, 0, 600, 120), image("i", (20, 10, 560, 100)), **pads(10, 20, 10, 20))
    leaf = column_children(picture, text("t", (0, 120, 600, 50)))[0]
    assert isinstance(leaf, ImageNode)
    assert (leaf.id, leaf.image.node_id, leaf.image.export_node_id) == ("i", "i", "f")
    assert (leaf.image.width, leaf.image.height, leaf.padding) == (600, 120, None)


def test_text_role_and_font_stack() -> None:
    heading, body = column_children(
        text("h", (0, 0, 600, 40), font_size=40.0, font_family="Courier New"),
        text("b", (0, 60, 600, 20), font_family="Obscura Nova"),
        text("b2", (0, 100, 600, 20), font_family="Obscura Nova"),
    )[:2]
    assert isinstance(heading, TextNode)
    assert isinstance(body, TextNode)
    assert (heading.role, heading.font_stack[0], heading.font_stack[-1]) == (
        TextRole.HEADING,
        "Courier New",
        "monospace",
    )
    assert (body.role, body.font_stack[0], body.font_stack[-1]) == (
        TextRole.BODY,
        "Obscura Nova",
        "sans-serif",
    )


# ── Left out: hidden nodes, preheader ───────────────────────────────


def test_hidden_node_is_left_out_of_a_tree_that_was_not_normalised() -> None:
    raw = structure(
        in_column(
            text("a", (0, 0, 600, 20)),
            text("h", (0, 40, 600, 20), "Hidden", visible=False),
            text("b", (0, 80, 600, 20), font_size=30.0),
        )
    )
    body, warnings = build_body(raw, analyze_layout(raw).sections)
    assert [n.id for n in walk(body) if isinstance(n, TextNode)] == ["a", "b", "last-text"]
    assert not any(isinstance(w, DslWarning) and w.node_id == "h" for w in warnings)


def test_preheader_section_is_not_in_the_tree() -> None:
    preheader = frame("pre", (0, 0, 600, 20), text("p", (0, 0, 600, 20), "Peek"), name="preheader")
    doc = document(preheader, in_column(text("t", (0, 20, 600, 50))))
    assert [s.type for s in doc.sections if s.id == "pre"] == ["preheader"]
    assert {"pre", "p"}.isdisjoint(n.id for n in walk(doc.body))
    assert [n.id for n in doc.body] == ["band", "last"]


# ── Real designs ────────────────────────────────────────────────────


def _visible(node: DesignNode, skip: set[str]) -> Iterator[DesignNode]:
    if node.visible and node.id not in skip:
        yield node
        for child in node.children:
            yield from _visible(child, skip)


@pytest.mark.parametrize("case", CASES)
def test_every_visible_text_is_in_the_tree_exactly_once(case: str) -> None:
    doc = case_document(case)
    skip = {s.id for s in doc.sections if s.type == "preheader"}
    expected = Counter(
        " ".join(node.text_content.split())
        for page in case_structure(case).pages
        for node in _visible(page, skip)
        if node.type == DesignNodeType.TEXT and node.text_content and node.text_content.strip()
    )
    got: Counter[str] = Counter()
    for node in walk(doc.body):
        if isinstance(node, TextNode):
            got[" ".join(node.text.content.split())] += 1
        elif isinstance(node, ButtonNode):
            got[" ".join(node.button.text.split())] += 1
        elif isinstance(node, RawNode):
            got.update(cell_texts(node.html))
    got.pop("", None)
    assert got == expected


def _height(node: AnyNode, figma: dict[str, DesignNode]) -> float:
    """Height the tree gives ``node``; text and raw rows take their Figma height."""
    if isinstance(node, SpacerNode):
        return node.height
    if isinstance(node, WrapperNode | SectionNode | ColumnNode):
        pad = node.style.padding if node.style else None
        heights = [_height(c, figma) for c in node.children]
        inner = max(heights) if isinstance(node, SectionNode) else sum(heights)
    else:
        pad = node.padding
        if isinstance(node, DividerNode):
            inner = node.thickness
        elif isinstance(node, ImageNode):
            inner = node.image.height or 0
        else:
            inner = figma[node.id].height or 0
    return inner + (pad[0] + pad[2] if pad else 0)


def test_maap_container_heights_equal_figma() -> None:
    figma = {node.id: node for page in case_structure("5").pages for node in _visible(page, set())}
    containers = [
        n
        for n in walk(case_document("5").body)
        if isinstance(n, WrapperNode | SectionNode | ColumnNode)
    ]
    # 9 bands, 11 rows and 20 columns in the Figma tree.
    assert len(containers) == 40
    for node in containers:
        assert _height(node, figma) == pytest.approx(figma[node.id].height, abs=1), node.id
