"""CSS inliner — move rules from <style> elements to inline style attributes."""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup, Tag

from .scanner import (
    declarations,
    is_balanced,
    rewrite_declarations,
    split_top_level,
    statements,
)

# At-rules whose declarations describe a font, page or animation step, not an element.
_DESCRIPTOR_AT_RULES = frozenset({"font-face", "page", "keyframes"})

# The pseudo-classes that depend on the document alone, so an inliner can resolve them.
_STRUCTURAL_RE = re.compile(
    r":(?:first|last|only)-(?:child|of-type)(?![\w-])"
    r"|:nth-(?:last-)?(?:child|of-type)\((?:odd|even|[\dn+\- ]{1,20})\)",
    re.IGNORECASE,
)
_SPECIFICITY_RE = re.compile(
    r"(?P<id>\#(?:[\w-]|\\.)+)"
    r"|(?P<class>\.(?:[\w-]|\\.)+|\[[^\[\]]*\]|:[\w-]+(?:\([^()]*\))?)"
    r"|(?P<type>[a-z][\w-]*)",
    re.IGNORECASE,
)
_COMBINATOR_RE = re.compile(r"[>+~]")
_TEMPLATE_CODE_RE = re.compile(r"\{[{%]|<%|%%")
_VENDOR_RE = re.compile(r"^-[a-z]{1,10}-")


def _select(soup: BeautifulSoup, selector: str) -> list[Tag]:
    """The elements a selector always applies to; empty when that cannot be decided here."""
    plain = _STRUCTURAL_RE.sub("", selector)
    if split_top_level(plain, ":") != [plain]:
        return []  # :hover, :root, ::after ... depend on state or have no element
    try:
        # "*" also finds the <style> element that holds the rule.
        return [element for element in soup.select(selector) if element.name != "style"]
    except Exception:
        return []  # Selectors BS4 can't handle


def _may_apply_later(soup: BeautifulSoup, selector: str) -> bool:
    """Whether a selector that stays could apply to an element here, in some state or client.

    ``[data-ogsc] .x`` can, once the client adds that attribute, and so can ``.x:hover``.
    ``th`` cannot in a document without one. When in doubt, it can.
    """
    try:
        subject = split_top_level(_COMBINATOR_RE.sub(" ", selector), " ")[-1]
        if subject.startswith(":"):
            return True
        return soup.select_one(split_top_level(subject, ":")[0]) is not None
    except Exception:
        return True


def _specificity(selector: str) -> tuple[int, int, int]:
    kinds = [m.lastgroup for m in _SPECIFICITY_RE.finditer(selector)]
    return kinds.count("id"), kinds.count("class"), kinds.count("type")


def _family(prop: str) -> str:
    """Properties that can override one another: background-color belongs to background."""
    name = _VENDOR_RE.sub("", prop.lower())
    return "font" if name == "line-height" else name.partition("-")[0]


def _families(css: str) -> set[tuple[str, bool]]:
    """What the style rules in ``css`` set, normal and ``!important`` apart."""
    return {
        (_family(decl.prop), decl.important)
        for decl in declarations(css)
        if decl.at_rule not in _DESCRIPTOR_AT_RULES
    }


@dataclass(frozen=True)
class _Rule:
    """A style rule at ``css[start:end]`` of its element, before anything is moved."""

    start: int
    end: int
    body: str
    matched: dict[str, list[Tag]]
    unmatched: list[str]


def inline_styles(html: str) -> str:
    """Move the document's own <style> rules to inline styles on the elements they match.

    What cannot be inlined stays where it is: at-rules, nested rules, selectors that depend on
    state or match nothing, and whole elements with attributes such as ``media`` or with
    template code. An inline declaration beats every rule of the same importance, so a
    declaration also stays in its rule when a rule that stays, and could apply, sets the same property family.
    Otherwise ``:hover`` and ``@media`` would stop working.

    Declarations are written in cascade order, the element's existing inline style last, and
    the browser resolves them.
    """
    soup = BeautifulSoup(html, "html.parser")

    # Decide first, over all <style> elements, what each rule applies to and what the rules
    # that stay set. Elements are matched before any style attribute changes.
    surviving: set[tuple[str, bool]] = set()
    sheets: list[tuple[Tag, str, list[_Rule]]] = []
    for tag in soup.find_all("style"):
        css = tag.get_text()
        if set(tag.attrs) - {"type"} or _TEMPLATE_CODE_RE.search(css) or not is_balanced(css):
            surviving |= _families(css)
            continue
        rules: list[_Rule] = []
        for statement in statements(css):
            if statement.body is None:
                continue
            nested = any(inner.body is not None for inner in statements(statement.body))
            if nested or statement.prelude.startswith("@"):
                surviving |= _families(css[statement.start : statement.end])
                continue
            selectors = split_top_level(statement.prelude, ",")
            matched = {s: elements for s in selectors if (elements := _select(soup, s))}
            unmatched = [s for s in selectors if s not in matched]
            if any(_may_apply_later(soup, s) for s in unmatched):
                surviving |= _families(statement.body)
            rules.append(_Rule(statement.start, statement.end, statement.body, matched, unmatched))
        sheets.append((tag, css, rules))

    def can_move(prop: str, important: bool) -> bool:
        return not prop.startswith("--") and (_family(prop), important) not in surviving

    # Per element: (specificity, declarations) in source order.
    inlined: dict[int, tuple[Tag, list[tuple[tuple[int, int, int], str]]]] = {}
    for tag, css, rules in sheets:
        pieces: list[str] = []
        done = 0
        for rule in rules:
            moving = "; ".join(
                rule.body[decl.start : decl.end]
                for decl in declarations(rule.body)
                if can_move(decl.prop, decl.important)
            )
            if not rule.matched or not moving:
                continue

            strongest: dict[int, tuple[Tag, tuple[int, int, int]]] = {}
            for selector, elements in rule.matched.items():
                weight = _specificity(selector)
                for element in elements:
                    _, known = strongest.get(id(element), (element, weight))
                    strongest[id(element)] = (element, max(known, weight))
            for element, weight in strongest.values():
                inlined.setdefault(id(element), (element, []))[1].append((weight, moving))

            staying = rewrite_declarations(
                rule.body, lambda prop, _, important: "" if can_move(prop, important) else None
            ).strip()
            pieces.append(css[done : rule.start])
            if rule.unmatched:
                pieces.append(f"{', '.join(rule.unmatched)} {{{rule.body}}}")
            if staying:
                pieces.append(f"{', '.join(rule.matched)} {{ {staying} }}")
            done = rule.end
        remaining = "".join(pieces) + css[done:]
        if not remaining.strip():
            tag.decompose()
        elif done:
            tag.string = remaining.strip()

    for element, found in inlined.values():
        found.sort(key=lambda entry: entry[0])
        texts = [text for _, text in found]
        if existing := str(element.get("style") or "").strip():
            texts.append(existing)
        element["style"] = "; ".join(texts)

    return str(soup)
