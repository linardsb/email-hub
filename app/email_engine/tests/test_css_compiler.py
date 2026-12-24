# pyright: reportUnknownParameterType=false, reportMissingParameterType=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportCallIssue=false
"""Tests for the email CSS compiler (Phase 19.3)."""

from __future__ import annotations

from collections.abc import Generator
from typing import Literal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.core.config.misc import EmailEngineConfig
from app.core.rate_limit import limiter
from app.email_engine.css_compiler.compiler import CompilationResult, EmailCSSCompiler, OptimizedCSS
from app.email_engine.css_compiler.conversions import (
    CSSConversion,
    get_conversions_for_property,
    resolve_css_variables,
    should_remove_property,
)
from app.email_engine.css_compiler.inliner import inline_styles
from app.email_engine.css_compiler.shorthand import expand_shorthands
from app.email_engine.exceptions import UnknownTargetClientError
from app.email_engine.schemas import BuildRequest, CSSCompileResponse
from app.email_engine.service import EmailEngineService
from app.email_engine.tests.conftest import (
    effective_style,
    squash,
    style_blocks,
    style_of,
)
from app.email_engine.tests.conftest import make_mock_registry as _mock_registry
from app.knowledge.ontology.registry import load_ontology
from app.main import app

BASE = "/api/v1/email"

MINIMAL_HTML = "<!DOCTYPE html><html><head></head><body><p>Hello</p></body></html>"

STYLE_HTML = (
    "<!DOCTYPE html><html><head>"
    "<style>.hero { color: red; font-size: 16px; }</style>"
    "</head><body><div class='hero'>Hello</div></body></html>"
)

MSO_HTML = (
    "<!DOCTYPE html><html><head></head><body>"
    "<!--[if mso]><table><tr><td>MSO only</td></tr></table><![endif]-->"
    "<p>Normal content</p></body></html>"
)

# In the ontology under these ids, unlike "gmail" or "outlook_2019".
REAL_CLIENTS = ["outlook_2019_win", "gmail_web"]

MSO_FLEX_BLOCK = (
    "<!--[if mso]>"
    "<style>.m { display: flex;  z-index: 2; }</style>"
    "<table style='display:flex; z-index:2'><tr>"
    '<td style="padding:  0; color:#444444">MSO only</td></tr></table>'
    "<![endif]-->"
)

Method = Literal["optimize_css", "compile"]


def _doc(attributes: str, *, css: str = "", head: str = "", body: str = "") -> str:
    """A full email document with one <td> that carries the given attributes."""
    style = f"<style>{css}</style>" if css else ""
    return (
        f"<!DOCTYPE html><html><head>{style}{head}</head><body>{body}"
        f"<table><tr><td {attributes}>Hello</td></tr></table></body></html>"
    )


def _run(method: Method, html: str) -> CompilationResult | OptimizedCSS:
    compiler = EmailCSSCompiler(target_clients=REAL_CLIENTS)
    return compiler.compile(html) if method == "compile" else compiler.optimize_css(html)


def _assert_one_removal_and_one_conversion(result: CompilationResult | OptimizedCSS) -> None:
    assert len(result.removed_properties) == 1
    assert result.removed_properties[0].startswith("z-index")
    assert [(c.original_value, c.replacement_value) for c in result.conversions] == [
        ("flex", "table")
    ]


def _make_user(role: str = "developer") -> User:
    u = User(email=f"{role}@test.com", hashed_password="x", role=role)
    u.id = 1
    return u


# ── Conversion Tests ──


