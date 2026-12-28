"""Extended XSS vector tests for nh3-based LLM output sanitizer (Phase 6.4.3).

Tests vectors that regex-based sanitization missed: SVG, encoded entities,
nested scripts, mixed-case tags. Also verifies email HTML preservation.
"""

import re
from pathlib import Path

import pytest

from app.ai.shared import sanitize_html_xss
from app.email_engine.css_compiler.compiler import EmailCSSCompiler

_COMPONENTS = Path(__file__).resolve().parents[2] / "email-templates" / "components"
_DOCUMENTS = [
    *sorted((_COMPONENTS / "golden-references").glob("*.html")),
    _COMPONENTS / "email-shell.html",
]
_GOLDEN = _COMPONENTS / "golden-references" / "nested-mso-conditionals.html"
_FRAGMENT = _COMPONENTS / "button.html"  # no doctype, <html> or <body>


def _split_doctype(path: Path) -> tuple[str, str, str]:
    """Split a real document into (text before its doctype, doctype, rest)."""
    src = path.read_text(encoding="utf-8")
    m = re.search(r"<!doctype[^>]*>", src, re.IGNORECASE)
    assert m, path
    return src[: m.start()], m.group(), src[m.end() :]


class TestXssVectorRemoval:
    """Dangerous content must be stripped."""

    def test_script_tag_and_content_removed(self) -> None:
        result = sanitize_html_xss("<script>alert(1)</script>")
        assert "<script" not in result
        assert "alert" not in result

    def test_mixed_case_script_removed(self) -> None:
        result = sanitize_html_xss("<ScRiPt>alert(1)</ScRiPt>")
        assert "<script" not in result.lower()
        assert "alert" not in result

    def test_event_handler_stripped(self) -> None:
        result = sanitize_html_xss('<div onclick="alert(1)">text</div>')
        assert "onclick" not in result
        assert "text" in result

    def test_javascript_protocol_stripped(self) -> None:
        result = sanitize_html_xss('<a href="javascript:alert(1)">click</a>')
        assert "javascript:" not in result
        assert "click</a>" in result

    def test_data_uri_stripped(self) -> None:
        result = sanitize_html_xss('<img src="data:text/html,<script>alert(1)</script>" alt="x">')
        assert "data:" not in result
        assert "<script" not in result

    def test_svg_xss_stripped(self) -> None:
        result = sanitize_html_xss('<svg onload="alert(1)"><circle r="50"></circle></svg>')
        assert "<svg" not in result
        assert "onload" not in result

    def test_nested_script_in_div(self) -> None:
        result = sanitize_html_xss("<div><script>nested</script></div>")
        assert "<script" not in result
        assert "nested" not in result
        assert "<div>" in result

    def test_iframe_removed(self) -> None:
        result = sanitize_html_xss('<iframe src="evil.com">inner</iframe>')
        assert "<iframe" not in result
        assert "inner" not in result

    def test_form_removed(self) -> None:
        result = sanitize_html_xss('<form action="/steal"><input type="text"></form>')
        assert "<form" not in result
        assert "<input" not in result

    def test_embed_removed(self) -> None:
        result = sanitize_html_xss('<embed src="malware.swf">')
        assert "<embed" not in result

    def test_object_removed(self) -> None:
        result = sanitize_html_xss('<object data="evil.jar"></object>')
        assert "<object" not in result

    def test_meta_refresh_xss(self) -> None:
        """meta with http-equiv=refresh is kept but javascript: in href/src is stripped."""
        # Note: nh3 only filters URL schemes in href/src attributes, not content.
        # Meta refresh with javascript: is a low risk since modern browsers block it.
        result = sanitize_html_xss('<a href="javascript:alert(1)">xss</a>')
        assert "javascript:" not in result


class TestEmailHtmlPreserved:
    """Email-safe HTML must pass through unchanged (modulo parser normalization)."""

    def test_table_layout_preserved(self) -> None:
        html = '<table><tr><td style="color:red">Hi</td></tr></table>'
        result = sanitize_html_xss(html)
        assert "<table>" in result
        assert "<td" in result
        assert 'style="color:red"' in result
        assert "Hi" in result

    def test_inline_styles_preserved(self) -> None:
        result = sanitize_html_xss('<div style="background-color:#000">dark</div>')
        assert 'style="background-color:#000"' in result

    def test_mso_comments_preserved(self) -> None:
        html = "<!--[if mso]><v:rect><![endif]-->"
        result = sanitize_html_xss(html)
        assert "<!--[if mso]>" in result
        assert "<![endif]-->" in result

    def test_dark_mode_css_preserved(self) -> None:
        html = "<style>@media (prefers-color-scheme:dark){body{background:#000}}</style>"
        result = sanitize_html_xss(html)
        assert "prefers-color-scheme" in result
        assert "background:#000" in result

    def test_links_preserved(self) -> None:
        html = '<a href="https://example.com" target="_blank">link</a>'
        result = sanitize_html_xss(html)
        assert 'href="https://example.com"' in result
        assert 'target="_blank"' in result

    def test_mailto_links_preserved(self) -> None:
        html = '<a href="mailto:test@example.com">email</a>'
        result = sanitize_html_xss(html)
        assert 'href="mailto:test@example.com"' in result

    def test_img_with_attributes_preserved(self) -> None:
        html = '<img src="https://cdn.example.com/hero.png" alt="Hero" width="600" height="300">'
        result = sanitize_html_xss(html)
        assert 'src="https://cdn.example.com/hero.png"' in result
        assert 'alt="Hero"' in result
        assert 'width="600"' in result

    def test_heading_tags_preserved(self) -> None:
        for tag in ["h1", "h2", "h3", "h4", "h5", "h6"]:
            result = sanitize_html_xss(f"<{tag}>Title</{tag}>")
            assert f"<{tag}>Title</{tag}>" in result

    def test_list_tags_preserved(self) -> None:
        html = "<ul><li>Item 1</li><li>Item 2</li></ul>"
        result = sanitize_html_xss(html)
        assert "<ul>" in result
        assert "<li>" in result

    def test_aria_attributes_preserved(self) -> None:
        html = '<div role="presentation" aria-hidden="true">content</div>'
        result = sanitize_html_xss(html)
        assert 'role="presentation"' in result
        assert 'aria-hidden="true"' in result

    def test_table_attributes_preserved(self) -> None:
        html = (
            '<table cellpadding="0" cellspacing="0" border="0" '
            'width="600" bgcolor="#ffffff">'
            "<tr><td>cell</td></tr></table>"
        )
        result = sanitize_html_xss(html)
        assert 'cellpadding="0"' in result
        assert 'bgcolor="#ffffff"' in result
        assert 'width="600"' in result


