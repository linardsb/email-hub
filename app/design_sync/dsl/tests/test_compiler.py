"""DSL compiler ``compile_tree`` (CE-19): MJML for ``<mj-body>``, markers, warnings.

Expected values come from ``docs/architecture/dsl-compiler.md`` S2-S5, or by hand
from the input tree beside them. Pure: no sidecar, no network.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, cast

import pytest
from lxml import etree
from lxml import html as lxml_html

from app.core.exceptions import CompilationError
from app.design_sync.dsl.compiler import CompileResult, compile_tree
from app.design_sync.dsl.nodes import (
    BodyNode,
    ButtonNode,
    ColumnChild,
    ColumnNode,
    ContainerStyle,
    DividerNode,
    DividerStyle,
    HorizontalAlign,
    ImageNode,
    RawNode,
    SectionNode,
    Sizing,
    SpacerNode,
    TextNode,
    TextRole,
    WrapperNode,
)
from app.design_sync.dsl.tests.test_builder import (
    CASES,
    button,
    case_document,
    column_sections,
    columns,
    document,
    frame,
    image,
    in_column,
    row,
    text,
    walk,
    warnings_for,
)
from app.design_sync.email_design_document import (
    DocumentButton,
    DocumentCornerRadiusSpec,
    DocumentImage,
    DocumentLayout,
    DocumentSection,
    DocumentStyleRun,
    DocumentText,
    DocumentTokens,
    EmailDesignDocument,
)
from app.design_sync.fidelity_gate import load_baseline
from app.design_sync.fidelity_runner import baseline_node_ids
from app.design_sync.mjml_import.adapter import MjmlImportAdapter
from app.design_sync.mjml_template_engine import build_template_context, render_shell
from app.design_sync.protocol import ExtractedTokens

URL = "https://cdn.test/a.png?w=1&h=2"

# ── Hand-built trees ────────────────────────────────────────────────


def tree(*body: BodyNode, sections: Sequence[str] = ("s",)) -> EmailDesignDocument:
    return EmailDesignDocument(
        version="2.0",
        tokens=DocumentTokens(),
        sections=[DocumentSection(id=s, type="content") for s in sections],
        layout=DocumentLayout(container_width=600),
        body=body,
    )


def col(
    *leaves: ColumnChild, node_id: str = "c", width: int = 600, style: ContainerStyle | None = None
) -> ColumnNode:
    return ColumnNode(id=node_id, name=node_id, children=leaves, width=width, style=style)


def sec(*cols: ColumnNode, node_id: str = "s", style: ContainerStyle | None = None) -> SectionNode:
    return SectionNode(id=node_id, name=node_id, children=cols, style=style)


def words(content: str = "Hello", **props: Any) -> TextNode:
    values: dict[str, Any] = {"font_size": 16.0, **props}
    return TextNode(
        id="t",
        name="t",
        text=DocumentText(node_id="t", content=content, **values),
        role=TextRole.BODY,
        font_stack=("Open Sans", "Arial", "sans-serif"),
    )


def picture(**props: Any) -> ImageNode:
    values: dict[str, Any] = {"alt": "Alt", "sizing": Sizing.FILL, **props}
    payload = DocumentImage(node_id="i", node_name="i", width=200.0, height=100.0)
    return ImageNode(id="i", name="i", image=payload, **values)


def cta(sizing: Sizing = Sizing.HUG, **props: Any) -> ButtonNode:
    values: dict[str, Any] = {
        "text": "Shop",
        "width": 200.0,
        "height": 40.0,
        "fill_color": "#112233",
        "text_color": "#ffffff",
        **props,
    }
    payload = DocumentButton(node_id="b", **values)
    return ButtonNode(id="b", name="b", button=payload, align=HorizontalAlign.LEFT, sizing=sizing)


def compiled(*leaves: ColumnChild, **urls: str) -> CompileResult:
    return compile_tree(tree(sec(col(*leaves))), image_urls=urls)


def xml(mjml: str) -> etree._Element:
    """Strict parse: raises when the output is not well-formed."""
    return etree.fromstring(f"<mj-body>{mjml}</mj-body>".encode())


def only(mjml: str, tag: str) -> etree._Element:
    (element,) = xml(mjml).iter(tag)
    return element


# ── T6, T7: every design ────────────────────────────────────────────


def _marked_ids(result: CompileResult) -> list[str]:
    """Node ids in marker order; fails on a nested, crossed or unclosed pair."""
    ids: list[str] = []
    current: str | None = None
    for close, index in re.findall(r"<!-- (/?)section:section_(\d+) -->", result.mjml):
        if close:
            assert current == index
            current = None
        else:
            assert current is None
            current = index
            ids.append(result.section_node_ids[int(index)])
    assert current is None
    return ids


@pytest.mark.parametrize("case", CASES)
def test_design_validates_and_marks_each_section_once(case: str) -> None:
    doc = case_document(case)
    assert doc.version == "2.0"
    assert EmailDesignDocument.validate(doc.to_json()) == []
    result = compile_tree(doc)
    expected = [s.id for s in doc.sections if s.type != "preheader"]
    assert sorted(result.section_node_ids) == sorted(expected)
    assert _marked_ids(result) == list(result.section_node_ids)
    # The template path never marks the baseline's ``unmarked`` rules and spacers.
    base = load_baseline().cases[case]
    assert set(expected) == baseline_node_ids(base) | base.unmarked.keys()


def _px(value: str | None) -> int:
    assert value is not None
    return int(value.removesuffix("px"))


def _sides(element: etree._Element) -> int:
    _, right, _, left = (element.get("padding") or "0px 0px 0px 0px").split()
    return _px(right) + _px(left)


@pytest.mark.parametrize("case", CASES)
def test_design_is_strict_table_only_mjml_with_summed_widths(case: str) -> None:
    doc = case_document(case)
    root = xml(compile_tree(doc).mjml)
    assert not list(root.iter("p", "h1", "h2", "h3", "h4", "h5", "h6", "div"))
    for section in root.iter("mj-section"):
        parent = section.getparent()
        assert parent is not None
        inner = doc.layout.container_width - _sides(section) - _sides(parent)
        assert sum(_px(c.get("width")) for c in section.findall("mj-column")) == inner


def test_same_document_compiles_to_the_same_bytes() -> None:
    doc = case_document("5")
    again = EmailDesignDocument.from_json(doc.to_json())
    urls = {"2833:1628": URL}
    first = compile_tree(doc, image_urls=urls)
    assert compile_tree(doc, image_urls=urls) == first
    assert compile_tree(again, image_urls=urls) == first


# ── T8: invariants ──────────────────────────────────────────────────

_TWO = (col(words(), node_id="a", width=300), col(words(), node_id="b", width=300))


@pytest.mark.parametrize(
    "doc",
    [
        pytest.param(tree(sec(_TWO[0], replace(_TWO[1], width=299))), id="widths do not sum"),
        pytest.param(tree(sec(col(words(), width=601))), id="one column too wide"),
        pytest.param(tree(sec(*_TWO), sections=("s", "gone")), id="section not in the tree"),
        pytest.param(tree(sec(*_TWO), sec(*_TWO)), id="section marked twice"),
        pytest.param(
            tree(
                WrapperNode(id="w", name="w", children=(sec(*_TWO),)),
                sections=("w", "s"),
            ),
            id="section inside a marked section",
        ),
        pytest.param(
            tree(WrapperNode(id="s", name="s", children=cast(Any, (_TWO[0],)))),
            id="column directly in a wrapper",
        ),
    ],
)
def test_broken_invariant_raises(doc: EmailDesignDocument) -> None:
    with pytest.raises(CompilationError):
        compile_tree(doc)


@pytest.mark.parametrize("level", ["wrapper", "section", "column"])
def test_markers_go_around_whichever_container_is_the_section(level: str) -> None:
    ids = {name: "x" if name == level else name for name in ("wrapper", "section", "column")}
    section = sec(col(words(), node_id=ids["column"]), node_id=ids["section"])
    wrapper = WrapperNode(id=ids["wrapper"], name="w", children=(section,))
    result = compile_tree(tree(wrapper, sections=("x",)))
    assert result.section_node_ids == ("x",)
    element = only(result.mjml, f"mj-{level}")
    around = [element.getprevious(), element.getnext()]
    assert [e.tag for e in around if e is not None] == ["mj-raw", "mj-raw"]
    comments = [str(e[0].text).strip() for e in around if e is not None]
    assert comments == ["section:section_0", "/section:section_0"]


def _marked_columns(result: CompileResult) -> dict[str, etree._Element]:
    """Each marked ``mj-column`` by the section id its pair stands for."""
    found: dict[str, etree._Element] = {}
    for column in xml(result.mjml).iter("mj-column"):
        before, after = column.getprevious(), column.getnext()
        if before is not None and after is not None:
            index = str(before[0].text).strip().removeprefix("section:section_")
            assert str(after[0].text).strip() == f"/section:section_{index}"
            found[result.section_node_ids[int(index)]] = column
    return found


def test_column_section_that_is_itself_a_leaf_keeps_its_marker() -> None:
    photo = (200.0, 0.0, 200.0, 200.0)
    band = column_sections(
        frame("copy", (0, 0, 200, 200), text("t", (0, 0, 200, 200)), name="mj-column"),
        row("photo", photo, image("i", photo), name="mj-column"),
        button("cta", (400, 0, 200, 60), layout_sizing_horizontal="FILL"),
    )
    doc = document(band)
    assert [s.id for s in doc.sections] == ["copy", "photo", "cta", "last"]
    marked = _marked_columns(compile_tree(doc, image_urls={"i": URL}))
    assert list(marked) == ["copy", "photo", "cta"]
    assert marked["photo"].find("mj-image") is not None
    assert marked["cta"].find(".//a") is not None


@pytest.mark.parametrize(
    ("x", "positioning", "row_positioning", "reported"),
    [
        pytest.param(400, "ABSOLUTE", None, "b", id="absolute"),
        pytest.param(100, None, None, "b", id="overlapping"),
        pytest.param(400, None, "ABSOLUTE", "row", id="absolute row holding sections"),
    ],
)
def test_section_out_of_the_flow_is_kept_marked_and_reported(
    x: int, positioning: str | None, row_positioning: str | None, reported: str
) -> None:
    first, second = (0, 0, 200, 200), (x, 0, 200, 200)
    band = column_sections(
        frame("a", first, text("ta", first), name="mj-column"),
        frame("b", second, text("tb", second), name="mj-column", layout_positioning=positioning),
        layout_positioning=row_positioning,
    )
    doc = document(band)
    assert [s.id for s in doc.sections] == ["a", "b", "last"]
    marked = _marked_columns(compile_tree(doc))
    assert list(marked) == ["a", "b"]
    assert marked["b"].findtext("mj-text")
    assert warnings_for(band)["dsl.overlap", reported] == 1


# ── T9: Outlook button ──────────────────────────────────────────────


def _button_raw(mjml: str, label: str) -> str:
    blocks: list[str] = re.findall(r"<mj-raw>.*?</mj-raw>", mjml)
    (block,) = [b for b in blocks if f">{label}</a>" in b]
    return block


def test_outlined_button_keeps_radius_and_stroke_in_outlook() -> None:
    block = _button_raw(compile_tree(case_document("5")).mjml, "Discover →")
    vml = re.search(r"<!--\[if mso\]>(.*?)<!\[endif\]-->", block)
    assert vml
    for part in ("<v:roundrect", 'arcsize="50%"', 'strokecolor="#000000"', 'fill="f"'):
        assert part in vml[1]
    anchor = re.search(r"<a [^>]*>", block)
    assert anchor
    assert "background-color" not in anchor[0]
    assert "border:1px solid #000000" in anchor[0]
    assert "border-radius:25px" in anchor[0]


@pytest.mark.parametrize(
    ("sizing", "present", "absent"),
    [
        # FIXED: 200px box less 2 x 20px padding.
        (Sizing.FIXED, "width:160px", "display:block"),
        (Sizing.HUG, "display:inline-block", ";width:"),
        (Sizing.FILL, "display:block", "inline-block"),
    ],
)
def test_button_width_follows_its_sizing(sizing: Sizing, present: str, absent: str) -> None:
    payload = cta(
        sizing, padding_top=10.0, padding_right=20.0, padding_bottom=10.0, padding_left=20.0
    )
    anchor = re.search(r"<a [^>]*>", compiled(payload).mjml)
    assert anchor
    assert present in anchor[0]
    assert absent not in anchor[0]


def _anchor_css(node: Any) -> dict[str, str]:
    doc = document(in_column(node, text("t", (0, 60, 600, 50))))
    style = only(compile_tree(doc).mjml, "a").get("style") or ""
    return dict(part.split(":", 1) for part in style.split(";") if part)


_NO_VERTICAL: dict[str, Any] = {"padding_top": None, "padding_bottom": None}


@pytest.mark.parametrize("border", [0, 1])
def test_button_with_only_side_paddings_keeps_them_and_its_height(border: int) -> None:
    css = _anchor_css(
        button(
            "b",
            (0, 0, 160, 48),
            stroke_color="#000000" if border else None,
            stroke_weight=float(border) or None,
            **_NO_VERTICAL,
        )
    )
    parts = [_px(p) for p in css["padding"].split()]
    top, right, bottom, left = (parts * 4)[:4] if len(parts) < 3 else parts
    # The stroke is inside the Figma box, so it comes off the 20px side padding.
    assert (right + border, left + border) == (20, 20)
    assert top + _px(css["line-height"]) + bottom + 2 * border == 48


def test_button_without_paddings_has_a_line_height() -> None:
    """Its cell sets ``line-height:0``, which the label would inherit."""
    sides: dict[str, Any] = {"padding_left": None, "padding_right": None}
    css = _anchor_css(button("b", (0, 0, 160, 48), **_NO_VERTICAL, **sides))
    assert float(css["line-height"].rstrip("px%")) > 0


# ── T10: widths repeated in the body ────────────────────────────────


def test_multi_column_widths_are_repeated_above_the_mobile_breakpoint() -> None:
    doc = document(columns((0, 272, "FILL"), (272, 8, "FIXED"), (280, 272, "FILL")))
    root = xml(compile_tree(doc).mjml)
    (style,) = root.iter("style")
    assert root[0] is style.getparent()
    assert style.text is not None
    query, _, rules = style.text.partition("{")
    assert query.strip() == "@media only screen and (min-width:480px)"
    assert rules.count("{") + 1 == rules.count("}")
    assert rules.endswith("}}")
    # MJML's own class for a px column, once per distinct width.
    assert re.findall(r"\.mj-column-px-(\d+)\{width:(\d+)px", rules) == [("8", "8"), ("272", "272")]


def test_single_columns_need_no_body_style() -> None:
    assert "<style" not in compile_tree(document(in_column(text("t", (0, 0, 600, 50))))).mjml


# ── T11: image sources ──────────────────────────────────────────────


def test_missing_image_source_is_reported() -> None:
    result = compiled(picture(), other=URL)
    assert not only(result.mjml, "mj-image").get("src")
    assert [(w.code, w.node_id) for w in result.warnings] == [("dsl.image_unresolved", "i")]


def test_image_in_a_raw_row_gets_its_source() -> None:
    cells = row("r", (0, 0, 600, 40), text("t", (0, 0, 560, 40)), image("i", (560, 0, 40, 40)))
    doc = document(in_column(cells))
    assert [n.id for n in walk(doc.body) if isinstance(n, RawNode)] == ["r"]
    result = compile_tree(doc, image_urls={"i": URL})
    assert only(result.mjml, "img").get("src") == URL
    assert result.warnings == ()
    unresolved = compile_tree(doc).warnings
    assert [(w.code, w.node_id) for w in unresolved] == [("dsl.image_unresolved", "i")]


@pytest.mark.parametrize("x", [0, 200, 400, 10, 390, 150])
def test_fixed_image_sits_where_figma_put_it(x: int) -> None:
    fixed = image("i", (x, 0, 200, 40), layout_sizing_horizontal="FIXED")
    doc = document(in_column(fixed, text("t", (0, 40, 600, 50))))
    element = only(compile_tree(doc, image_urls={"i": URL}).mjml, "mj-image")
    assert element.get("width") == "200px"
    _, right, _, left = (_px(p) for p in (element.get("padding") or "").split())
    free = 600 - 200 - left - right
    offset = {"left": 0, "center": free / 2, "right": free}[element.get("align") or "center"]
    assert left + offset == x


def test_fill_image_has_no_width() -> None:
    assert only(compiled(picture(), i=URL).mjml, "mj-image").get("width") is None


# ── T12, escaping and unsafe values ─────────────────────────────────


def test_style_runs_are_styled_and_the_text_escaped() -> None:
    content = 'A <b> & "q" bold red link'
    runs = (
        DocumentStyleRun(start=12, end=16, bold=True),
        DocumentStyleRun(start=17, end=20, color_hex="#FF0000"),
        DocumentStyleRun(start=21, end=25, link_url=URL, underline=True),
    )
    mjml = compiled(words(content, style_runs=runs)).mjml
    element = only(mjml, "mj-text")
    assert "".join(str(t) for t in element.itertext()) == content
    assert "A &lt;b&gt; &amp; " in mjml
    bold, red, link = element
    assert (bold.text, red.text, link.text) == ("bold", "red", "link")
    assert "font-weight: bold" in (bold.get("style") or "")
    assert "color: #ff0000" in (red.get("style") or "").lower()
    assert (link.tag, link.get("href")) == ("a", URL)
    assert "text-decoration: underline" in (link.get("style") or "")


def test_attribute_values_are_escaped() -> None:
    alt = 'A "quoted" <tag> & more'
    element = only(compiled(picture(alt=alt, href=URL), i=URL).mjml, "mj-image")
    assert (element.get("alt"), element.get("href"), element.get("src")) == (alt, URL, URL)


@pytest.mark.parametrize("label", ['Save 20% & "more" <now>', "Buy -- now"])
def test_button_label_keeps_the_output_well_formed(label: str) -> None:
    """The label is also inside an MSO comment, where XML allows no double hyphen."""
    anchor = only(compiled(cta(text=label, url=URL)).mjml, "a")
    assert (anchor.text, anchor.get("href")) == (label, URL)


def test_button_label_cannot_end_the_mso_comment() -> None:
    root = lxml_html.fromstring(f"<div>{compiled(cta(text='Buy --> now')).mjml}</div>")
    assert " ".join(root.xpath("string()").split()) == "Buy --> now"


BAD_URL = "javascript:alert(1)"


@pytest.mark.parametrize(
    "leaf",
    [
        pytest.param(picture(), id="image source"),
        pytest.param(picture(href=BAD_URL), id="image link"),
        pytest.param(cta(url=BAD_URL), id="button"),
        pytest.param(words(hyperlink=BAD_URL), id="text link"),
        pytest.param(
            words(style_runs=(DocumentStyleRun(start=0, end=5, link_url=BAD_URL),)), id="run link"
        ),
    ],
)
def test_unsafe_url_is_not_emitted(leaf: ColumnChild) -> None:
    assert "javascript" not in compiled(leaf, i=BAD_URL).mjml


BAD_COLOUR = "red;}evil"


@pytest.mark.parametrize(
    "section",
    [
        pytest.param(
            sec(col(words()), style=ContainerStyle(background_color=BAD_COLOUR)), id="section"
        ),
        pytest.param(
            sec(col(words(), style=ContainerStyle(background_color=BAD_COLOUR))), id="column"
        ),
        pytest.param(sec(col(words(color=BAD_COLOUR))), id="text"),
        pytest.param(
            sec(col(words(style_runs=(DocumentStyleRun(start=0, end=2, color_hex=BAD_COLOUR),)))),
            id="run",
        ),
        pytest.param(sec(col(cta(fill_color=BAD_COLOUR))), id="button fill"),
        pytest.param(sec(col(cta(stroke_color=BAD_COLOUR, stroke_weight=1.0))), id="button stroke"),
        pytest.param(sec(col(cta(text_color=BAD_COLOUR))), id="button text"),
        pytest.param(
            sec(
                col(
                    DividerNode(
                        id="d", name="d", thickness=1, color=BAD_COLOUR, style=DividerStyle.SOLID
                    )
                )
            ),
            id="divider",
        ),
        pytest.param(
            sec(col(SpacerNode(id="p", name="p", height=8, background_color=BAD_COLOUR))),
            id="spacer",
        ),
    ],
)
def test_invalid_colour_is_not_emitted(section: SectionNode) -> None:
    assert "evil" not in compile_tree(tree(section)).mjml


def test_unlisted_text_decoration_never_reaches_a_linked_text() -> None:
    mjml = compiled(words(hyperlink=URL, text_decoration="blink;evil:1")).mjml
    assert only(mjml, "a").get("href") == URL
    assert "evil" not in mjml
    assert "blink" not in mjml


# ── Column, divider and spacer emission (S2, S3) ────────────────────


def test_painted_column_with_a_gap_paints_only_its_inside() -> None:
    painted = ContainerStyle(background_color="#aabbcc", radius=8, padding=(0, 10, 0, 0))
    plain = ContainerStyle(background_color="#aabbcc", radius=(1, 2, 3, 4))
    doc = tree(
        sec(
            col(words(), node_id="a", width=300, style=painted),
            col(words(), node_id="b", width=300, style=plain),
        )
    )
    gap, full = xml(compile_tree(doc).mjml).iter("mj-column")
    assert gap.get("background-color") is None
    assert gap.get("inner-background-color") == "#aabbcc"
    assert gap.get("inner-border-radius") == "8px"
    assert gap.get("padding") == "0px 10px 0px 0px"
    assert full.get("inner-background-color") is None
    assert full.get("background-color") == "#aabbcc"
    assert full.get("border-radius") == "1px 2px 3px 4px"


def test_divider_and_spacer_values() -> None:
    line = DividerNode(
        id="d",
        name="d",
        thickness=3,
        color="#abcdef",
        style=DividerStyle.DASHED,
        padding=(4, 0, 5, 0),
    )
    mjml = compiled(line, SpacerNode(id="p", name="p", height=32)).mjml
    divider = only(mjml, "mj-divider")
    names = ("border-width", "border-style", "border-color", "padding")
    assert [divider.get(n) for n in names] == ["3px", "dashed", "#abcdef", "4px 0px 5px 0px"]
    assert only(mjml, "mj-spacer").get("height") == "32px"


def test_every_style_value_of_the_tree_is_emitted() -> None:
    title = replace(
        words(text_align="center", letter_spacing=2.0, text_transform="uppercase"),
        padding=(31, 32, 33, 34),
    )
    rounded = DocumentImage(
        node_id="i", node_name="i", corner_radius_spec=DocumentCornerRadiusSpec(scalar=12.0)
    )
    action = replace(
        cta(fill_color="#cc5500"), align=HorizontalAlign.CENTER, padding=(41, 42, 43, 44)
    )
    table = RawNode(
        id="r",
        name="r",
        html="<table><tr><td>Raw</td></tr></table>",
        reason="row",
        padding=(51, 52, 53, 54),
    )
    # 600 less the wrapper's sides (3 + 5) and the section's (4 + 8) is 580 = 2 x 290.
    card = sec(
        col(
            title,
            replace(picture(), image=rounded),
            node_id="a",
            width=290,
            style=ContainerStyle(padding=(0, 10, 0, 0)),
        ),
        col(action, table, node_id="b", width=290),
        style=ContainerStyle(background_color="#a1b2c3", radius=24, padding=(23, 4, 25, 8)),
    )
    band = WrapperNode(
        id="w",
        name="w",
        children=(card,),
        style=ContainerStyle(background_color="#d4e5f6", padding=(21, 3, 22, 5)),
    )
    mjml = compile_tree(tree(band), image_urls={"i": URL}).mjml

    wrapper = only(mjml, "mj-wrapper")
    assert wrapper.get("background-color") == "#d4e5f6"
    assert wrapper.get("padding") == "21px 3px 22px 5px"
    section = only(mjml, "mj-section")
    assert section.get("background-color") == "#a1b2c3"
    assert section.get("border-radius") == "24px"
    assert section.get("padding") == "23px 4px 25px 8px"
    gap, plain = section.iter("mj-column")
    assert (gap.get("width"), plain.get("width")) == ("290px", "290px")
    assert gap.get("padding") == "0px 10px 0px 0px"

    copy = only(mjml, "mj-text")
    assert copy.get("align") == "center"
    assert copy.get("padding") == "31px 32px 33px 34px"
    assert float((copy.get("letter-spacing") or "0px").removesuffix("px")) == 2
    assert copy.get("text-transform") == "uppercase"
    assert only(mjml, "mj-image").get("border-radius") == "12px"

    (anchor,) = plain.iter("a")
    assert "background-color:#cc5500;" in (anchor.get("style") or "")
    assert 'fillcolor="#cc5500"' in _button_raw(mjml, "Shop")
    # The outer cells of the button and of the raw row, then the raw row's own cell.
    button_cell, raw_cell, _ = plain.iter("td")
    assert anchor.getparent() is button_cell
    assert button_cell.get("align") == "center"
    assert "padding:41px 42px 43px 44px;" in (button_cell.get("style") or "")
    assert "padding:51px 52px 53px 54px;" in (raw_cell.get("style") or "")


def test_spacer_cell_in_a_fixed_height_row_has_one_height() -> None:
    cells = row(
        "r",
        (0, 0, 600, 40),
        frame("gap", (0, 0, 20, 16), layout_sizing_horizontal="FIXED"),
        text("t", (20, 0, 580, 40)),
        layout_sizing_vertical="FIXED",
    )
    # A repeated attribute fails the strict parse.
    tds = list(xml(compile_tree(document(in_column(cells))).mjml).iter("td"))
    assert tds[-2].get("height") in ("16", "40")
    assert tds[-1].get("height") == "40"


def test_font_name_starting_with_a_digit_is_quoted() -> None:
    doc = document(in_column(text("t", (0, 0, 600, 40), font_family="04b")))
    element = next(xml(compile_tree(doc).mjml).iter("mj-text"))
    assert (element.get("font-family") or "").startswith("'04b', ")


def test_font_names_with_spaces_are_quoted() -> None:
    assert only(compiled(words()).mjml, "mj-text").get("font-family") == (
        "'Open Sans', Arial, sans-serif"
    )


# ── T13: round trip through the MJML importer ───────────────────────


def test_maap_round_trips_through_the_mjml_importer() -> None:
    doc = case_document("5")
    urls = {n.image.node_id: URL for n in walk(doc.body) if isinstance(n, ImageNode)}
    body = compile_tree(doc, image_urls=urls).mjml
    imported = MjmlImportAdapter().parse(
        render_shell(body, build_template_context(ExtractedTokens()))
    )
    # Counted by hand in the Figma tree: (texts, images) of each of the 11 rows,
    # leaving out the six "text + arrow" rows, which are raw.
    assert [(len(s.texts), len(s.images)) for s in imported.sections] == [
        (0, 1),  # hero image
        (3, 0),  # headline and copy
        (2, 2),  # two products
        (0, 0),  # divider
        (0, 0),  # arrow rows
        (0, 0),  # divider
        (1, 0),  # "Stores"
        (0, 0),  # three store buttons
        (0, 0),  # four store buttons
        (0, 3),  # logos
        (2, 0),  # footer
    ]
