"""Style override census (CE-12, #430): which token overrides reach the HTML.

Converts every committed ``data/debug`` case, sends each ``TokenOverride`` through
the real applier one at a time and records whether the HTML changed. A no-op is
then classified by reading the style of the element that shows the design's text,
image or button:

- delivered: the element already has the wanted value, nothing is lost;
- judgment: it does not, but the same value sent to another role reaches it;
- plumbing: it does not, and no role reaches it;
- unplaced: no element could be tied to the override.

Usage (from repo root):

    uv run python scripts/style_override_census.py
    uv run python scripts/style_override_census.py --cases 5,6

Prints markdown tables; ``docs/style-override-census.md`` interprets them.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import patch

import lxml.html
from lxml.etree import Comment
from lxml.html import HtmlElement

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app.design_sync.component_matcher import (  # noqa: E402
    ComponentMatch,
    TokenOverride,
    _text_node_overrides,
)
from app.design_sync.component_renderer import ComponentRenderer, RenderedSection  # noqa: E402
from app.design_sync.figma.layout_analyzer import EmailSection  # noqa: E402
from app.design_sync.tests.jev_shadow_capture import CapturedCase, capture_case  # noqa: E402
from app.design_sync.tests.regression_runner import discover_cases  # noqa: E402

NO_OP = ("delivered", "plumbing", "judgment", "unplaced")
LOST = ("plumbing", "judgment")
ROLES = ("_heading", "_body", "_cta", "_cta_primary", "_cta_secondary")
CORNERS = tuple(f"border-{c}-radius" for c in ("top-left", "top-right", "bottom-right", "bottom-left"))  # fmt: skip
PADDING_SIDES = tuple(f"padding-{s}" for s in ("top", "right", "bottom", "left"))
CHROME = {"background-color", "border-color", "border-width", "border-radius", *CORNERS}
DEFAULTS = {"text-align": "left", "font-weight": "400"} | dict.fromkeys(
    ("border-width", "border-radius", *CORNERS), "0px"
)


@dataclass(frozen=True)
class Row:
    """One emitted override and what became of it."""

    case: str
    section_idx: int
    slug: str
    override: TokenOverride
    status: str  # "changed" or one of NO_OP
    carrier: str = ""  # design node id, or the surface name
    found: str | None = None  # the value the element actually has


@dataclass
class Census:
    rows: list[Row] = field(default_factory=list)
    usage: Counter[str] = field(default_factory=Counter)


# ── Reading a style off the rendered section ─────────────────────


def _parse(html: str) -> HtmlElement:
    bare = re.sub(r"<!--.*?-->", "", html, flags=re.DOTALL)
    return lxml.html.fragment_fromstring(bare, create_parent="div")


def _key(text: str) -> str:
    return re.sub(r"\W+", "", text).lower()


def _norm(prop: str, value: str) -> str:
    value = re.sub(r"\s*,\s*", ",", re.sub(r"[\"']", "", value.strip().lower()))
    value = re.sub(r"(\d)\.0(?=\D|$)", r"\1", value)
    if prop == "font-weight":
        return {"bold": "700", "normal": "400"}.get(value, value)
    return "0px" if value == "0" else value


def _declared(el: HtmlElement, *, nested: bool = False) -> dict[str, str]:
    """The element's own declarations; the last one wins, shorthands expanded.

    ``nested``: read for content of a table inside ``el``. Browsers do not pass an
    ``align`` attribute into a nested table; a ``text-align`` style does pass.
    """
    out: dict[str, str] = {}
    if el.get("bgcolor"):
        out["background-color"] = el.get("bgcolor")
    if el.get("align"):
        out["__html_attr_align"] = el.get("align")
        if not nested and el.tag in ("td", "th", "tr", "div"):  # a table is placed, not aligned
            out["text-align"] = el.get("align")
    if el.tag in ("b", "strong", "th"):
        out["font-weight"] = "700"
    for decl in (el.get("style") or "").split(";"):
        prop, _, value = decl.partition(":")
        prop, value = prop.strip().lower(), value.strip()
        if not value:
            continue
        out[prop] = value
        if prop == "border":
            for part in value.split():
                if part[0] == "#":
                    out["border-color"] = part
                elif part[0].isdigit():
                    out["border-width"] = part
        elif prop == "border-radius":
            radii = value.split("/")[0].split()
            for i in range(len(radii), 4):  # a missing corner copies its opposite
                radii.append(radii[max(i - 2, 0)])
            out.update(zip(CORNERS, radii, strict=True))
        elif prop == "padding":
            sides = value.split()[:4]
            for i in range(len(sides), 4):  # a missing side copies its opposite
                sides.append(sides[max(i - 2, 0)])
            out.update(zip(PADDING_SIDES, sides, strict=True))
    return out


def surroundings(html: str) -> dict[int, dict[str, str]]:
    """Per section index, what the converted document's wrappers declare around it."""
    out: dict[int, dict[str, str]] = {}
    for comment in lxml.html.fromstring(html).iter(Comment):
        if marker := re.fullmatch(r" section:section_(\d+) ", comment.text):
            outermost_first = reversed(list(comment.iterancestors()))
            out[int(marker[1])] = {
                k: v for el in outermost_first for k, v in _declared(el, nested=True).items()
            }
    return out


