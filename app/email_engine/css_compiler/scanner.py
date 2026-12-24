"""CSS text structure: where a declaration, rule, block or list item starts and ends.

The only place in this package that knows it. Nothing here parses values or re-serialises
CSS: callers get offsets and pieces of the author's own text, so whatever they do not change
stays byte-for-byte as written.

Some text never separates anything: comments, quoted strings, ``url(...)``, template tags
(``{{ }}``, ``{% %}``), character references such as ``&quot;`` and everything between
parentheses. An opener that is never closed is ordinary text.

Every function is a linear walk without recursion, because the input can be untrusted HTML.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import NamedTuple

_TOKEN_RE = re.compile(
    r"""(?P<char>\\.|&\#?\w{1,31};)
      | (?P<open>/\*|["']|\{\{|\{%|url\((?!\s{0,20}["']))
      | (?P<mark>[(){};:,])
      | (?P<space>\s+)""",
    re.VERBOSE | re.DOTALL | re.IGNORECASE,
)
_CLOSERS = {"/*": "*/", "{{": "}}", "{%": "%}"}
_QUOTE_STOPS = {quote: re.compile(rf"\\.|{quote}|\n", re.DOTALL) for quote in ('"', "'")}

_SPACE, _COMMENT, _TEMPLATE_TAG = " ", "/*", "{%"
_LEAD = frozenset({_SPACE, _COMMENT, _TEMPLATE_TAG})

_PROPERTY_RE = re.compile(r"[\w*-]{1,200}")
_IMPORTANT_RE = re.compile(r"!\s{0,20}important$", re.IGNORECASE)
_AT_NAME_RE = re.compile(r"@(?:-[a-z]{1,20}-)?([\w-]{1,100})", re.IGNORECASE)


class _Mark(NamedTuple):
    """One piece of text that can matter to structure; ``kind`` is its opener or character."""

    start: int
    end: int
    kind: str


@dataclass(frozen=True)
class Statement:
    """A rule, an at-rule or a lone declaration: ``css[start:end]``."""

    start: int
    end: int
    prelude: str
    body: str | None


@dataclass(frozen=True)
class Declaration:
    """A declaration: ``css[start:end]``. ``stop`` also covers its ``;``."""

    start: int
    end: int
    stop: int
    prop: str
    value: str
    important: bool
    at_rule: str
    """Name of the nearest enclosing at-rule, without ``@`` and vendor prefix; else empty."""


def _string_end(css: str, pos: int, quote: str) -> int:
    while stop := _QUOTE_STOPS[quote].search(css, pos):
        if stop.group() == quote:
            return stop.end()
        if stop.group() == "\n":
            break
        pos = stop.end()
    return -1


def _tokens(css: str) -> Iterator[_Mark]:
    """Yield marks, whitespace runs and opaque pieces; plain text in between is skipped."""
    pos = 0
    missing: set[str] = set()  # closers known not to occur further on
    while token := _TOKEN_RE.search(css, pos):
        start, pos = token.span()
        text = token.group()
        if token.lastgroup == "mark":
            yield _Mark(start, pos, text)
        elif token.lastgroup == "space":
            yield _Mark(start, pos, _SPACE)
        elif token.lastgroup == "open":
            if text in _QUOTE_STOPS:
                end = _string_end(css, pos, text)
            else:
                closer = _CLOSERS.get(text, ")")
                found = -1 if closer in missing else css.find(closer, pos)
                if found < 0:
                    missing.add(closer)
                end = found + len(closer) if found >= 0 else -1
            if end >= 0:
                pos = end
                yield _Mark(start, end, text)
            else:  # never closed: ordinary text, but its brace still counts
                pos = start + 1
                if css[start] == "{":
                    yield _Mark(start, pos, "{")


def _marks(css: str) -> tuple[list[_Mark], bool]:
    """Everything outside parentheses that can matter to structure, and whether braces match."""
    marks: list[_Mark] = []
    open_brackets: list[tuple[str, int]] = []
    balanced = True
    for mark in _tokens(css):
        if mark.kind == "(":
            open_brackets.append(("(", len(marks)))
        elif mark.kind == ")":
            if open_brackets and open_brackets[-1][0] == "(":
                del marks[open_brackets.pop()[1] :]
        else:
            if mark.kind == "{":
                open_brackets.append(("{", len(marks)))
            elif mark.kind == "}":
                while open_brackets and open_brackets[-1][0] == "(":
                    open_brackets.pop()  # "(" that its block never closes
                if open_brackets:
                    open_brackets.pop()
                else:
                    balanced = False
            marks.append(mark)
    return marks, balanced and all(char != "{" for char, _ in open_brackets)


def is_balanced(css: str) -> bool:
    """Whether every brace has its partner."""
    return _marks(css)[1]


def split_important(value: str) -> tuple[str, bool]:
    """Split a value into the value itself and whether it carried ``!important``."""
    stripped = value.strip()
    if match := _IMPORTANT_RE.search(stripped):
        return stripped[: match.start()].rstrip(), True
    return stripped, False


def split_top_level(text: str, sep: str) -> list[str]:
    """Split on ``,``, ``;``, ``:`` or whitespace (``" "``), dropping empty pieces."""
    pieces: list[str] = []
    start = 0
    for mark in _marks(text)[0]:
        if mark.kind == sep:
            pieces.append(text[start : mark.start])
            start = mark.end
    pieces.append(text[start:])
    return [stripped for piece in pieces if (stripped := piece.strip())]


def statements(css: str) -> list[Statement]:
    """The top-level rules, at-rules and lone declarations, in source order."""
    found: list[Statement] = []
    depth = 0
    start = body_start = 0
    lead = True
    for mark in [*_marks(css)[0], _Mark(len(css), len(css), ";")]:
        if depth == 0 and lead and mark.start == start and mark.kind in _LEAD:
            start = mark.end
            continue
        lead = False
        if mark.kind == "{":
            if depth == 0:
                body_start = mark.end
            depth += 1
        elif mark.kind == "}" and depth > 0:
            depth -= 1
            if depth == 0:
                prelude = css[start : body_start - 1].strip()
                body = css[body_start : mark.start]
                found.append(Statement(start, mark.end, prelude, body))
                start, lead = mark.end, True
        elif mark.kind == ";" and depth == 0:
            if prelude := css[start : mark.start].strip():
                found.append(Statement(start, mark.end, prelude, None))
            start, lead = mark.end, True
    return found


def declarations(css: str) -> Iterator[Declaration]:
    """Every declaration at any depth, in source order. Values come without comments."""
    at_rules = [""]
    start, colon = 0, -1
    lead = True
    value_text, value_start = "", 0
    for mark in [*_marks(css)[0], _Mark(len(css), len(css), ";")]:
        if lead and mark.start == start and mark.kind in _LEAD:
            start = mark.end
            continue
        lead = False
        if mark.kind == ":" and colon < 0:
            colon = mark.start
            value_text, value_start = "", mark.end
        elif mark.kind == _COMMENT and colon >= 0:
            value_text += css[value_start : mark.start] + " "
            value_start = mark.end
        elif mark.kind in ("{", "}", ";"):
            if mark.kind == "{":
                at_name = _AT_NAME_RE.match(css, start)
                at_rules.append(at_name.group(1).lower() if at_name else at_rules[-1])
            else:
                if colon >= 0:
                    prop = css[start:colon].strip()
                    value, important = split_important(value_text + css[value_start : mark.start])
                    if value and _PROPERTY_RE.fullmatch(prop):
                        yield Declaration(
                            start=start,
                            end=start + len(css[start : mark.start].rstrip()),
                            stop=mark.end if mark.kind == ";" else mark.start,
                            prop=prop,
                            value=value,
                            important=important,
                            at_rule=at_rules[-1],
                        )
                if mark.kind == "}" and len(at_rules) > 1:
                    at_rules.pop()
            start, colon = mark.end, -1
            lead = True


def rewrite_declarations(css: str, fn: Callable[[str, str, bool], str | None]) -> str:
    """Edit single declarations in place, at any depth.

    ``fn(prop, value, important)`` returns ``None`` to leave the text as written, a string to
    replace the declaration, or ``""`` to remove it together with its ``;``. A value that holds
    a template tag (``{% if %}``) is not one anybody can judge here, so it is never offered.
    """
    pieces: list[str] = []
    done = 0
    for decl in declarations(css):
        if _TEMPLATE_TAG in decl.value:
            continue
        new = fn(decl.prop, decl.value, decl.important)
        if new is None:
            continue
        pieces += (css[done : decl.start], new)
        done = decl.end if new else decl.stop
    return "".join(pieces) + css[done:]


def collapse(css: str) -> str:
    """Shrink each run of whitespace and comments to one character.

    A run with a newline becomes a newline, because a stray quote ends at its line. A comment
    without whitespace around it still separates two tokens, so it becomes ``/**/``.
    """
    pieces: list[str] = []
    done = 0
    runs: list[tuple[int, int, bool]] = []
    for mark in _tokens(css):
        if mark.kind in (_SPACE, _COMMENT):
            start, spaced = mark.start, mark.kind == _SPACE
            if runs and runs[-1][1] == start:
                start, _, before = runs.pop()
                spaced = spaced or before
            runs.append((start, mark.end, spaced))
    for start, end, spaced in runs:
        newline = "\n" in css[start:end]
        pieces += (css[done:start], ("\n" if newline else " ") if spaced else "/**/")
        done = end
    return ("".join(pieces) + css[done:]).strip()
