"""#598: a stacked text+icon link list is a ``td`` list, never a ``navigation-bar``.

The analyser records the visual rows of a section (``EmailSection.content_rows``);
the matcher swaps a stacked text+icon list to the generic ``td`` seed and no longer
folds an icon with a label from another row into a spec mini-table. Tests cover a
minimal Figma node tree (generality rule), a side-by-side control, the analyser on
real corpus data, ``_group_spec_pairs``, the document round trip and schemas, and
the production path on case 5.

New names are reached through their module object so each test fails on its own
before the implementation exists.
"""

from __future__ import annotations

import dataclasses
import itertools
import re
from typing import Any

import pytest

from app.design_sync import component_matcher, email_design_document
from app.design_sync.component_matcher import match_section
from app.design_sync.diagnose.report import load_structure_from_json, load_tokens_from_json
from app.design_sync.email_design_document import DocumentSection, EmailDesignDocument
from app.design_sync.figma import layout_analyzer
from app.design_sync.figma.layout_analyzer import (
    ColumnGroup,
    EmailSection,
    ImagePlaceholder,
    TextBlock,
    analyze_layout,
)
from app.design_sync.figma.tree_normalizer import normalize_tree
from app.design_sync.protocol import DesignFileStructure, DesignNode, DesignNodeType, StyleRun
from app.design_sync.tests.test_snapshot_regression import _DEBUG_DIR, _run_conversion

_CASE5 = _DEBUG_DIR / "5"
_CASE7 = _DEBUG_DIR / "7"
_needs_case5 = pytest.mark.skipif(
    not (_CASE5 / "structure.json").exists() or not (_CASE5 / "tokens.json").exists(),
    reason="data/debug/5 fixtures not present",
)
_needs_case7 = pytest.mark.skipif(
    not (_CASE7 / "structure.json").exists(), reason="data/debug/7 fixtures not present"
)

_LIST_SECTION = "2833:1660"
_ROW_IDS: list[tuple[str, str]] = [
    ("2833:1665", "2833:1666"),
    ("2833:1669", "2833:1670"),
    ("2833:1673", "2833:1674"),
    ("2833:1677", "2833:1678"),
    ("2833:1681", "2833:1682"),
    ("2833:1685", "2833:1686"),
]
_LABELS = ("Man", "Woman", "Accessories", "Collections", "Collaborations", "Stories")


# ── Minimal Figma node tree (generality rule) ──


def _frame(
    node_id: str,
    name: str,
    *,
    x: float = 0.0,
    y: float,
    w: float,
    h: float,
    children: list[DesignNode],
    **kw: object,
) -> DesignNode:
    return DesignNode(
        id=node_id,
        name=name,
        type=DesignNodeType.FRAME,
        x=x,
        y=y,
        width=w,
        height=h,
        children=children,
        **kw,  # type: ignore[arg-type]
    )


def _label(node_id: str, text: str, *, x: float, y: float) -> DesignNode:
    return DesignNode(
        id=node_id,
        name="mj-text",
        type=DesignNodeType.TEXT,
        x=x,
        y=y,
        width=100,
        height=46,
        text_content=text,
        text_color="#222222",
        font_family="Helvetica",
        font_size=40.0,
        font_weight=700,
        line_height_px=46.0,
        text_align="left",
    )


def _arrow(node_id: str, *, x: float, y: float) -> DesignNode:
    return DesignNode(
        id=node_id,
        name="mj-image",
        type=DesignNodeType.IMAGE,
        x=x,
        y=y,
        width=20,
        height=20,
        image_ref="ref",
    )


def _body_text(node_id: str, y: float, words: str) -> DesignNode:
    txt = DesignNode(
        id=f"{node_id}-t",
        name="mj-text",
        type=DesignNodeType.TEXT,
        x=0,
        y=y,
        width=600,
        height=40,
        text_content=words,
        font_size=16.0,
    )
    col = _frame(f"{node_id}-c", "mj-column", y=y, w=600, h=200, children=[txt])
    return _frame(node_id, "mj-section", y=y, w=600, h=200, children=[col])


def _page(content: DesignNode) -> DesignFileStructure:
    body = [
        _body_text("top", 0, "A paragraph of body copy that opens the email."),
        content,
        _body_text("bottom", 1500, "A closing paragraph of body copy for the email."),
    ]
    page = DesignNode(id="page", name="Email", type=DesignNodeType.PAGE, children=body)
    return DesignFileStructure(file_name="link-list", pages=[page])