def _by_text(root: HtmlElement, content: str) -> HtmlElement | None:
    """Smallest, deepest element showing ``content``, so "Man" beats "Woman"."""
    key = _key(content)
    shown = [(_key(el.text_content()), el) for el in root.iterdescendants()]
    hits = [h for h in shown if key and key in h[0]]
    if not hits:
        return None
    return min(hits, key=lambda h: (len(h[0]), -len(list(h[1].iterancestors()))))[1]


def _find(root: HtmlElement, section: EmailSection, carrier: str) -> HtmlElement | None:
    """The element that shows design node ``carrier`` (a text, button or image)."""
    for img in section.images:
        if img.node_id == carrier:
            ids = [i for i in (img.node_id, img.export_node_id) if i]
            in_src = re.compile(rf"(?<!\d)(?:{'|'.join(map(re.escape, ids))})(?!\d)")
            for el in root.iter("img"):
                if el.get("data-node-id") in ids or in_src.search(el.get("src") or ""):
                    return el
            return None
    for el in root.iterdescendants():
        if el.tag != "img" and el.get("data-node-id") == carrier:
            return el
    content = {t.node_id: t.content for t in section.texts}
    content |= {b.node_id: b.text for b in section.buttons}
    return _by_text(root, content.get(carrier, ""))


def _read(el: HtmlElement, override: TokenOverride, around: dict[str, str]) -> str | None:
    """The value ``el`` has for the override's property, or its CSS default."""
    prop, target = override.css_property, override.target_class
    chain = [el, *el.iterancestors()]
    if target.startswith("_image_"):
        return _declared(el).get(prop, DEFAULTS.get(prop))
    if target.startswith("_cta") and prop in CHROME:
        # Stop where the ancestor shows more than the label, or a card's border
        # would be read as the button's.
        label, chrome = _key(el.text_content()), []
        for node in chain:
            if _key(node.text_content()) != label:
                break
            chrome.append(node)
            if node.tag == "table":
                break
        chain = chrome
    layers = [
        _declared(node, nested=any(inner.tag == "table" for inner in chain[:i]))
        for i, node in enumerate(chain)
    ]
    values = [d[prop] for d in layers if prop in d]
    if not target.startswith(("_text_", *ROLES)):  # a surface: any layer may carry it
        wanted = _norm(prop, override.value)
        if prop == "__html_attr_class_add":
            values = [c for n in chain for c in n.classes]
        return next((v for v in values if _norm(prop, v) == wanted), values[0] if values else None)
    if prop not in CHROME and prop in around:  # inherited from outside the section
        values.append(around[prop])
    return values[0] if values else DEFAULTS.get(prop)


# ── Classifying one no-op ────────────────────────────────────────


def _carrier(root: HtmlElement, section: EmailSection, override: TokenOverride) -> str | None:
    """The design node the override came from; for a surface, one that sits on it."""
    target = override.target_class
    if target.startswith(("_text_", "_image_")):
        return target.split("_", 2)[2]
    if target in ("_heading", "_body"):
        for text in section.texts:
            emitted = {(o.css_property, o.value) for o in _text_node_overrides(text)}
            is_role = text.is_heading == (target == "_heading")
            if is_role and (override.css_property, override.value) in emitted:
                return text.node_id
        return None
    if target in ROLES:
        return section.buttons[target == "_cta_secondary"].node_id
    nodes = [n.node_id for n in (*section.texts, *section.images)]
    return next((n for n in nodes if _find(root, section, n) is not None), None)


def _classify(
    html: str,
    section: EmailSection,
    override: TokenOverride,
    around: dict[str, str],
    apply: Callable[[str, list[TokenOverride]], str],
) -> tuple[str, str, str | None]:
    """``(status, carrier, found value)`` of one no-op, read off the final HTML."""
    prop, target = override.css_property, override.target_class
    root = _parse(html)
    node = _carrier(root, section, override)
    is_node = target.startswith(("_text_", "_image_", *ROLES))
    label = node if is_node and node else target
    el = _find(root, section, node) if node else None
    if node is None or el is None:
        return "unplaced", label, None

    def has_value(found: str | None) -> bool:
        return found is not None and _norm(prop, found) == _norm(prop, override.value)

    found = _read(el, override, around)
    if has_value(found):
        return "delivered", label, found
    if target.startswith("_text_") or target in ROLES:
        for role in ROLES:
            if role == target:
                continue
            probed = apply(html, [TokenOverride(prop, role, override.value)])
            if has_value(_read(_find(_parse(probed), section, node), override, around)):
                return "judgment", label, found
    return "plumbing", label, found


# ── Recording a real conversion ──────────────────────────────────