class TestConversions:
    def test_get_conversions_no_fallback(self) -> None:
        """Returns empty when no fallback exists."""
        reg = _mock_registry(support_none=True, has_fallback=False)
        result = get_conversions_for_property("display", "flex", ["outlook_2019"], registry=reg)
        assert result == []

    def test_get_conversions_with_fallback(self) -> None:
        """Returns conversion when fallback exists."""
        reg = _mock_registry(support_none=True, has_fallback=True)
        result = get_conversions_for_property("display", "flex", ["outlook_2019"], registry=reg)
        assert len(result) == 1
        assert result[0].replacement_property == "display"
        assert result[0].replacement_value == "block"
        assert "outlook_2019" in result[0].affected_clients

    def test_get_conversions_all_supported(self) -> None:
        """Returns empty when all clients support the property."""
        reg = _mock_registry(support_none=False)
        result = get_conversions_for_property("color", "red", ["gmail_web"], registry=reg)
        assert result == []

    def test_should_remove_unknown_property(self) -> None:
        """Unknown property (not in ontology) should NOT be removed."""
        reg = MagicMock()
        reg.find_property_by_name.return_value = None
        assert should_remove_property("fake-property", None, ["gmail_web"], registry=reg) is False

    def test_should_remove_unsupported_no_fallback(self) -> None:
        """Unsupported property with no fallback should be removed."""
        reg = _mock_registry(support_none=True, has_fallback=False)
        assert should_remove_property("display", "flex", ["outlook_2019"], registry=reg) is True

    def test_should_not_remove_if_some_clients_support(self) -> None:
        """Property should NOT be removed if even one client supports it."""
        from app.knowledge.ontology.types import SupportLevel

        reg = _mock_registry(support_none=True)
        # Override: first client NONE, second FULL
        reg.get_support.side_effect = [SupportLevel.NONE, SupportLevel.FULL]
        assert (
            should_remove_property("display", "flex", ["outlook_2019", "gmail_web"], registry=reg)
            is False
        )

    def test_should_remove_all_unsupported_no_fallback(self) -> None:
        """All clients unsupported + no fallback → remove."""
        from app.knowledge.ontology.types import SupportLevel

        reg = _mock_registry(support_none=True, has_fallback=False)
        reg.get_support.side_effect = [SupportLevel.NONE, SupportLevel.NONE]
        assert (
            should_remove_property(
                "display", "flex", ["outlook_2019", "outlook_2016"], registry=reg
            )
            is True
        )

    def test_should_remove_partial_support_returns_false(self) -> None:
        """At least one client supports it → do NOT remove."""
        from app.knowledge.ontology.types import SupportLevel

        reg = _mock_registry(support_none=True, has_fallback=False)
        reg.get_support.side_effect = [SupportLevel.NONE, SupportLevel.FULL]
        assert (
            should_remove_property("display", "flex", ["outlook_2019", "gmail_web"], registry=reg)
            is False
        )

    def test_resolve_css_variables_basic(self) -> None:
        """Resolves var(--x) references."""
        css = "color: var(--brand-color); font-size: var(--size)"
        result = resolve_css_variables(css, {"brand-color": "#ff0000", "size": "16px"})
        assert "#ff0000" in result
        assert "16px" in result

    def test_resolve_css_variables_with_defaults(self) -> None:
        """Falls back to default value when variable not found."""
        css = "color: var(--missing, blue)"
        result = resolve_css_variables(css, {})
        assert "blue" in result

    def test_resolve_css_variables_no_default_keeps_var(self) -> None:
        """Keeps var() reference when no variable and no default."""
        css = "color: var(--missing)"
        result = resolve_css_variables(css, {})
        assert "var(--missing)" in result


# ── Inliner Tests ──


class TestInliner:
    def test_inline_styles_basic(self) -> None:
        """Applies the document's own CSS rules as inline styles."""
        html = (
            "<html><head><style>.test { color: red }</style></head>"
            "<body><p class='test'>Hello</p></body></html>"
        )
        result = inline_styles(html)
        assert 'style="color: red"' in result

    def test_inline_styles_merges_existing(self) -> None:
        """Existing inline styles take precedence."""
        html = (
            "<html><head><style>.test { color: red; font-size: 16px }</style></head>"
            '<body><p class="test" style="color: blue">Hello</p></body></html>'
        )
        # Existing color:blue should win over stylesheet color:red
        assert effective_style(inline_styles(html), ".test") == {
            "color": "blue",
            "font-size": "16px",
        }

    def test_inline_styles_leaves_style_with_media_attribute(self) -> None:
        """<style media="print"> is conditional, so its rules are never inlined."""
        block = '<style media="print">.x { color: #111111 }</style>'
        result = inline_styles(_doc('class="x"', head=block))
        assert block in result
        assert style_of(result, ".x") == ""

    @pytest.mark.parametrize(
        ("opener", "closer"),
        [
            ("{{#if promo}}", "{{/if}}"),
            ("{% if promo %}", "{% endif %}"),
            ("<% if (promo) { %>", "<% } %>"),
            ("%%[ IF @promo THEN ]%%", "%%[ ENDIF ]%%"),
        ],
        ids=["handlebars", "liquid", "jssp", "ampscript"],
    )
    def test_inline_styles_leaves_style_with_template_code(self, opener: str, closer: str) -> None:
        """Its rules may be conditional, so the block stays whole and none is inlined."""
        block = (
            f"<style>.x {{ color: #111111 }}\n{opener} .x {{ width: 1px }} {closer}\n"
            ".x { margin: 0 }</style>"
        )
        result = inline_styles(_doc('class="x"', head=block))
        assert block in result
        assert style_of(result, ".x") == ""


# ── CSS Is Edited In Place (#574, #573): real ontology, no mock ──


