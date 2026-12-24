"""Tests for the CSS text scanner behind the email CSS compiler."""

from __future__ import annotations

import time

import pytest

from app.email_engine.css_compiler.scanner import (
    collapse,
    declarations,
    is_balanced,
    rewrite_declarations,
    split_top_level,
    statements,
)
from app.email_engine.tests.conftest import squash


def _declared(css: str) -> list[tuple[str, str, bool]]:
    return [(d.prop, d.value, d.important) for d in declarations(css)]


class TestStatements:
    def test_rule(self) -> None:
        """Parses CSS into selector/declarations."""
        rules = statements(".hero { color: red; font-size: 16px; }")
        assert len(rules) == 1
        assert rules[0].prelude == ".hero"
        assert rules[0].body is not None
        assert _declared(rules[0].body) == [("color", "red", False), ("font-size", "16px", False)]

    def test_at_rule_is_one_statement(self) -> None:
        """The rules inside @media are not reported as top-level selectors."""
        rules = statements("@media (max-width: 600px) { .x { color: red; } }")
        assert [r.prelude for r in rules] == ["@media (max-width: 600px)"]

    def test_rule_after_at_rule(self) -> None:
        """A rule after an @media block has a clean selector."""
        css = "@media (max-width: 600px) { .x { color: red; } } .y { font-size: 14px; }"
        assert [r.prelude for r in statements(css)] == ["@media (max-width: 600px)", ".y"]

    def test_offsets_and_bodies(self) -> None:
        """Offsets skip leading comments; quoted braces and semicolons do not split."""
        css = (
            '/* a { */ @import url("a;b.css");\n'
            '.x { content: "}" }\n'
            "@media screen { .y { color: red } }\n"
        )
        found = statements(css)
        assert [css[s.start : s.end] for s in found] == [
            '@import url("a;b.css");',
            '.x { content: "}" }',
            "@media screen { .y { color: red } }",
        ]
        assert [s.prelude for s in found] == ['@import url("a;b.css")', ".x", "@media screen"]
        assert found[0].body is None
        assert [(s.body or "").strip() for s in found[1:]] == ['content: "}"', ".y { color: red }"]


class TestDeclarations:
    @pytest.mark.parametrize(
        ("css", "expected"),
        [
            (
                "@media print { .a:hover { color: red; width: 1px } } .b { margin: 0 }",
                [("color", "red", False), ("width", "1px", False), ("margin", "0", False)],
            ),
            ("color: red !important", [("color", "red", True)]),
            (
                r"font-family: 'A\'; B', serif; color: red",
                [("font-family", r"'A\'; B', serif", False), ("color", "red", False)],
            ),
            (
                "font-family: &quot;A&quot;, serif; color: red",
                [("font-family", "&quot;A&quot;, serif", False), ("color", "red", False)],
            ),
            (
                'color: {{ c | default: "a;b" }}; width: 1px',
                [("color", '{{ c | default: "a;b" }}', False), ("width", "1px", False)],
            ),
            (
                "background: url(data:image/png;base64,AA==); width: calc(100% - 1px)",
                [
                    ("background", "url(data:image/png;base64,AA==)", False),
                    ("width", "calc(100% - 1px)", False),
                ],
            ),
            ("/* width: 1px; */ color: red", [("color", "red", False)]),
            (
                "display: flex /* c */; color: red !important /* c */",
                [("display", "flex", False), ("color", "red", True)],
            ),
            (
                "color: red; content: 'abc",
                [("color", "red", False), ("content", "'abc", False)],
            ),
        ],
        ids=[
            "any-depth",
            "important",
            "escaped-quote",
            "entity",
            "template-value",
            "parentheses",
            "comment",
            "comment-after-value",
            "unterminated-quote",
        ],
    )
    def test_found(self, css: str, expected: list[tuple[str, str, bool]]) -> None:
        assert _declared(css) == expected


