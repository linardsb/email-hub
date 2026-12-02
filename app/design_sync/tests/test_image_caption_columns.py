"""CE-8 (#426): image-over-caption columns render a real ``<img>``; ``_outer`` skips overlays.

A row of columns that each hold an image above a short caption is peeled into
solo sections; a HERO type sends each to ``hero-block``, a background-image seed
whose overlay cell the section's ``_outer`` colour then paints opaque, so the
image is invisible. These tests pin the routing rule on a minimal Figma node
tree (generality rule), the cell HTML, the tree-path slot, the VLM guard, the
checked background-image seed set, the ``_outer`` target on the real seeds, and
three invariants over the real corpus.
"""

from __future__ import annotations

import re
from html import escape as html_escape
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.components.tree_schema import HtmlSlot
from app.design_sync.component_matcher import (
    _BG_IMAGE_SLUGS,
    ComponentMatch,
    SlotFill,
    TokenOverride,
    _fills_image_caption_column,
    _is_image_caption_column,
    _match_by_type,
    match_all,
    match_section,
    match_section_with_vlm_fallback,
)
from app.design_sync.component_renderer import (
    _BG_CLASSES,
    _OUTER_CLASS_PRESENT_RE,
    ComponentRenderer,
)
from app.design_sync.figma.layout_analyzer import (
    ButtonElement,
    ContentGroup,
    EmailSection,
    EmailSectionType,
    ImagePlaceholder,
    TextBlock,
    analyze_layout,
)
from app.design_sync.protocol import DesignFileStructure, DesignNode, DesignNodeType
from app.design_sync.tests.test_icon_label_columns import _converter_matches, _live_cases
from app.design_sync.tests.test_snapshot_regression import _DEBUG_DIR
from app.design_sync.tree_bridge import _fill_to_slot_value
from app.design_sync.vlm_classifier import VLMClassificationResult

_ROW = "wrap:r0"
_IMG_URL = "https://cdn.example.com/img1.png"
_SEEDS_DIR = Path(__file__).resolve().parents[3] / "email-templates" / "components"


def _img_tag_with_src(html: str, needle: str) -> re.Match[str] | None:
    return re.search(r'<img\b[^>]*\bsrc="[^"]*' + re.escape(needle), html)


def _image(node_id: str = "img1", width: float = 272, height: float = 362.61) -> ImagePlaceholder:
    return ImagePlaceholder(node_id=node_id, node_name="mj-image", width=width, height=height)


def _caption(content: str = "Caption one", node_id: str = "t1") -> TextBlock:
    return TextBlock(
        node_id=node_id,
        content=content,
        font_family="Courier New",
        font_size=12.0,
        text_color="#000000",
        line_height=13.59,
        text_align="left",
    )


def _groups(images: list[ImagePlaceholder], texts: list[TextBlock]) -> list[ContentGroup]:
    """Image group above the caption group (design order)."""
    return [
        ContentGroup(frame_node_id="img-frame", frame_name="mj-image-Frame", images=images),
        ContentGroup(frame_node_id="txt-frame", frame_name="mj-text-Frame", texts=texts),
    ]


def _caption_section(
    section_type: EmailSectionType = EmailSectionType.HERO,
    *,
    peel_row_id: str | None = _ROW,
    images: list[ImagePlaceholder] | None = None,
    texts: list[TextBlock] | None = None,
    buttons: list[ButtonElement] | None = None,
    groups: list[ContentGroup] | None = None,
) -> EmailSection:
    imgs = [_image()] if images is None else images
    txts = [_caption()] if texts is None else texts
    return EmailSection(
        section_type=section_type,
        node_id="col",
        node_name="mj-column",
        texts=txts,
        images=imgs,
        buttons=buttons or [],
        width=272,
        height=388.61,
        peel_row_id=peel_row_id,
        child_content_groups=_groups(imgs, txts) if groups is None else groups,
    )


# ── Minimal Figma node tree (generality rule) ──


def _frame(
    node_id: str, name: str, *, y: float, h: float, children: list[DesignNode], **kw: object
) -> DesignNode:
    return DesignNode(
        id=node_id,
        name=name,
        type=DesignNodeType.FRAME,
        y=y,
        height=h,
        children=children,
        **kw,  # type: ignore[arg-type]
    )