@pytest.mark.parametrize("method", ["optimize_css", "compile"])
class TestCSSSurvives:
    """What the author wrote is still there after either method."""

    def test_first_declaration_survives(self, method: Method) -> None:
        """#573: the style value does not start with '.', so its first declaration counts."""
        style = "font-size: 16px; color: #444444"
        result = _run(method, _doc(f'class="x" style="{style}"'))
        assert style_of(result.html, ".x") == style

    @pytest.mark.parametrize(
        "attribute",
        [
            """style="font-family: Arial, 'Segoe UI', sans-serif; color: #444444\"""",
            """style='font-family: Arial, "Segoe UI", sans-serif; color: #444444'""",
            'style="font-family: Arial, &quot;Segoe UI&quot;, sans-serif; color: #444444"',
            """style="font-family: 'Brand; Sans', serif; color: #444444\"""",
        ],
        ids=["single-in-double", "double-in-single", "entities", "semicolon-in-name"],
    )
    def test_quoted_font_name_survives(self, method: Method, attribute: str) -> None:
        html = _doc(f'class="x" {attribute} width="600"')
        cell = BeautifulSoup(_run(method, html).html, "html.parser").select_one(".x")
        source = BeautifulSoup(html, "html.parser").select_one(".x")
        assert cell is not None
        assert source is not None
        assert cell.attrs == source.attrs

    def test_quotes_from_a_css_variable_are_escaped(self, method: Method) -> None:
        compiler = EmailCSSCompiler(
            target_clients=REAL_CLIENTS, css_variables={"f": '"Brand Sans", Arial'}
        )
        html = _doc('class="x" style="font-family: var(--f); color: #444444"')
        result = getattr(compiler, method)(html)
        assert style_of(result.html, ".x") == 'font-family: "Brand Sans", Arial; color: #444444'

    @pytest.mark.parametrize(
        "rule",
        [
            ":root { color-scheme: light dark; }",
            ".x:hover { color: #ff0000; }",
            "[data-ogsc] .x { color: #eeeeee !important; }",
        ],
    )
    def test_rule_that_cannot_be_inlined_stays(self, method: Method, rule: str) -> None:
        result = _run(method, _doc('class="x"', css=rule))
        assert squash("".join(style_blocks(result.html))) == squash(rule)

    def test_every_rule_stays_inside_its_media_query(self, method: Method) -> None:
        media = (
            "@media (prefers-color-scheme: dark) { .a { color: #eeeeee } .x { font-size: 30px } }"
        )
        result = _run(method, _doc('class="x" style="font-size: 14px"', css=media))
        assert squash("".join(style_blocks(result.html))) == squash(media)
        assert style_of(result.html, ".x") == "font-size: 14px"

    @pytest.mark.parametrize(
        "declaration",
        [
            "color: #111111 !important",
            "width: calc(100% - 20px)",
            "background-image: linear-gradient(90deg, #000000, #ffffff)",
            "background-image: url(data:image/png;base64,iVBORw0KGgo=)",
        ],
        ids=["important", "calc", "gradient", "data-url"],
    )
    def test_value_survives(self, method: Method, declaration: str) -> None:
        rule = f".x:hover {{ {declaration} }}"
        result = _run(method, _doc(f'class="x" style="{declaration}"', css=rule))
        assert style_of(result.html, ".x") == declaration
        assert squash("".join(style_blocks(result.html))) == squash(rule)

    def test_mso_block_is_byte_identical(self, method: Method) -> None:
        html = _doc('class="x"', body=MSO_FLEX_BLOCK)
        assert MSO_FLEX_BLOCK in _run(method, html).html

    def test_template_tags_in_style_attribute_survive(self, method: Method) -> None:
        conditional = "{% if x %}border-bottom: 1px solid #eee;{% endif %}"
        html = _doc(
            f'class="x" style="padding: 10px 0; {conditional}"', css=".x { color: #111111 }"
        )
        assert conditional in style_of(_run(method, html).html, ".x")

    def test_unbalanced_block_is_unchanged_and_warned_about_once(self, method: Method) -> None:
        css = "\n  .x { color: red;\n  .y { font-size: 14px }\n"
        result = _run(method, _doc('class="x"', css=css))
        assert style_blocks(result.html) == [css]
        assert len(result.warnings) == 1


def test_long_mso_block_is_byte_identical() -> None:
    """A block over 200 KB is not cut off by a bounded pattern."""
    block = MSO_FLEX_BLOCK.replace("MSO only", "MSO only " * 25_000)
    assert len(block) > 200_000
    html = _doc('class="x"', body=block)
    assert EmailCSSCompiler(target_clients=REAL_CLIENTS).optimize_css(html).html == html


class TestOntologyEdits:
    """z-index has no support and no fallback, display:flex falls back to display:table."""

    @pytest.mark.parametrize(
        ("css", "expected"),
        [
            (
                ".x { color: #111111; display: flex !important; z-index: 2 }",
                ".x{color:#111111;display:table!important}",
            ),
            (
                "@media (max-width: 600px) { .x { z-index: 2; display: flex !important } }",
                "@media(max-width:600px){.x{display:table!important}}",
            ),
            (
                ".x { z-index: 2 /* c */; display: flex !important /* c */ }",
                ".x{display:table!important}",
            ),
        ],
        ids=["rule", "media", "comment-in-declaration"],
    )
    def test_removes_and_converts_in_style_block(self, css: str, expected: str) -> None:
        result = _run("optimize_css", _doc('class="x"', css=css))
        assert squash("".join(style_blocks(result.html))) == expected
        _assert_one_removal_and_one_conversion(result)

    @pytest.mark.parametrize(
        ("css", "style"),
        [
            ("", "font-family: 'Segoe UI', Arial; z-index: 2; display: flex !important"),
            (
                ".x { font-family: 'Segoe UI', Arial; z-index: 2; display: flex !important }",
                "",
            ),
        ],
        ids=["own-style", "inlined-rule"],
    )
    def test_removes_and_converts_in_style_attribute(self, css: str, style: str) -> None:
        result = _run("compile", _doc(f'class="x" style="{style}"', css=css))
        assert effective_style(result.html, ".x") == {
            "font-family": "'Segoe UI', Arial",
            "display": "table !important",
        }
        _assert_one_removal_and_one_conversion(result)