_WORDS = ("Alpha", "Beta", "Gamma")


def _stacked_structure() -> DesignFileStructure:
    """One VERTICAL column of three HORIZONTAL rows, 60px apart: [label, arrow at its right edge]."""
    rows: list[DesignNode] = []
    for k, word in enumerate(_WORDS):
        y = 1000.0 + 60 * k
        rows.append(
            _frame(
                f"row{k}",
                "mj-image-Frame",
                x=24,
                y=y,
                w=552,
                h=46,
                layout_mode="HORIZONTAL",
                children=[
                    _label(f"row{k}-t", word, x=24, y=y),
                    _arrow(f"row{k}-i", x=124, y=y),
                ],
            )
        )
    column = _frame(
        "col", "mj-column", x=24, y=1000, w=552, h=166, layout_mode="VERTICAL", children=rows
    )
    section = _frame(
        "sec", "mj-section", x=24, y=1000, w=552, h=166, layout_mode="HORIZONTAL", children=[column]
    )
    wrapper = _frame(
        "wrap",
        "mj-wrapper",
        y=1000,
        w=600,
        h=166,
        fill_color="#FFFFFF",
        layout_mode="VERTICAL",
        children=[section],
    )
    return _page(wrapper)


def _side_by_side_structure() -> DesignFileStructure:
    """One HORIZONTAL frame [label, arrow, label, arrow, label, arrow], all at the same y."""
    kids: list[DesignNode] = []
    for k, word in enumerate(_WORDS):
        x = 24 + 170.0 * k
        kids.append(_label(f"cell{k}-t", word, x=x, y=1000))
        kids.append(_arrow(f"cell{k}-i", x=x + 110, y=1000))
    strip = _frame(
        "strip",
        "mj-image-Frame",
        x=24,
        y=1000,
        w=552,
        h=46,
        layout_mode="HORIZONTAL",
        children=kids,
    )
    column = _frame(
        "col", "mj-column", x=24, y=1000, w=552, h=46, layout_mode="VERTICAL", children=[strip]
    )
    section = _frame(
        "sec", "mj-section", x=24, y=1000, w=552, h=46, layout_mode="HORIZONTAL", children=[column]
    )
    wrapper = _frame(
        "wrap",
        "mj-wrapper",
        y=1000,
        w=600,
        h=46,
        fill_color="#FFFFFF",
        layout_mode="VERTICAL",
        children=[section],
    )
    return _page(wrapper)


def _wrap_section(structure: DesignFileStructure) -> tuple[EmailSection, int]:
    layout = analyze_layout(structure)
    for i, s in enumerate(layout.sections):
        if s.node_id == "wrap":
            return s, i
    raise AssertionError([s.node_id for s in layout.sections])


class TestNodeTreeRouting:
    def test_stacked_list_routes_to_td_with_one_row_per_link(self) -> None:
        section, idx = _wrap_section(_stacked_structure())
        match = match_section(section, idx)

        # Precondition that proves the bug: on base this tree is a navigation-bar.
        assert match.component_slug == "td"
        (fill,) = match.slot_fills
        assert fill.slot_id == "content"
        assert fill.slot_type == "attr"

        html = fill.value
        segments = html.split("<tr><td align=")[1:]
        assert len(segments) == 3
        for segment, word in zip(segments, _WORDS, strict=True):
            assert segment.count(word) == 1
            others = [w for w in _WORDS if w != word]
            assert not any(o in segment for o in others)
            img = re.search(r'<img[^>]*width="20"', segment)
            assert img is not None
            assert segment.index(word) < img.start()
            # Each label stays a link, as on the navigation bar it replaces.
            assert re.search(rf'<a href="#" style="[^"]*">{word}</a>', segment)
        lowered = html.lower()
        assert "font-size:40px" in lowered
        assert "font-weight:700" in lowered
        assert "color:#222222" in lowered
        assert "text-align:left" in lowered
        assert not re.search(r"""class=["'][^"']*\bhide\b""", html)
        assert not re.search(r"<(div|p|h[1-6])\b", lowered)

    def test_label_with_its_own_url_links_there_once(self) -> None:
        section, idx = _wrap_section(_stacked_structure())
        first, second, third = section.texts
        run = StyleRun(start=0, end=len(second.content), link_url="https://example.com/run")
        section = dataclasses.replace(
            section,
            texts=[
                dataclasses.replace(first, hyperlink="https://example.com/a?b=1&c=2"),
                dataclasses.replace(second, style_runs=(run,)),
                third,
            ],
        )
        html = match_section(section, idx).slot_fills[0].value
        assert re.findall(r'<a href="([^"]*)"', html) == [
            "https://example.com/a?b=1&amp;c=2",
            "https://example.com/run",
            "#",
        ]

    def test_side_by_side_strip_stays_a_navigation_bar(self) -> None:
        section, idx = _wrap_section(_side_by_side_structure())
        match = match_section(section, idx)
        assert match.component_slug == "navigation-bar"
        assert match.confidence == pytest.approx(0.9)