def _caption_column(i: int, caption: str, *, x: float, y: float) -> DesignNode:
    image = DesignNode(
        id=f"c{i}-img",
        name="mj-image",
        type=DesignNodeType.IMAGE,
        x=x,
        y=y,
        width=272,
        height=362,
    )
    text = DesignNode(
        id=f"c{i}-txt",
        name="mj-text",
        type=DesignNodeType.TEXT,
        x=x,
        y=y + 374,
        width=272,
        height=14,
        text_content=caption,
        font_size=12.0,
        line_height_px=14.0,
        text_color="#333333",
        text_align="left",
    )
    return _frame(
        f"c{i}",
        "mj-column",
        x=x,
        y=y,
        h=388,
        width=272,
        children=[
            _frame(f"c{i}-if", "mj-image-Frame", x=x, y=y, h=362, width=272, children=[image]),
            _frame(f"c{i}-tf", "mj-text-Frame", x=x, y=y + 362, h=26, width=272, children=[text]),
        ],
    )


def _caption_row_structure() -> DesignFileStructure:
    def text_section(node_id: str, y: float, words: str) -> DesignNode:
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
        col = _frame(f"{node_id}-c", "mj-column", x=0, y=y, h=200, width=600, children=[txt])
        return _frame(node_id, "mj-section", x=0, y=y, h=200, width=600, children=[col])

    section = _frame(
        "row",
        "mj-section",
        x=0,
        y=328,
        h=388,
        width=600,
        children=[
            _caption_column(0, "Caption one", x=16, y=328),
            _caption_column(1, "Caption two", x=312, y=328),
        ],
    )
    wrapper = _frame(
        "wrap", "mj-wrapper", x=0, y=300, h=440, width=600, fill_color="#204020", children=[section]
    )
    body = [
        text_section("top", 0, "A paragraph of body copy that opens the email."),
        wrapper,
        text_section("bottom", 800, "A closing paragraph of body copy for the email."),
    ]
    page = DesignNode(id="page", name="Email", type=DesignNodeType.PAGE, children=body)
    return DesignFileStructure(file_name="caption-row", pages=[page])


class TestNodeTreeRouting:
    def test_image_caption_row_routes_to_td_not_hero(self) -> None:
        layout = analyze_layout(_caption_row_structure())
        row = [s for s in layout.sections if s.peel_row_id is not None]
        # Precondition: the row is peeled, and each member holds one image and a caption.
        assert len(row) == 2
        assert all(len(s.images) == 1 and len(s.texts) == 1 for s in row)

        matches = {m.section.node_id: m for m in match_all(layout.sections)}
        for s in row:
            m = matches[s.node_id]
            assert m.component_slug not in _BG_IMAGE_SLUGS, (s.node_id, m.component_slug)
            assert m.component_slug == "td", (s.node_id, m.component_slug)
            (content,) = m.slot_fills
            assert _img_tag_with_src(content.value, s.images[0].node_id), s.node_id
            assert s.texts[0].content in content.value


# ── Matcher rules ──


class TestMatcherRules:
    def test_hero_typed_peel_caption_routes_to_td(self) -> None:
        assert match_section(_caption_section(), 0).component_slug == "td"

    @pytest.mark.parametrize(
        "section",
        [
            pytest.param(_caption_section(peel_row_id=None), id="not-peel"),
            pytest.param(
                _caption_section(buttons=[ButtonElement(node_id="b", text="Shop")]),
                id="has-button",
            ),
            pytest.param(_caption_section(images=[_image(width=42, height=42)]), id="icon-size"),
            pytest.param(
                _caption_section(images=[_image("a"), _image("b")]),
                id="two-images",
            ),
            pytest.param(
                _caption_section(
                    images=[
                        ImagePlaceholder(
                            node_id="img1",
                            node_name="tile-Frame",
                            width=272,
                            height=362.61,
                            is_background=True,
                        )
                    ]
                ),
                id="background-fill-under-caption",
            ),
            pytest.param(_caption_section(texts=[_caption("   ")]), id="blank-caption"),
            pytest.param(_caption_section(texts=[_caption("Lorem ipsum")]), id="placeholder"),
            pytest.param(
                _caption_section(
                    texts=[
                        _caption("Caption one"),
                        _caption("Caption two", node_id="t2"),
                        _caption("Caption three", node_id="t3"),
                    ]
                ),
                id="three-texts",
            ),
            pytest.param(
                _caption_section(
                    groups=list(reversed(_groups([_image()], [_caption()]))),
                ),
                id="caption-before-image",
            ),
        ],
    )
    def test_non_caption_shapes_keep_their_slug(self, section: EmailSection) -> None:
        assert _is_image_caption_column(section) is False

    def test_text_on_background_tile_keeps_hero_block(self) -> None:
        """R1 F1: a frame image fill with the caption on top is an overlay tile, not a cell."""
        bg = ImagePlaceholder(
            node_id="img1", node_name="tile-Frame", width=272, height=362.61, is_background=True
        )
        assert match_section(_caption_section(images=[bg]), 0).component_slug == "hero-block"