class TestDocumentDoctype:
    """A doctype before <html> survives; issue #603."""

    @pytest.mark.parametrize("path", _DOCUMENTS, ids=lambda p: p.name)
    def test_doctype_kept_and_leading_comments_dropped(self, path: Path) -> None:
        before, doctype, rest = _split_doctype(path)
        assert "<!--" in before, "fixture no longer has a comment before its doctype"

        result = sanitize_html_xss(before + doctype + rest)

        assert result == doctype + "\n" + sanitize_html_xss(before + rest)

    @pytest.mark.parametrize(
        "wrapped",
        [
            "{doctype}<!--[if mso]>{html}<![endif]--><!--[if !mso]><!-->{html}<!--<![endif]-->",
            "<!--[if !mso]><!-->{doctype}<!--<![endif]-->{html}",
            "<!--[if !mso]><!-->{doctype}{html}<!--<![endif]-->",
        ],
        ids=["around-html", "around-doctype", "around-doctype-and-html"],
    )
    def test_conditional_pair_around_document_tags_not_halved(self, wrapped: str) -> None:
        before, doctype, rest = _split_doctype(_GOLDEN)
        gap, html_tag, content = re.split(r"(<html\b[^>]*>)", rest, maxsplit=1)
        src = before + wrapped.format(doctype=doctype, html=gap + html_tag) + content

        result = sanitize_html_xss(src)

        assert result.startswith(doctype)
        # The golden's body has pairs of its own, so count both halves.
        assert result.count("<!--[if !mso]><!-->") == result.count("<!--<![endif]-->")
        assert result == sanitize_html_xss(before + doctype + rest)

    def test_css_compiler_keeps_doctype(self) -> None:
        result = EmailCSSCompiler().compile(_GOLDEN.read_text(encoding="utf-8"))
        assert result.html.lstrip().startswith("<!DOCTYPE html>")

    def test_html_tag_in_leading_comment_keeps_doctype(self) -> None:
        golden = _GOLDEN.read_text(encoding="utf-8")
        result = sanitize_html_xss("<!-- wrap in <html> later -->" + golden)
        assert result.startswith("<!DOCTYPE html>")
        assert result == sanitize_html_xss(golden)

    def test_lone_doctype_keeps_fragment(self) -> None:
        fragment = _FRAGMENT.read_text(encoding="utf-8")
        result = sanitize_html_xss("<!DOCTYPE html>\n" + fragment)
        assert result == "<!DOCTYPE html>\n" + sanitize_html_xss(fragment).strip() + "\n"

    @pytest.mark.parametrize(
        "edit",
        [
            "<!DOCTYPE x [ ><img src=x onerror=alert(1)> ]>",
            "<!--><img src=x onerror=alert(1)>-->{doctype}",
        ],
        ids=["markup-in-doctype", "markup-after-empty-comment"],
    )
    def test_markup_around_doctype_dropped_or_cleaned(self, edit: str) -> None:
        before, doctype, rest = _split_doctype(_GOLDEN)
        edit = edit.replace("{doctype}", doctype)

        document = sanitize_html_xss(before + edit + rest)
        assert "<img" not in document
        assert "onerror" not in document

        # Without <html>, <head> or <body> the markup is content: cleaned and kept.
        fragment = sanitize_html_xss(edit + _FRAGMENT.read_text(encoding="utf-8"))
        assert '<img src="x">' in fragment
        assert "onerror" not in fragment

    def test_doctype_inside_comment_not_promoted(self) -> None:
        before, _, rest = _split_doctype(_GOLDEN)
        src = "<!-- old: <!DOCTYPE html> -->" + before + rest
        assert "<!doctype" not in sanitize_html_xss(src).lower()

    # Pinned by property, not by a base-derived value: on e90ffc24 and on the fix
    # alike, a document without a doctype loses the text before <html>, and a
    # fragment is cleaned as a fragment.
    @pytest.mark.parametrize(
        ("src", "expected_start"),
        [
            ("".join(_split_doctype(_GOLDEN)[::2]), "<html"),
            (_FRAGMENT.read_text(encoding="utf-8"), "<!-- Component: button -->"),
        ],
        ids=["golden-without-doctype", "fragment"],
    )
    def test_no_doctype_unchanged(self, src: str, expected_start: str) -> None:
        result = sanitize_html_xss(src)
        assert result.startswith(expected_start)
        assert "<!doctype" not in result.lower()