# ── Analyser: content_rows on real data ──


def _case_section(case: str, node_id: str) -> EmailSection:
    structure, _ = normalize_tree(load_structure_from_json(_DEBUG_DIR / case / "structure.json"))
    for s in analyze_layout(structure).sections:
        if s.node_id == node_id:
            return s
    raise AssertionError(f"section {node_id} not found in case {case}")


def _row_index(section: EmailSection) -> dict[str, int]:
    return {nid: i for i, row in enumerate(section.content_rows) for nid in row.node_ids}


class TestContentRows:
    @_needs_case5
    def test_case5_link_list_is_six_text_icon_rows(self) -> None:
        section = _case_section("5", _LIST_SECTION)
        rows = section.content_rows  # AttributeError on base
        assert len(rows) == 6
        assert [r.node_ids for r in rows] == [tuple(pair) for pair in _ROW_IDS]
        assert all(r.height == pytest.approx(46) for r in rows)
        for prev, nxt in itertools.pairwise(rows):
            assert nxt.y - prev.y == pytest.approx(60, abs=1)

    @_needs_case7
    def test_case7_title_spec_band_and_right_column_are_separate_rows(self) -> None:
        section = _case_section("7", "2833:1946")
        index = _row_index(section)
        assert index["2833:1949"] != index["2833:1953"]
        assert index["2833:1953"] == index["2833:1955"]

        left_ids = {
            nid
            for group in section.column_groups
            if "2833:1965" not in _group_ids(group)
            for nid in _group_ids(group)
        }
        right_row = section.content_rows[index["2833:1965"]]
        assert not (set(right_row.node_ids) & left_ids)


def _group_ids(group: ColumnGroup) -> set[str]:
    return (
        {t.node_id for t in group.texts}
        | {i.node_id for i in group.images}
        | {b.node_id for b in group.buttons}
    )


# ── _group_spec_pairs: row-aware folding ──


def _img(nid: str, w: float = 20) -> ImagePlaceholder:
    return ImagePlaceholder(node_id=nid, node_name="icon", width=w, height=w)


def _txt(nid: str, content: str) -> TextBlock:
    return TextBlock(node_id=nid, content=content, font_size=11.0)


def _has_fold(grouped: list[Any]) -> bool:
    return any(isinstance(g, list) for g in grouped)


class TestGroupSpecPairsRows:
    def test_text_then_icon_list_does_not_fold_across_rows(self) -> None:
        # Design order [t0, i0, t1, i1, t2, i2]: the (icon, label) pairs are (i0, t1), (i1, t2),
        # each straddling two rows.
        elements: list[Any] = [
            _txt("t0", "Man"),
            _img("i0"),
            _txt("t1", "Woman"),
            _img("i1"),
            _txt("t2", "Stories"),
            _img("i2"),
        ]
        row_of = {"t0": 0, "i0": 0, "t1": 1, "i1": 1, "t2": 2, "i2": 2}
        # Control: without rows the run folds, so the test exercises the fold.
        assert _has_fold(component_matcher._group_spec_pairs(elements))
        assert not _has_fold(component_matcher._group_spec_pairs(elements, row_of=row_of))

    def test_icon_then_label_in_different_rows_does_not_fold(self) -> None:
        elements: list[Any] = [_img("i1"), _txt("v1", "617"), _img("i2"), _txt("v2", "260")]
        row_of = {"i1": 0, "v1": 1, "i2": 2, "v2": 3}
        assert not _has_fold(component_matcher._group_spec_pairs(elements, row_of=row_of))

    @pytest.mark.parametrize(
        "row_of",
        [
            pytest.param({"i1": 0, "v1": 0, "i2": 1, "v2": 1}, id="same-row-pairs"),
            pytest.param({"i1": 0, "v1": 0, "i2": 0, "v2": 0}, id="one-row"),
            pytest.param({"i1": 0, "i2": 1}, id="label-ids-missing"),
            pytest.param({"unrelated": 5}, id="ids-missing"),
        ],
    )
    def test_same_row_or_unknown_pairs_fold_as_before(self, row_of: dict[str, int]) -> None:
        elements: list[Any] = [_img("i1"), _txt("v1", "617"), _img("i2"), _txt("v2", "260")]
        expected = component_matcher._group_spec_pairs(elements)
        assert _has_fold(expected)
        assert component_matcher._group_spec_pairs(elements, row_of=row_of) == expected

    def test_empty_row_of_equals_no_row_of(self) -> None:
        for elements in (
            [_img("i1"), _txt("v1", "617"), _img("i2"), _txt("v2", "260")],
            [_txt("t0", "Man"), _img("i0"), _txt("t1", "Woman"), _img("i1")],
        ):
            seq: list[Any] = list(elements)
            assert component_matcher._group_spec_pairs(
                seq, row_of={}
            ) == component_matcher._group_spec_pairs(seq)