class TestRouteScope:
    """Round 2: the route replaces only a background-image seed, and reads order robustly."""

    @pytest.mark.parametrize("section_type", [EmailSectionType.CONTENT, EmailSectionType.HEADER])
    def test_non_bg_image_type_keeps_its_slug(self, section_type: EmailSectionType) -> None:
        section = _caption_section(section_type)
        today, _ = _match_by_type(section)
        assert today not in _BG_IMAGE_SLUGS  # precondition: nothing to replace
        assert match_section(section, 0).component_slug == today

    def test_no_content_groups_routes_image_first(self) -> None:
        section = _caption_section(groups=[])
        m = match_section(section, 0)
        assert m.component_slug == "td"
        (content,) = m.slot_fills
        img = _img_tag_with_src(content.value, "img1")
        assert img is not None
        assert img.start() < content.value.find("Caption one")

    def test_same_group_image_first_routes(self) -> None:
        img, cap = _image(), _caption()
        group = ContentGroup(
            frame_node_id="cell",
            frame_name="mj-column",
            images=[img],
            texts=[cap],
            content_order=(img.node_id, cap.node_id),
        )
        section = _caption_section(images=[img], texts=[cap], groups=[group])
        assert match_section(section, 0).component_slug == "td"

    @pytest.mark.parametrize(
        "groups",
        [
            pytest.param(_groups([_image()], [])[:1], id="caption-in-no-group"),
            pytest.param(_groups([], [_caption()])[1:], id="image-in-no-group"),
        ],
    )
    def test_member_missing_from_groups_declines(self, groups: list[ContentGroup]) -> None:
        """M10: groups present, but the caption or the image is in none of them."""
        section = _caption_section(groups=groups)
        assert section.child_content_groups  # precondition: groups are present
        assert match_section(section, 0).component_slug != "td"

    def test_same_group_caption_first_declines(self) -> None:
        img, cap = _image(), _caption()
        group = ContentGroup(
            frame_node_id="cell",
            frame_name="mj-column",
            images=[img],
            texts=[cap],
            content_order=(cap.node_id, img.node_id),
        )
        section = _caption_section(images=[img], texts=[cap], groups=[group])
        assert _is_image_caption_column(section) is False