@contextmanager
def record(case: str = "", around: dict[int, dict[str, str]] | None = None) -> Iterator[Census]:
    """Record every override ``ComponentRenderer`` applies while the block runs.

    ``around`` is the ``surroundings`` of the converted document: a text inherits
    from the wrappers that later go around its section.
    """
    census = Census()
    steps: list[tuple[TokenOverride, bool]] = []
    real_apply = ComponentRenderer._apply_token_overrides
    real_render = ComponentRenderer.render_section

    def apply(self: ComponentRenderer, html: str, overrides: list[TokenOverride]) -> str:
        steps.clear()
        stepped = html
        for override in overrides:
            before, stepped = stepped, real_apply(self, stepped, [override])
            steps.append((override, stepped != before))
        whole = real_apply(self, html, overrides)
        if whole != stepped:
            raise RuntimeError(f"case {case}: one override at a time differs from the whole list")
        return whole

    def render(self: ComponentRenderer, match: ComponentMatch) -> RenderedSection:
        steps.clear()
        rendered = real_render(self, match)
        census.usage[match.component_slug] += 1
        for override, changed in steps:
            verdict = (
                ("changed", "", None)
                if changed
                else _classify(
                    rendered.html,
                    match.section,
                    override,
                    (around or {}).get(match.section_idx, {}),
                    lambda h, o: real_apply(self, h, o),
                )
            )
            census.rows.append(
                Row(case, match.section_idx, match.component_slug, override, *verdict)
            )
        return rendered

    with (
        patch.object(ComponentRenderer, "_apply_token_overrides", apply),
        patch.object(ComponentRenderer, "render_section", render),
    ):
        yield census


def census_case(case_id: str) -> tuple[Census, CapturedCase]:
    """Convert one case under ``record``; fail if a match was missed or rendered twice."""
    with record(case_id, surroundings(capture_case(case_id).html)) as census:
        captured = capture_case(case_id)
    emitted = sum(len(m.token_overrides) for m in captured.matches)
    if census.usage.total() != len(captured.matches) or len(census.rows) != emitted:
        raise RuntimeError(f"case {case_id}: recorded sections or overrides differ from match_all")
    return census, captured


# ── Tables ───────────────────────────────────────────────────────


def _table(title: str, head: tuple[str, ...], body: list[tuple[Any, ...]]) -> None:
    print(f"\n## {title}\n\n| {' | '.join(head)} |\n|{'---|' * len(head)}")
    for cells in body:
        print(f"| {' | '.join('-' if c is None else str(c) for c in cells)} |")


def _target(row: Row) -> str:
    return re.sub(r"^(_text_|_image_).*", r"\1*", row.override.target_class)


def report(censuses: dict[str, Census]) -> None:
    rows = [r for c in censuses.values() for r in c.rows]
    usage = sum((c.usage for c in censuses.values()), Counter[str]())
    no_ops = [r for r in rows if r.status in NO_OP]
    lost = [r for r in rows if r.status in LOST]
    emitted_n, no_op_n, lost_n = (Counter(r.slug for r in x) for x in (rows, no_ops, lost))

    by_status = Counter(r.status for r in rows)
    pairs = Counter(
        s for *_, s in {(r.case, r.section_idx, r.carrier, r.override.css_property, r.status) for r in no_ops}
    )  # fmt: skip
    print(f"{len(rows)} overrides emitted in {usage.total()} sections: ", end="")
    print(f"{by_status['changed']} changed, {len(no_ops)} no-op, {len(lost)} lost.")
    _table(
        "No-ops by class",
        ("class", "override rows", "distinct (section, node or surface, property)"),
        [(s, by_status[s], pairs[s]) for s in NO_OP] + [("total", len(no_ops), pairs.total())],
    )
    _table(
        "Templates by rendered sections",
        ("rank", "template", "sections", "emitted", "no-op", "lost", "cases (sections)"),
        [
            (i, slug, n, emitted_n[slug], no_op_n[slug], lost_n[slug],
             ", ".join(f"{k} ({c.usage[slug]})" for k, c in censuses.items() if c.usage[slug]))
            for i, (slug, n) in enumerate(sorted(usage.items(), key=lambda kv: (-kv[1], kv[0])), 1)
        ],
    )  # fmt: skip
    by_prop = Counter((r.slug, _target(r), r.override.css_property) for r in no_ops)
    lost_prop = Counter((r.slug, _target(r), r.override.css_property) for r in lost)
    _table(
        "No-ops per template and property",
        ("template", "target", "property", "no-op", "lost"),
        [(*k, n, lost_prop[k]) for k, n in sorted(by_prop.items())],
    )
    _table(
        "Every plumbing, judgment and unplaced row",
        ("case", "section", "template", "target", "node", "property", "wanted", "found", "class"),
        [
            (r.case, r.section_idx, r.slug, _target(r), r.carrier, r.override.css_property,
             r.override.value, r.found, r.status)
            for r in sorted(no_ops, key=lambda r: (r.slug, r.case, r.section_idx))
            if r.status != "delivered"
        ],
    )  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--cases", help="comma-separated case ids (default: every committed case)")
    args = parser.parse_args()
    cases = args.cases.split(",") if args.cases else [p.name for p in discover_cases()]
    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    censuses = {case: census_case(case)[0] for case in cases}  # logs first, then the report
    print(f"\nCommit {head}, cases {', '.join(cases)}\n")
    report(censuses)
    return 0


if __name__ == "__main__":
    sys.exit(main())