class TestInlineCascade:
    """compile() must not change which declaration wins."""

    @pytest.mark.parametrize(
        ("css", "own_style", "winner"),
        [
            (".x { color: #111111 } .y { color: #222222 }", "", "#222222"),
            ("#cell { color: #111111 } .x { color: #222222 }", "", "#111111"),
            (".x { color: #111111 !important }", "color: #222222", "#111111 !important"),
            (r".text-\[16px\] { color: #111111 } .x { color: #222222 }", "", "#222222"),
        ],
        ids=["later-rule", "higher-specificity", "important-rule", "escaped-class"],
    )
    def test_winner(self, css: str, own_style: str, winner: str) -> None:
        html = _doc(f'id="cell" class="x y text-[16px]" style="{own_style}"', css=css)
        assert effective_style(_run("compile", html).html, ".x") == {"color": winner}

    def test_own_longhand_beats_shorthand_from_rule(self) -> None:
        """The element's own style is written last, or the rule's padding would reset it."""
        html = _doc('class="x" style="padding-left: 0"', css=".x { padding: 10px }")
        style = style_of(_run("compile", html).html, ".x")
        assert squash(style) == "padding:10px;padding-left:0"

    @pytest.mark.parametrize(
        ("css", "inlined", "kept"),
        [
            (
                ".btn { background: #0055ff; padding: 12px; color: #ffffff }"
                " .btn:hover { background: #003399 }"
                " @media (max-width: 600px) { .btn { padding: 20px } }",
                {"color": "#ffffff"},
                ".btn{background:#0055ff;padding:12px}"
                ".btn:hover{background:#003399}"
                "@media(max-width:600px){.btn{padding:20px}}",
            ),
            (
                ".btn { background: #0000ff !important; color: #ffffff !important }"
                " @media (prefers-color-scheme: dark) { .btn { background: #ff0000 !important } }",
                {"color": "#ffffff !important"},
                ".btn{background:#0000ff!important}"
                "@media(prefers-color-scheme:dark){.btn{background:#ff0000!important}}",
            ),
            (
                ".btn { background: #ffffff }"
                " @media (prefers-color-scheme: dark) { .btn { background: #000000 !important } }",
                {"background": "#ffffff"},
                "@media(prefers-color-scheme:dark){.btn{background:#000000!important}}",
            ),
            (
                ".btn { background: #0055ff; color: #ffffff }"
                " .btn:hover { background-color: #003399 }",
                {"color": "#ffffff"},
                ".btn{background:#0055ff}.btn:hover{background-color:#003399}",
            ),
            (
                "td, th { font-family: Arial; font-size: 16px }",
                {"font-family": "Arial", "font-size": "16px"},
                "th{font-family:Arial;font-size:16px}",
            ),
            (
                ".btn { color: #111111 } [data-ogsc] .btn { color: #eeeeee }",
                {},
                ".btn{color:#111111}[data-ogsc].btn{color:#eeeeee}",
            ),
        ],
        ids=[
            "normal",
            "important",
            "important-beats-inlined-normal",
            "shorthand-and-longhand",
            "unmatched-element-guards-nothing",
            "unmatched-ancestor-guards",
        ],
    )
    def test_surviving_rule_keeps_its_effect(
        self, css: str, inlined: dict[str, str], kept: str
    ) -> None:
        """A declaration that a kept rule overrides stays in <style>; the rest is inlined."""
        result = _run("compile", _doc('class="btn"', css=css))
        assert effective_style(result.html, ".btn") == inlined
        assert squash("".join(style_blocks(result.html))) == kept

    def test_kept_rule_with_template_value_keeps_its_effect(self) -> None:
        hover = ".btn:hover { color: {% if x %}#fff{% else %}#000{% endif %} }"
        html = _doc('class="btn"', css=hover, head="<style>.btn { color: red }</style>")
        result = _run("compile", html)
        assert style_of(result.html, ".btn") == ""
        assert [squash(css) for css in style_blocks(result.html)] == [
            squash(hover),
            ".btn{color:red}",
        ]

    @pytest.mark.parametrize(
        "media",
        ["", "@media (max-width: 600px) { .x { color: #111111 } }"],
        ids=["sheet-emptied", "media-stays"],
    )
    def test_universal_selector_does_not_style_the_style_element(self, media: str) -> None:
        result = _run("compile", _doc('class="x"', css=f"* {{ margin: 0 }} {media}"))
        assert effective_style(result.html, ".x") == {"margin": "0"}
        left = BeautifulSoup(result.html, "html.parser").find_all("style")
        assert [(el.attrs, squash(el.get_text())) for el in left] == (
            [({}, squash(media))] if media else []
        )