class TestCellHtml:
    def test_cell_html_img_then_caption(self) -> None:
        fills = _fills_image_caption_column(_caption_section(), {"img1": _IMG_URL})
        assert len(fills) == 1
        (fill,) = fills
        assert fill.slot_id == "content"
        html = fill.value
        img = _img_tag_with_src(html, _IMG_URL)
        assert img is not None
        img_tag = html[img.start() : html.find(">", img.start()) + 1]
        assert 'width="272"' in img_tag and "width:100%" in img_tag
        caption = re.search(r'<td style="([^"]*)">Caption one', html)
        assert caption is not None
        assert img.start() < caption.start()
        style = caption.group(1)
        assert "padding:12px 0 0" in style
        assert "font-size:12px" in style and "text-align:left" in style
        assert "background-image" not in html
        assert not re.search(r"<(?:p|h[1-6]|div)\b", html)

    def test_caption_gap_from_geometry(self) -> None:
        """Column 388.61 - image 362.61 - caption line 13.59 = 12.41 -> 12px."""
        fills = _fills_image_caption_column(_caption_section(), image_urls=None)
        assert len(fills) == 1
        assert "padding:12px 0 0;" in fills[0].value

    def test_caption_gap_zero_without_line_height(self) -> None:
        caption = TextBlock(
            node_id="t1",
            content="Caption one",
            font_family="Courier New",
            font_size=12.0,
            line_height=None,
            text_align="left",
        )
        fills = _fills_image_caption_column(_caption_section(texts=[caption]), image_urls=None)
        assert len(fills) == 1
        assert "padding:0px 0 0;" in fills[0].value

    def test_tree_path_keeps_the_img(self) -> None:
        """R4: the fill reaches the tree path as HTML, not tag-stripped text."""
        section = _caption_section()
        fills = _fills_image_caption_column(section, {"img1": _IMG_URL})
        assert len(fills) == 1
        value = _fill_to_slot_value(fills[0], section)
        assert isinstance(value, HtmlSlot)
        assert "<img" in value.html and "Caption one" in value.html


class TestVlmGuard:
    async def test_vlm_bg_image_slug_rejected_for_peel_member(self) -> None:
        """R5: a VLM-picked background-image seed never replaces a peel member's match."""
        section = EmailSection(
            section_type=EmailSectionType.CONTENT,
            node_id="n",
            node_name="Ambiguous",
            width=272,
            height=300,
            peel_row_id=_ROW,
        )
        heuristic = match_section(section, 0)
        # Precondition: low confidence, so the VLM is consulted.
        assert heuristic.confidence < 0.6
        settings = type(
            "S", (), {"design_sync": type("DS", (), {"vlm_fallback_enabled": True})()}
        )()
        vlm = AsyncMock(
            return_value=VLMClassificationResult(component_type="hero-block", confidence=0.9)
        )
        with (
            patch("app.core.config.get_settings", return_value=settings),
            patch("app.design_sync.vlm_classifier.vlm_classify_section", vlm),
        ):
            m = await match_section_with_vlm_fallback(
                section, 0, screenshot=b"png", candidate_types=["hero-block", "text-block"]
            )
        vlm.assert_awaited_once()
        assert m.component_slug == heuristic.component_slug


# ── Checked set ──

# ``background-image`` in an inline style or a ``<style>`` block (``hotspot``,
# ``image-swap``), or a VML fill/image.
_BG_IMAGE_SEED_RE = re.compile(r"background-image\s*:|<v:fill\b|<v:image\b")


def test_bg_image_set_matches_the_seeds() -> None:
    """Checked set: ``_BG_IMAGE_SLUGS`` == the seeds that paint a background image."""
    seeds = {p.stem for p in _SEEDS_DIR.glob("*.html") if _BG_IMAGE_SEED_RE.search(p.read_text())}
    assert seeds  # precondition: the seed directory was found
    assert seeds == _BG_IMAGE_SLUGS


# ── _outer target on the real seeds (legacy, no _outer class) ──

_COLOR = "#123456"
_COLOR_DECL_RE = re.compile(r"background-color:\s*#123456")
_FIRST_VISIBLE_TABLE_RE = re.compile(
    r'<table\b(?=[^>]*\brole="presentation")(?=[^>]*\bwidth="100%")[^>]*>'
)
# The nine seeds where the legacy first-match lands on an overlay or CTA chrome (D2).
_D2_SEEDS = frozenset(
    {
        "hero-block",
        "video-placeholder-overlay",
        "cta-button",
        "hero-split",
        "hero-asymmetric",
        "hero-asymmetric-reverse",
        "hero-video",
        "product-grid",
        "video-placeholder-inline",
    }
)


@pytest.fixture(scope="module")
def renderer() -> ComponentRenderer:
    r = ComponentRenderer(container_width=600)
    r.load()
    return r


def _new_outer(r: ComponentRenderer, seed: str) -> str:
    return r._apply_token_overrides(seed, [TokenOverride("background-color", "_outer", _COLOR)])


