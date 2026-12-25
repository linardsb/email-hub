"""The repair pipeline keeps the content of every real email in the repo."""

import re
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup
from bs4.element import Comment

from app.components.data.seeds import COMPONENT_SEEDS
from app.qa_engine.repair.pipeline import RepairPipeline
from app.qa_engine.tests._helpers import contains_in_order

_ROOT = Path(__file__).resolve().parents[4]
_OPENER = r"<!--\s*\[if[^\]]*\]\s*>"
_CLOSER = r"<!\[endif\]\s*-->"
_MARKER_RE = re.compile(f"{_OPENER}|{_CLOSER}", re.IGNORECASE)
# The marker with the comment tokens that show its content to other clients.
_WRAPPER_RE = re.compile(rf"{_OPENER}(?:<!--\s*-->|<!-->)?|(?:<!--\s*)?{_CLOSER}", re.IGNORECASE)


def _fixtures() -> dict[str, str]:
    groups = {
        "library": {p.stem: p for p in (_ROOT / "app/ai/templates/library").glob("*.html")},
        "debug": {f"{p.parent.name}/{p.stem}": p for p in _ROOT.glob("data/debug/*/*.html")},
    }
    html = {
        f"{g}:{n}": p.read_text("utf-8") for g, files in groups.items() for n, p in files.items()
    }
    seeds = {f"seed:{seed['slug']}": str(seed["html_source"]) for seed in COMPONENT_SEEDS}
    assert groups["library"]
    assert groups["debug"]
    assert seeds
    return html | seeds


def _content(html: str) -> Counter[str]:
    """Count markers, words and links: as a browser shows them, and with conditionals opened up."""
    found = Counter(f"marker {marker}" for marker in _MARKER_RE.findall(html))
    for view, source in (("browser", html), ("unwrapped", _WRAPPER_RE.sub("", html))):
        soup = BeautifulSoup(source, "html.parser")
        found.update(f"{view} word {word}" for word in soup.get_text().split())
        for attr in ("href", "src"):
            values = [str(tag[attr]) for tag in soup.select(f"[{attr}]")]
            found.update(f"{view} {attr} {value}" for value in values if value)
    return found


def _ordinary_comments(html: str) -> Counter[str]:
    soup = BeautifulSoup(_WRAPPER_RE.sub("", html), "html.parser")
    return Counter(str(c) for c in soup.find_all(string=lambda text: isinstance(text, Comment)))


def test_default_pipeline_loses_no_content() -> None:
    losses: dict[str, list[str]] = {}
    for name, html in _fixtures().items():
        if lost := _content(html) - _content(RepairPipeline().run(html).html):
            losses[name] = list(lost)[:3]
    assert not losses, f"{len(losses)} fixtures lose content: {losses}"


def test_insert_only_pipeline_only_inserts() -> None:
    problems: list[str] = []
    for name, html in _fixtures().items():
        result = RepairPipeline(insert_only=True).run(html)
        if _content(html) - _content(result.html):
            problems.append(f"{name}: content lost")
        if _ordinary_comments(html) - _ordinary_comments(result.html):
            problems.append(f"{name}: comment lost")
        if not contains_in_order(result.html, html):
            problems.append(f"{name}: input characters lost or moved")
        problems.extend(f"{name}: {w}" for w in result.warnings if "rolled back" in w)
    assert not problems, "\n".join(problems)