# ── Compiler Tests ──


class TestCompiler:
    @pytest.fixture(autouse=True)
    def _mock_ontology(self) -> Generator[None]:
        """Mock the ontology registry for compiler tests."""
        reg = _mock_registry(support_none=False)
        with (
            patch("app.email_engine.css_compiler.compiler.load_ontology", return_value=reg),
            patch("app.email_engine.css_compiler.conversions.load_ontology", return_value=reg),
        ):
            yield

    def test_compile_basic_html(self) -> None:
        """Passthrough with no unsupported CSS."""
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(MINIMAL_HTML)
        assert isinstance(result, CompilationResult)
        assert result.original_size > 0
        assert result.compiled_size > 0

    def test_compile_preserves_mso_conditionals(self) -> None:
        """MSO comments are not stripped."""
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.compile(MSO_HTML)
        assert "<!--[if mso]>" in result.html

    def test_compile_resolves_css_variables(self) -> None:
        """CSS variables are resolved before compilation."""
        html = (
            "<html><head><style>.x { color: var(--brand); }</style></head>"
            "<body><div class='x'>Hi</div></body></html>"
        )
        compiler = EmailCSSCompiler(
            target_clients=["gmail_web"], css_variables={"brand": "#ff0000"}
        )
        result = compiler.compile(html)
        assert "var(--brand)" not in result.html

    def test_compile_empty_html(self) -> None:
        """Handles minimal input gracefully."""
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile("<html><body></body></html>")
        assert result.original_size > 0

    def test_compile_returns_timing(self) -> None:
        """Result includes compile timing."""
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(MINIMAL_HTML)
        assert result.compile_time_ms >= 0

    def test_compile_sanitizes_xss(self) -> None:
        """Output passes through sanitize_html_xss."""
        html = '<html><body><script>alert("xss")</script><p>Safe</p></body></html>'
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(html)
        assert "<script>" not in result.html

    def test_compile_with_style_block(self) -> None:
        """CSS from <style> blocks is inlined."""
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(STYLE_HTML)
        # The style should have been extracted and inlined
        assert isinstance(result.html, str)
        assert result.compiled_size > 0

    def test_compile_large_html_performance(self) -> None:
        """50KB HTML completes without error."""
        large_body = "<p>Content block</p>\n" * 2500  # ~50KB
        html = f"<html><head></head><body>{large_body}</body></html>"
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(html)
        assert result.original_size > 40_000
        assert result.compile_time_ms >= 0

    def test_compile_multiple_style_blocks(self) -> None:
        """HTML with 3 <style> blocks all processed."""
        html = (
            "<html><head>"
            "<style>.a { color: red; }</style>"
            "<style>.b { font-size: 14px; }</style>"
            "<style>.c { margin: 0; }</style>"
            "</head><body>"
            "<div class='a'>A</div><div class='b'>B</div><div class='c'>C</div>"
            "</body></html>"
        )
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(html)
        assert isinstance(result.html, str)
        assert result.compiled_size > 0

    def test_compile_with_custom_target_clients(self) -> None:
        """Custom target_clients override defaults."""
        compiler = EmailCSSCompiler(target_clients=["outlook_2019", "apple_mail"])
        result = compiler.compile(STYLE_HTML)
        assert isinstance(result, CompilationResult)

    def test_optimize_css_returns_html_with_style_blocks(self) -> None:
        """optimize_css() returns HTML with <style> blocks (not inlined)."""
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.optimize_css(STYLE_HTML)
        assert isinstance(result, OptimizedCSS)
        assert isinstance(result.html, str)
        assert "<style>" in result.html  # CSS stays in <style>, not inlined
        assert result.optimize_time_ms >= 0

    def test_optimize_css_preserves_mso_conditionals(self) -> None:
        """MSO comments are preserved through optimization."""
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.optimize_css(MSO_HTML)
        assert "<!--[if mso]>" in result.html

    def test_optimize_css_resolves_variables(self) -> None:
        """CSS variables are resolved during optimization."""
        html = (
            "<html><head><style>.x { color: var(--brand); }</style></head>"
            "<body><div class='x'>Hi</div></body></html>"
        )
        compiler = EmailCSSCompiler(
            target_clients=["gmail_web"], css_variables={"brand": "#ff0000"}
        )
        result = compiler.optimize_css(html)
        assert "var(--brand)" not in result.html

    def test_optimize_css_no_style_blocks(self) -> None:
        """Handles HTML with no <style> blocks gracefully."""
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.optimize_css(MINIMAL_HTML)
        assert isinstance(result.html, str)
        assert result.removed_properties == []
        assert result.conversions == []

    def test_compile_tracks_removed_properties(self) -> None:
        """removed_properties list contains property names when properties are removed."""
        html = '<html><head></head><body><div style="display: flex">Content</div></body></html>'
        # Use unsupported ontology mock
        reg = _mock_registry(support_none=True, has_fallback=False)
        with (
            patch("app.email_engine.css_compiler.compiler.load_ontology", return_value=reg),
            patch("app.email_engine.css_compiler.conversions.load_ontology", return_value=reg),
        ):
            compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
            result = compiler.compile(html)
        assert isinstance(result.removed_properties, list)