# ── Document round trip and schemas ──


def _rows() -> tuple[Any, ...]:
    content_row = layout_analyzer.ContentRow
    return (
        content_row(node_ids=("a", "b"), y=10.0, height=46.0),
        content_row(node_ids=("c", "d"), y=70.0, height=46.0),
    )


class TestDocumentRoundTrip:
    def test_content_rows_survive_the_round_trip(self) -> None:
        rows = _rows()
        section = EmailSection(
            section_type=layout_analyzer.EmailSectionType.CONTENT,
            node_id="s",
            node_name="mj-wrapper",
            width=600,
            height=200,
            content_rows=rows,
        )
        doc_section = DocumentSection.from_email_section(section)
        data = doc_section.to_json()
        assert data["content_rows"] == [
            {"ids": ["a", "b"], "y": 10.0, "height": 46.0},
            {"ids": ["c", "d"], "y": 70.0, "height": 46.0},
        ]
        back = DocumentSection.from_json(data).to_email_section()
        assert back.content_rows == rows

    def test_document_content_row_json(self) -> None:
        row = email_design_document.DocumentContentRow(ids=("a", "b"), y=1.0, height=2.0)
        assert row.to_json() == {"ids": ["a", "b"], "y": 1.0, "height": 2.0}
        assert email_design_document.DocumentContentRow.from_json(row.to_json()) == row

    def test_key_is_omitted_without_rows(self) -> None:
        section = EmailSection(
            section_type=layout_analyzer.EmailSectionType.CONTENT,
            node_id="s",
            node_name="mj-wrapper",
            width=600,
            height=200,
        )
        assert "content_rows" not in DocumentSection.from_email_section(section).to_json()
        # Base-failing guard: the new field exists and defaults to ().
        assert section.content_rows == ()

    @_needs_case5
    @pytest.mark.parametrize("version", ["1.0", "2.0"])
    def test_case5_document_with_content_rows_validates(self, version: str) -> None:
        structure = load_structure_from_json(_CASE5 / "structure.json")
        tokens = load_tokens_from_json(_CASE5 / "tokens.json")
        document = EmailDesignDocument.from_legacy(structure, tokens)
        document = dataclasses.replace(document, version=version)
        data = document.to_json()
        (section,) = [s for s in data["sections"] if s["id"] == _LIST_SECTION]
        assert len(section["content_rows"]) == 6
        assert EmailDesignDocument.validate(data) == []


# ── Production path ──


@_needs_case5
def test_case5_link_list_reaches_the_output_with_icons_and_no_hide() -> None:
    result = _run_conversion(_CASE5)
    idx = result.section_node_ids.index(_LIST_SECTION)
    html = result.html
    start = html.index(f"<!-- section:section_{idx} -->")
    end = html.index(f"<!-- /section:section_{idx} -->")
    block = html[start:end]

    assert block.count("<img") == 6
    for _text_id, icon_id in _ROW_IDS:
        assert icon_id in block, icon_id
    for label in _LABELS:
        assert re.search(rf'<a href="#"[^>]*>\s*{label}\s*</a>', block), label
    assert not re.search(r"""class=["'][^"']*\bhide\b""", block)