class TestRewriteDeclarations:
    def test_none_leaves_every_byte(self) -> None:
        css = (
            "/* c */ .a:hover , .b{color:RED;;  width : 1px }\n"
            "@media screen yahoo { .c { margin: 0 !important } }"
            " {% if x %}border: 0;{% endif %} stray text"
        )
        assert rewrite_declarations(css, lambda _prop, _value, _important: None) == css

    def test_replaces_and_removes(self) -> None:
        def edit(prop: str, value: str, important: bool) -> str | None:
            if prop == "z-index":
                return ""
            if (prop, value, important) == ("display", "flex", True):
                return "display: table !important"
            return None

        css = ".a { z-index: 2; color:  RED; display: flex !important } .b { z-index: 3 }"
        result = rewrite_declarations(css, edit)
        assert squash(result) == ".a{color:RED;display:table!important}.b{}"
        assert "color:  RED" in result

    def test_removal_keeps_template_tags(self) -> None:
        css = "{% if x %}z-index: 2;{% endif %} color: red"
        result = rewrite_declarations(
            css, lambda prop, _value, _important: "" if prop == "z-index" else None
        )
        assert squash(result) == "{%ifx%}{%endif%}color:red"

    def test_value_with_template_tag_is_never_edited(self) -> None:
        css = ".a { z-index: {% if x %}1{% endif %} }"
        assert rewrite_declarations(css, lambda _prop, _value, _important: "") == css


@pytest.mark.parametrize(
    ("text", "sep", "expected"),
    [
        ("a, rgb(0, 0, 0), 'b, c', ", ",", ["a", "rgb(0, 0, 0)", "'b, c'"]),
        ("a: b; ; c: url(x;y)", ";", ["a: b", "c: url(x;y)"]),
        ("color: {{ a:b }}", ":", ["color", "{{ a:b }}"]),
        ("1px \n solid\trgb(0, 0, 0)", " ", ["1px", "solid", "rgb(0, 0, 0)"]),
    ],
)
def test_split_top_level(text: str, sep: str, expected: list[str]) -> None:
    assert split_top_level(text, sep) == expected


@pytest.mark.parametrize(
    ("css", "balanced"),
    [
        ('@media x { .a { content: "}" } /* } */ }', True),
        (".a { width: {{ w }} }", True),
        (".a { color: red", False),
        (".a { } }", False),
        ("} .a {", False),
    ],
)
def test_is_balanced(css: str, balanced: bool) -> None:
    assert is_balanced(css) is balanced


def test_collapse() -> None:
    """A run of whitespace and comments shrinks to one newline if it holds one, else a space."""
    css = (
        ".a  {\n  /* note */\n  content: 'x  y';\n"
        "  width: {{ a  b }};\n  {%  if  c  %}\n  background: url(a.png?x=/*1*/);\n}"
    )
    expected = (
        ".a {\ncontent: 'x  y';\nwidth: {{ a  b }};\n"
        "{%  if  c  %}\nbackground: url(a.png?x=/*1*/);\n}"
    )
    assert collapse(css) == expected
    assert collapse(expected) == expected


def test_collapse_keeps_a_stray_apostrophe_on_its_line() -> None:
    """Joined lines would pair it with a later quote and swallow the rules between."""
    css = "// don't use\n.b { color: blue }\n.c { font-family: 'X' }"
    assert [s.prelude for s in statements(collapse(css))] == [s.prelude for s in statements(css)]


@pytest.mark.parametrize(
    "css",
    [
        "a{" * 20_000 + "color:red" + "}" * 20_000,
        "/* " * 50_000,
        "{{ " * 50_000,
    ],
    ids=["deep-nesting", "unterminated-comments", "unterminated-template-tags"],
)
def test_hostile_input_finishes(css: str) -> None:
    """No recursion limit and no quadratic rescan on untrusted CSS."""
    start = time.monotonic()
    statements(css)
    list(declarations(css))
    rewrite_declarations(css, lambda _prop, _value, _important: None)
    split_top_level(css, ";")
    is_balanced(css)
    collapse(css)
    assert time.monotonic() - start < 5