class TestCompilerWithRemovals:
    """Tests with ontology returning unsupported properties."""

    @pytest.fixture(autouse=True)
    def _mock_ontology_unsupported(self) -> Generator[None]:
        reg = _mock_registry(support_none=True, has_fallback=False)
        with (
            patch("app.email_engine.css_compiler.compiler.load_ontology", return_value=reg),
            patch("app.email_engine.css_compiler.conversions.load_ontology", return_value=reg),
        ):
            yield

    def test_compile_removes_unsupported_property(self) -> None:
        """Property with NONE support and no fallback is removed."""
        html = '<html><head></head><body><div style="display: flex">Content</div></body></html>'
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.compile(html)
        assert len(result.removed_properties) > 0

    def test_optimize_css_removes_unsupported(self) -> None:
        """optimize_css() removes unsupported properties from <style> blocks."""
        html = (
            "<html><head><style>.x { display: flex; }</style></head>"
            "<body><div class='x'>Hi</div></body></html>"
        )
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.optimize_css(html)
        assert any("display" in p for p in result.removed_properties)

    def test_removed_properties_tracked(self) -> None:
        """Removed properties are listed in result."""
        html = (
            "<html><head><style>.x { display: flex; }</style></head>"
            "<body><div class='x'>Hi</div></body></html>"
        )
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.compile(html)
        assert any("display" in p for p in result.removed_properties)


class TestCompilerWithConversions:
    """Tests with ontology returning fallback conversions."""

    @pytest.fixture(autouse=True)
    def _mock_ontology_with_fallback(self) -> Generator[None]:
        reg = _mock_registry(support_none=True, has_fallback=True)
        with (
            patch("app.email_engine.css_compiler.compiler.load_ontology", return_value=reg),
            patch("app.email_engine.css_compiler.conversions.load_ontology", return_value=reg),
        ):
            yield

    def test_compile_applies_conversion(self) -> None:
        """Property with fallback is converted."""
        html = (
            "<html><head><style>.x { display: flex; }</style></head>"
            "<body><div class='x'>Hi</div></body></html>"
        )
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.compile(html)
        assert len(result.conversions) > 0
        assert result.conversions[0].replacement_property == "display"

    def test_optimize_css_applies_conversions(self) -> None:
        """optimize_css() applies ontology conversions."""
        html = (
            "<html><head><style>.x { display: flex; }</style></head>"
            "<body><div class='x'>Hi</div></body></html>"
        )
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.optimize_css(html)
        assert len(result.conversions) > 0

    def test_conversions_include_affected_clients(self) -> None:
        """CSSConversion.affected_clients is non-empty tuple."""
        html = (
            "<html><head><style>.x { display: flex; }</style></head>"
            "<body><div class='x'>Hi</div></body></html>"
        )
        compiler = EmailCSSCompiler(target_clients=["outlook_2019"])
        result = compiler.compile(html)
        for conv in result.conversions:
            assert len(conv.affected_clients) > 0
            assert isinstance(conv.affected_clients, tuple)


# ── Shorthand Expansion Tests ──