# Today's legacy ``_outer`` branch, frozen here (copied from ``component_renderer.py``
# at 34da3dc7: ``_replace_first_css_prop``, ``_replace_bg_class_color``,
# ``_insert_first_table_bg_color``) so the reference cannot move with the fix.
_LEGACY_BG_CLASS_BGCOLOR_RE = re.compile(
    r'(<(?:table|td)\b[^>]*class="[^"]*(?:'
    + "|".join(re.escape(c) for c in _BG_CLASSES)
    + r')[^"]*"[^>]*style="[^"]*?)'
    r"background-color:\s*[^;\"]+([;\"\'])"
)


def _legacy_first_table_insert(html_str: str, color: str) -> str:
    safe = html_escape(color, quote=True)

    def _inject(match: re.Match[str]) -> str:
        tag = match.group(0)
        if 'style="' in tag:
            tag = tag.replace('style="', f'style="background-color:{safe};', 1)
        else:
            tag = f'{tag[:-1]} style="background-color:{safe};">'
        if "bgcolor=" not in tag:
            tag = f'{tag[:-1]} bgcolor="{safe}">'
        return tag

    return _FIRST_VISIBLE_TABLE_RE.sub(_inject, html_str, count=1)


def _legacy_outer(seed: str) -> str:
    """Reference: the legacy branch of ``_apply_token_overrides`` as of 34da3dc7."""
    replaced = re.sub(
        r'(style="[^"]*?)background-color:\s*[^;"]+(;?)',
        rf"\g<1>background-color:{_COLOR}\g<2>",
        seed,
        count=1,
    )
    safe = html_escape(_COLOR, quote=True)
    replaced = _LEGACY_BG_CLASS_BGCOLOR_RE.sub(rf"\g<1>background-color:{safe}\g<2>", replaced)
    if replaced == seed:
        replaced = _legacy_first_table_insert(seed, _COLOR)
    return replaced


def _bg_image_table(html: str) -> str:
    m = re.search(r'<table\b[^>]*style="[^"]*background-image[^>]*>', html)
    assert m is not None
    return m.group(0)


class TestOuterTarget:
    def test_overlay_untouched_hero_block(self, renderer: ComponentRenderer) -> None:
        seed = renderer._templates["hero-block"]
        out = _new_outer(renderer, seed)
        assert re.search(r'class="hero-overlay"[^>]*background-color:\s*rgba\(0,0,0,0\.4\)', out)
        table = _bg_image_table(out)
        assert _COLOR_DECL_RE.search(table), table
        assert f'bgcolor="{_COLOR}"' in table, table

    def test_overlay_untouched_video_overlay(self, renderer: ComponentRenderer) -> None:
        seed = renderer._templates["video-placeholder-overlay"]
        out = _new_outer(renderer, seed)
        assert re.search(r"<td\b[^>]*background-color:\s*rgba\(0,0,0,0\.55\)", out)
        assert _COLOR_DECL_RE.search(_bg_image_table(out))

    @pytest.mark.parametrize(
        ("slug", "button_color"),
        [("cta-button", "#0066cc"), ("hero-split", "#2563eb"), ("hero-video", "#2563eb")],
    )
    def test_cta_chrome_untouched(
        self, renderer: ComponentRenderer, slug: str, button_color: str
    ) -> None:
        seed = renderer._templates[slug]
        assert button_color in seed  # precondition
        out = _new_outer(renderer, seed)
        assert out.count(button_color) == seed.count(button_color)
        table = _FIRST_VISIBLE_TABLE_RE.search(out)
        assert table is not None
        assert _COLOR_DECL_RE.search(table.group(0)), table.group(0)

    @pytest.mark.parametrize("slug", ["footer-centered", "column-layout-2", "text-block"])
    def test_surface_cells_still_targeted(self, renderer: ComponentRenderer, slug: str) -> None:
        seed = renderer._templates[slug]
        out = _new_outer(renderer, seed)
        assert out != seed  # precondition: the override lands somewhere
        assert out == _legacy_outer(seed)

    def test_outer_rule_changes_exactly_the_d2_seeds(self, renderer: ComponentRenderer) -> None:
        stems = sorted(p.stem for p in _SEEDS_DIR.glob("*.html"))
        legacy = [s for s in stems if not _OUTER_CLASS_PRESENT_RE.search(renderer._templates[s])]
        assert _D2_SEEDS <= set(legacy)  # precondition: every D2 seed is on the legacy path
        changed = {
            s
            for s in legacy
            if _new_outer(renderer, renderer._templates[s]) != _legacy_outer(renderer._templates[s])
        }
        assert changed == _D2_SEEDS

    @pytest.mark.parametrize(
        "slug",
        ["product-grid", "hero-asymmetric", "hero-asymmetric-reverse", "video-placeholder-inline"],
    )
    def test_cta_chrome_lands_on_surface(self, renderer: ComponentRenderer, slug: str) -> None:
        seed = renderer._templates[slug]
        button_color = "#0066cc"
        assert button_color in seed  # precondition
        out = _new_outer(renderer, seed)
        assert out.count(button_color) == seed.count(button_color)
        table = _FIRST_VISIBLE_TABLE_RE.search(out)
        assert table is not None
        assert _COLOR_DECL_RE.search(table.group(0)), table.group(0)
        assert f'bgcolor="{_COLOR}"' in table.group(0), table.group(0)

    def test_surface_table_holding_cta_is_not_chrome(self, renderer: ComponentRenderer) -> None:
        """M11: ``announcement-bar``'s first bg is its surface table, whose first cell holds a CTA."""
        seed = renderer._templates["announcement-bar"]
        assert not _OUTER_CLASS_PRESENT_RE.search(seed)  # precondition: legacy path
        assert _new_outer(renderer, seed) == _legacy_outer(seed)

    def test_product_grid_cta_anchor_keeps_colour(self, renderer: ComponentRenderer) -> None:
        """M12: the ``product_1_cta`` anchor is CTA chrome."""
        out = _new_outer(renderer, renderer._templates["product-grid"])
        assert re.search(r'<a\b[^>]*data-slot="product_1_cta"[^>]*background-color:\s*#0066cc', out)


