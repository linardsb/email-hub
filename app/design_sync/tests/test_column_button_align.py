"""#566: a column button keeps the horizontal place it has in the design.

Node trees are minimal Figma input; ``x`` is absolute, as in the Figma API.
"""

from __future__ import annotations

import dataclasses
import json
import re

import pytest

from app.design_sync.component_matcher import _build_column_fill_html
from app.design_sync.converter_service import DesignConverterService
from app.design_sync.email_design_document import EmailDesignDocument
from app.design_sync.figma.layout_analyzer import ColumnGroup, analyze_layout
from app.design_sync.protocol import DesignFileStructure, DesignNode, ExtractedTokens
from app.design_sync.tests.test_column_grouping import (
    _horizontal_row,
    _node,
    _row_section,
    _text_node,
)
from app.design_sync.tests.test_vml_button_paths import (
    _column_button,
    browser_view,
    outlook_view,
)

_COL_W = 280.0
_COL_X = (0.0, 320.0)


# ── Figma input ──


def _button(label: str, x: float | None, width: float = 120) -> DesignNode:
    return _node(
        f"button {label}",
        x=x,
        width=width,
        height=40,
        fill_color="#123456",
        children=[_text_node(f"label {label}", label)],
    )


def _frame(
    name: str, x: float | None, children: list[DesignNode], width: float = _COL_W
) -> DesignNode:
    return _node(name, x=x, width=width, height=40, layout_mode="HORIZONTAL", children=children)


def _column(idx: int, *children: DesignNode, pad: float = 0) -> DesignNode:
    """A VERTICAL column: copy as wide as the content box, then *children*."""
    x = _COL_X[idx]
    copy = dataclasses.replace(
        _text_node(f"copy {idx}", f"Column copy {idx}"), x=x + pad, width=_COL_W - 2 * pad
    )
    column = _node(
        f"Column {idx}", x=x, width=_COL_W, layout_mode="VERTICAL", children=[copy, *children]
    )
    return dataclasses.replace(column, padding_left=pad, padding_right=pad)


def _two_columns(offset: float) -> DesignFileStructure:
    """Each column: full-width frame > 120px button, *offset* px from the frame's left."""
    return _horizontal_row(
        [
            _column(i, _frame(f"Row {i}", x, [_button(f"Go {i}", x + offset)]))
            for i, x in enumerate(_COL_X)
        ]
    )


def _with_right_column(*children: DesignNode, pad: float = 0) -> DesignFileStructure:
    """Copy-only left column; *children* in the right one, away from x=0."""
    return _horizontal_row([_column(0), _column(1, *children, pad=pad)])


# ── Observations ──


def _aligns(structure: DesignFileStructure) -> list[str | None]:
    section = _row_section(analyze_layout(structure).sections)
    return [b.align for g in section.column_groups for b in g.buttons]


def _render(structure: DesignFileStructure) -> str:
    """Convert through a stored document, so ``align`` must survive its JSON."""
    stored = json.dumps(EmailDesignDocument.from_legacy(structure, ExtractedTokens()).to_json())
    document = EmailDesignDocument.from_json(json.loads(stored))
    return DesignConverterService().convert_document(document).html


def _cell(view: str, tag: str, label: str) -> str:
    """The ``<td ...>`` whose only content is the *tag* element labelled *label*."""
    inside = r"(?:(?!</td>).)*?"
    (cell,) = re.findall(
        rf"(<td\b[^>]*>)\s*<{tag}\b{inside}>\s*{label}\s*(?=<){inside}</{tag}>\s*</td>",
        # Leftover conditional markers (`<!--[if !mso]><!-->`) are not content.
        re.sub(r"<!--.*?-->", "", view, flags=re.DOTALL),
        re.DOTALL,
    )
    return str(cell)


def _aligned_td(align: str) -> str:
    return f'<td align="{align}" style="text-align:{align};">'


# ── Rendered cell ──

_PLACES = [
    pytest.param(0, "left", id="left"),
    pytest.param(80, "center", id="center"),
    pytest.param(160, "right", id="right"),
]


@pytest.mark.parametrize(("offset", "align"), _PLACES)
def test_button_cell_follows_design_place(offset: float, align: str) -> None:
    """T1/T2: the same place gives the same cell in columns at different x."""
    view = browser_view(_render(_two_columns(offset)))
    assert [_cell(view, "a", f"Go {i}") for i in range(2)] == [_aligned_td(align)] * 2


@pytest.mark.parametrize(("offset", "align"), [_PLACES[0], _PLACES[2]])
def test_outlook_button_sits_in_the_aligned_cell(offset: float, align: str) -> None:
    """T7: classic Outlook's VML twin shares the cell."""
    view = outlook_view(_render(_two_columns(offset)))
    assert _cell(view, "v:roundrect", "Go 1") == _aligned_td(align)


def test_unknown_stored_align_never_reaches_the_cell() -> None:
    group = ColumnGroup(
        column_idx=1,
        node_id="c1",
        node_name="Column 1",
        buttons=[_column_button(align='left" onclick="x')],
        width=_COL_W,
    )
    assert _cell(browser_view(_build_column_fill_html(group)), "a", "Read more") == "<td>"


# ── Rule ──


@pytest.mark.parametrize("slack", [0, 2])
def test_hug_wrapper_defers_to_the_next_frame(slack: float) -> None:
    """T3: the wrapper alone would read as left; the frame around it says right."""
    x = _COL_X[1] + _COL_W - 120 - slack
    hug = _frame("Hug", x, [_button("Go", x)], width=120 + slack)
    assert _aligns(_with_right_column(_frame("Row", _COL_X[1], [hug]))) == ["right"]


def test_buttons_sharing_a_row_are_placed_as_one() -> None:
    """T4: 30px margins around the pair; measured alone they read as left and right."""
    x = _COL_X[1]
    row = _frame("Row", x, [_button("One", x + 30, 100), _button("Two", x + 150, 100)])
    assert _aligns(_with_right_column(row)) == ["center", "center"]


def test_hidden_sibling_does_not_widen_the_row() -> None:
    """Rule step 2: only visible children count; with the hidden one the row looks full."""
    x = _COL_X[1]
    hidden = dataclasses.replace(_node("Hidden", x=x + 120, width=160, height=40), visible=False)
    row = _frame("Row", x, [_button("Go", x), hidden])
    assert _aligns(_with_right_column(row)) == ["left"]


def test_place_is_measured_inside_side_padding() -> None:
    """T5: at the content edge; against the raw 280px frame it is nearest the centre."""
    assert _aligns(_with_right_column(_button("Go", _COL_X[1] + 60), pad=60)) == ["left"]


@pytest.mark.parametrize(
    ("frame_x", "button_x", "button_width"),
    [
        pytest.param(_COL_X[1], None, 120, id="button-x-missing"),
        # The column still has x: an unmeasured frame must not be skipped over.
        pytest.param(None, _COL_X[1], 120, id="frame-x-missing"),
        pytest.param(_COL_X[1], _COL_X[1], _COL_W, id="button-fills-column"),
    ],
)
def test_undecided_place_keeps_the_bare_cell(
    frame_x: float | None, button_x: float | None, button_width: float
) -> None:
    """T6: unknown stays unknown, so the seed's own centring applies."""
    row = _frame("Row", frame_x, [_button("Go", button_x, button_width)])
    structure = _with_right_column(row)
    assert _aligns(structure) == [None]
    assert _cell(browser_view(_render(structure)), "a", "Go") == "<td>"