class TestShorthandExpansion:
    def test_padding_two_values(self) -> None:
        """padding: 16px 32px → 4 longhands."""
        result = expand_shorthands("padding: 16px 32px")
        assert "padding-top: 16px" in result
        assert "padding-right: 32px" in result
        assert "padding-bottom: 16px" in result
        assert "padding-left: 32px" in result

    def test_margin_single_value(self) -> None:
        """margin: 0 → 4 identical longhands."""
        result = expand_shorthands("margin: 0")
        assert "margin-top: 0" in result
        assert "margin-right: 0" in result

    def test_font_shorthand(self) -> None:
        """font: 700 32px/40px Inter, sans-serif → longhands."""
        result = expand_shorthands("font: 700 32px/40px Inter, sans-serif")
        assert "font-weight: 700" in result
        assert "font-size: 32px" in result
        assert "line-height: 40px" in result
        assert "font-family: Inter, sans-serif" in result

    def test_border_shorthand(self) -> None:
        """border: 1px solid red → border-width, border-style, border-color."""
        result = expand_shorthands("border: 1px solid red")
        assert "border-width: 1px" in result
        assert "border-style: solid" in result
        assert "border-color: red" in result

    def test_background_with_url(self) -> None:
        """background with url() → background-image extracted."""
        result = expand_shorthands("background: url(https://example.com/img.png) no-repeat")
        assert "background-image: url(https://example.com/img.png)" in result
        assert "background-repeat: no-repeat" in result

    def test_non_shorthand_unchanged(self) -> None:
        """Regular properties pass through unchanged."""
        result = expand_shorthands("color: red; font-size: 16px")
        assert "color: red" in result
        assert "font-size: 16px" in result

    def test_url_colon_not_broken(self) -> None:
        """url(https://...) colon doesn't break background expansion."""
        result = expand_shorthands("background: url(https://cdn.example.com/bg.jpg)")
        assert "https://cdn.example.com/bg.jpg" in result

    def test_important_on_every_longhand(self) -> None:
        result = expand_shorthands("padding: 4px 8px !important")
        assert result == (
            "padding-top: 4px !important; padding-right: 8px !important; "
            "padding-bottom: 4px !important; padding-left: 8px !important"
        )

    def test_gradient_stop_is_not_a_background_color(self) -> None:
        result = expand_shorthands("background: linear-gradient(#000, #fff)")
        assert "background-color" not in result
        assert "linear-gradient(#000, #fff)" in result

    def test_function_is_one_box_value(self) -> None:
        result = expand_shorthands("padding: calc(1px + 2px) 8px")
        assert "padding-top: calc(1px + 2px)" in result
        assert "padding-right: 8px" in result

    def test_box_with_five_values_unchanged(self) -> None:
        declaration = "padding: 1px 2px 3px 4px 5px"
        assert expand_shorthands(declaration) == declaration


# ── CSS Value Parsing Tests ──


class TestCSSValueParsing:
    """Values and quotes in style attributes are read correctly."""

    @pytest.fixture(autouse=True)
    def _mock_ontology(self) -> Generator[None]:
        reg = _mock_registry(support_none=False)
        with (
            patch("app.email_engine.css_compiler.compiler.load_ontology", return_value=reg),
            patch("app.email_engine.css_compiler.conversions.load_ontology", return_value=reg),
        ):
            yield

    def test_url_colon_not_split(self) -> None:
        """url(https://...) value not split on colon."""
        html = '<html><head></head><body><table><tr><td style="background: url(https://example.com/img.png)">Hi</td></tr></table></body></html>'
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        # Use optimize_css (no sanitization) to test CSS parsing only
        result = compiler.optimize_css(html)
        assert "https://example.com/img.png" in result.html

    def test_single_quoted_styles_captured(self) -> None:
        """Single-quoted style='' attributes are now processed."""
        html = "<html><head></head><body><table><tr><td style='color: red; font-size: 16px'>Hi</td></tr></table></body></html>"
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(html)
        assert isinstance(result.html, str)
        assert result.compiled_size > 0

    def test_shorthand_expanded_in_inline(self) -> None:
        """Inline style shorthands are expanded before ontology check."""
        html = '<html><head></head><body><table><tr><td style="padding: 16px 32px">Hi</td></tr></table></body></html>'
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        result = compiler.compile(html)
        assert isinstance(result.html, str)


# ── Service Tests ──


class TestService:
    def test_service_compile_css(self) -> None:
        """Service delegates to compiler and returns correct schema."""
        mock_result = CompilationResult(
            html="<html><body>compiled</body></html>",
            original_size=100,
            compiled_size=80,
            removed_properties=["gap: 10px"],
            conversions=[
                CSSConversion(
                    original_property="display",
                    original_value="flex",
                    replacement_property="display",
                    replacement_value="block",
                    reason="Fallback",
                    affected_clients=("outlook_2019",),
                ),
            ],
            warnings=[],
            compile_time_ms=1.5,
        )
        with patch("app.email_engine.css_compiler.compiler.EmailCSSCompiler") as mock_cls:
            mock_cls.return_value.compile.return_value = mock_result
            service = EmailEngineService(db=AsyncMock())
            resp = service.compile_css(html="<html></html>")

        assert isinstance(resp, CSSCompileResponse)
        assert resp.original_size == 100
        assert resp.compiled_size == 80
        assert resp.reduction_pct == 20.0
        assert len(resp.conversions) == 1
        assert resp.conversions[0].replacement_value == "block"


class TestCompilerTelemetry:
    """Tests for per-stage timing telemetry."""

    @pytest.fixture(autouse=True)
    def _mock_ontology(self) -> Generator[None]:
        reg = _mock_registry(support_none=False)
        with (
            patch("app.email_engine.css_compiler.compiler.load_ontology", return_value=reg),
            patch("app.email_engine.css_compiler.conversions.load_ontology", return_value=reg),
        ):
            yield

    def test_compile_logs_stage_timings(self) -> None:
        """compile() logs per-stage timing metrics."""
        compiler = EmailCSSCompiler(target_clients=["gmail_web"])
        with patch("app.email_engine.css_compiler.compiler.logger") as mock_logger:
            compiler.compile(STYLE_HTML)
            call_kwargs = mock_logger.info.call_args_list[-1].kwargs
            assert "stage_optimize_ms" in call_kwargs
            assert "stage_inline_ms" in call_kwargs
            assert "stage_sanitize_ms" in call_kwargs