def _typical_fills(seed: str) -> list[SlotFill]:
    """One plausible fill per seed slot: anchors get a URL, images a src, the rest copy."""
    fills: list[SlotFill] = []
    seen: set[str] = set()
    for m in re.finditer(r'<([a-z]+)\b[^>]*\bdata-slot="([^"]+)"', seed):
        tag, slot = m.groups()
        if slot in seen:
            continue
        seen.add(slot)
        if tag == "a":
            fills.append(SlotFill(slot, "https://example.com/shop", slot_type="cta"))
        elif tag == "img":
            fills.append(SlotFill(slot, "https://example.com/i.png", slot_type="image"))
        elif slot.endswith(("_image", "_url")):
            fills.append(SlotFill(slot, "https://example.com/i.png"))
        else:
            fills.append(SlotFill(slot, "Sample copy"))
    return fills


def _rendered(r: ComponentRenderer, slug: str) -> tuple[ComponentMatch, str]:
    match = ComponentMatch(
        section_idx=0,
        section=_caption_section(peel_row_id=None),
        component_slug=slug,
        slot_fills=_typical_fills(r._templates[slug]),
        token_overrides=[TokenOverride("background-color", "_outer", _COLOR)],
    )
    return match, r.render_section(match).html


class TestRenderedOuter:
    """F3: the ``_outer`` target holds on filled, rendered HTML, not only raw seeds."""

    @pytest.mark.parametrize("slug", sorted(_D2_SEEDS))
    def test_rendered_d2_colour_lands_on_surface(
        self, renderer: ComponentRenderer, slug: str
    ) -> None:
        _, out = _rendered(renderer, slug)
        table = _FIRST_VISIBLE_TABLE_RE.search(out)
        assert table is not None
        assert _COLOR_DECL_RE.search(table.group(0)), table.group(0)
        assert f'bgcolor="{_COLOR}"' in table.group(0), table.group(0)

    @pytest.mark.parametrize("slug", ["footer-centered", "text-block", "column-layout-2"])
    def test_rendered_surface_seed_matches_legacy(
        self, renderer: ComponentRenderer, slug: str
    ) -> None:
        match, out = _rendered(renderer, slug)

        def legacy(html_str: str, _overrides: list[TokenOverride]) -> str:
            return _legacy_outer(html_str)

        with patch.object(renderer, "_apply_token_overrides", legacy):
            reference = renderer.render_section(match).html
        assert _COLOR in out  # precondition: the override landed
        assert out == reference


# ── Corpus invariants ──


def _peel_members(matches: list[ComponentMatch]) -> list[ComponentMatch]:
    return [m for m in matches if m.section.peel_row_id is not None]


@pytest.mark.skipif(not _live_cases(), reason="data/debug fixtures not present")
@pytest.mark.parametrize("case", _live_cases())
class TestCorpusInvariants:
    def test_no_peel_member_gets_a_bg_image_seed(self, case: str) -> None:
        matches, _ = _converter_matches(case)
        for m in _peel_members(matches):
            assert m.component_slug not in _BG_IMAGE_SLUGS, (
                case,
                m.section.node_id,
                m.component_slug,
            )

    def test_peel_member_images_reach_the_output_as_img(self, case: str) -> None:
        matches, html = _converter_matches(case)
        for m in _peel_members(matches):
            for img in m.section.images:
                assert _img_tag_with_src(html, img.node_id), (case, m.section.node_id, img.node_id)


# c5 (maap) two-up: column node id -> its image node id.
_CAPTION_CELLS_C5 = {"2833:1643": "2833:1645", "2833:1650": "2833:1652"}


@pytest.mark.skipif(not (_DEBUG_DIR / "5").is_dir(), reason="data/debug fixtures not present")
def test_c5_caption_cells_compile_on_the_tree_path() -> None:
    """R4: the real c5 caption cells compile through the tree bridge with image and caption.

    Compiles only the caption-cell matches; the whole-case tree path is pinned by
    :func:`test_c5_whole_case_tree_path_does_not_fall_back`.
    """
    from app.components.tree_compiler import TreeCompiler
    from app.design_sync.diagnose.report import load_structure_from_json, load_tokens_from_json
    from app.design_sync.figma.tree_normalizer import normalize_tree
    from app.design_sync.tree_bridge import build_email_tree

    case_dir = _DEBUG_DIR / "5"
    structure, _ = normalize_tree(load_structure_from_json(case_dir / "structure.json"))
    layout = analyze_layout(structure)
    cells = [m for m in match_all(layout.sections) if m.section.node_id in _CAPTION_CELLS_C5]
    assert len(cells) == len(_CAPTION_CELLS_C5)
    for m in cells:
        assert m.component_slug == "td", (m.section.node_id, m.component_slug)

    tree = build_email_tree(layout, cells, load_tokens_from_json(case_dir / "tokens.json"))
    html = TreeCompiler().compile(tree).html

    for m in cells:
        assert _img_tag_with_src(html, _CAPTION_CELLS_C5[m.section.node_id]), m.section.node_id
        for t in m.section.texts:
            assert t.content in html, (m.section.node_id, t.content)


@pytest.mark.skipif(not (_DEBUG_DIR / "5").is_dir(), reason="data/debug fixtures not present")
def test_c5_whole_case_tree_path_does_not_fall_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """R1 F2: c5's tree leg of ``ce-9-tree-path-corpus-compile-fallback`` stays closed.

    Before CE-8 the caption columns matched ``hero-block`` and the compile raised
    ``slot hero_image not defined``, so ``convert_document`` fell back to the
    legacy renderer and ``result.tree`` was ``None``.
    """
    from app.core.config import get_settings
    from app.design_sync.converter_service import DesignConverterService
    from app.design_sync.diagnose.report import load_structure_from_json, load_tokens_from_json
    from app.design_sync.email_design_document import EmailDesignDocument

    ds = get_settings().design_sync
    monkeypatch.setattr(ds, "tree_bridge_enabled", True)
    monkeypatch.setattr(ds, "section_cache_enabled", False)

    case_dir = _DEBUG_DIR / "5"
    document = EmailDesignDocument.from_legacy(
        load_structure_from_json(case_dir / "structure.json"),
        load_tokens_from_json(case_dir / "tokens.json"),
    )
    result = DesignConverterService().convert_document(document, output_format="tree")

    assert result.tree is not None, "c5 tree path fell back to the legacy renderer"
    for img_id in _CAPTION_CELLS_C5.values():
        assert _img_tag_with_src(result.html, img_id), img_id