# ── Route Tests ──


@pytest.fixture(autouse=True)
def _disable_rate_limiter() -> Generator[None]:
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture
def _auth_developer() -> Generator[None]:
    app.dependency_overrides[get_current_user] = lambda: _make_user("developer")
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


class TestCompileCSSRoute:
    def test_compile_css_requires_auth(self, client: TestClient) -> None:
        resp = client.post(f"{BASE}/compile-css", json={"html": MINIMAL_HTML})
        assert resp.status_code == 401

    @pytest.mark.usefixtures("_auth_developer")
    def test_compile_css_disabled_returns_403(self, client: TestClient) -> None:
        with patch("app.email_engine.routes.get_settings") as mock_settings:
            mock_settings.return_value.email_engine.css_compiler_enabled = False
            resp = client.post(f"{BASE}/compile-css", json={"html": MINIMAL_HTML})
        assert resp.status_code == 403

    @pytest.mark.usefixtures("_auth_developer")
    def test_compile_css_success(self, client: TestClient) -> None:
        mock_response = CSSCompileResponse(
            html="<html>compiled</html>",
            original_size=100,
            compiled_size=80,
            reduction_pct=20.0,
            removed_properties=[],
            conversions=[],
            warnings=[],
            compile_time_ms=1.0,
        )
        with (
            patch("app.email_engine.routes.get_settings") as mock_settings,
            patch.object(
                EmailEngineService,
                "compile_css",
                return_value=mock_response,
            ),
        ):
            mock_settings.return_value.email_engine.css_compiler_enabled = True
            resp = client.post(f"{BASE}/compile-css", json={"html": MINIMAL_HTML})

        assert resp.status_code == 200
        body = resp.json()
        assert body["original_size"] == 100
        assert body["compiled_size"] == 80
        assert body["reduction_pct"] == 20.0

    @pytest.mark.usefixtures("_auth_developer")
    def test_compile_css_validates_empty_html(self, client: TestClient) -> None:
        resp = client.post(f"{BASE}/compile-css", json={"html": ""})
        assert resp.status_code == 422


# ── Target client ids (#602) ──

OBJECT_FIT_HTML = "<html><head><style>.i { object-fit: cover; }</style></head><body></body></html>"


class TestTargetClientIds:
    """The compiler's targets are ontology client ids; an unknown id is refused."""

    def test_default_targets_are_ontology_client_ids(self) -> None:
        defaults = EmailEngineConfig().css_compiler_target_clients
        known = set(load_ontology().client_ids())
        assert [cid for cid in defaults if cid not in known] == []

    def test_default_targets_get_outlook_object_fit_conversion(self) -> None:
        defaults = EmailEngineConfig().css_compiler_target_clients
        conversions = get_conversions_for_property("object-fit", "cover", defaults, load_ontology())
        assert any("outlook_2019_win" in c.affected_clients for c in conversions)

    def test_compiler_converts_on_default_targets(self) -> None:
        compiler = EmailCSSCompiler(target_clients=EmailEngineConfig().css_compiler_target_clients)
        assert len(compiler.optimize_css(OBJECT_FIT_HTML).conversions) >= 1

    def test_unknown_target_is_refused_by_name(self) -> None:
        with pytest.raises(UnknownTargetClientError) as exc_info:
            EmailCSSCompiler(target_clients=["outlook_2019", "gmail_web"])
        assert "outlook_2019" in str(exc_info.value)
        assert "gmail_web" not in str(exc_info.value)

    def test_empty_target_list_is_refused_by_settings(self) -> None:
        with pytest.raises(ValidationError):
            EmailEngineConfig(css_compiler_target_clients=[])

    @pytest.mark.asyncio
    async def test_build_refuses_unknown_configured_target_before_any_work(self) -> None:
        db = AsyncMock()
        db.add = MagicMock()
        settings = MagicMock()
        settings.email_engine.css_compiler_target_clients = ["outlook_2019"]
        with (
            patch("app.email_engine.css_compiler.compiler.get_settings", return_value=settings),
            patch("app.email_engine.service._post_to_builder") as post,
            pytest.raises(UnknownTargetClientError),
        ):
            await EmailEngineService(db).build(
                BuildRequest(project_id=1, template_name="t", source_html="<html></html>"),
                user_id=1,
            )
        post.assert_not_called()
        db.add.assert_not_called()

    @pytest.mark.usefixtures("_auth_developer")
    def test_compile_css_route_returns_422_naming_unknown_target(self, client: TestClient) -> None:
        with patch("app.email_engine.routes.get_settings") as mock_settings:
            mock_settings.return_value.email_engine.css_compiler_enabled = True
            resp = client.post(
                f"{BASE}/compile-css", json={"html": MINIMAL_HTML, "target_clients": ["outlook"]}
            )
        assert resp.status_code == 422
        assert "outlook" in resp.text
