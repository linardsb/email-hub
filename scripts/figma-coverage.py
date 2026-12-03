#!/usr/bin/env python3
"""Auto-layout and layer-naming coverage of ``structure.json`` files (CE-5).

Usage: uv run python scripts/figma-coverage.py data/debug/*/structure.json
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

FRAME_LIKE = {"FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE", "SECTION"}
AUTO_LAYOUT = {"HORIZONTAL", "VERTICAL", "GRID"}
SIZINGS = ("FIXED", "HUG", "FILL", None)
DEFAULT_NAME = re.compile(
    r"^(Frame|Group|Rectangle|Ellipse|Vector|Line|Image|Component|Instance)( \d+)?$"
)


def walk(node: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = [node]
    for child in node.get("children") or []:
        nodes.extend(walk(child))
    return nodes


def sizing(nodes: list[dict[str, Any]], axis: str) -> str:
    counts = Counter(n.get(f"layout_sizing_{axis}") for n in nodes)
    return "/".join(str(counts[s]) for s in SIZINGS)


def prefix(name: str) -> str:
    """Leading token of a layer name, digits dropped: ``mj-text`` -> ``mj``."""
    return (re.split(r"[\s\-_/(,.:]", name.strip(), maxsplit=1)[0]).rstrip("0123456789") or name


def main(paths: list[str]) -> None:
    print(
        f"{'case':<14}{'nodes':>6}{'frame':>6}{'auto':>6}{'mj-%':>6}{'dflt%':>6}{'width':>7}"
        "  H FIXED/HUG/FILL/None  V FIXED/HUG/FILL/None"
    )
    for raw_path in paths:
        path = Path(raw_path)
        roots = [
            root
            for page in json.loads(path.read_text())["pages"]
            for root in page.get("children") or []
        ]
        nodes = [node for root in roots for node in walk(root)]
        if not nodes:
            print(f"{path.parent.name:<14}  no nodes")
            continue
        frames = [n for n in nodes if n.get("type") in FRAME_LIKE]
        auto = sum(n.get("layout_mode") in AUTO_LAYOUT for n in frames)
        names = [n.get("name") or "" for n in nodes]
        mj = 100 * sum(x.startswith("mj-") for x in names) / len(nodes)
        default = 100 * sum(bool(DEFAULT_NAME.match(x)) for x in names) / len(nodes)
        widths = ",".join(str(round(r.get("width") or 0)) for r in roots)
        print(
            f"{path.parent.name:<14}{len(nodes):>6}{len(frames):>6}{auto:>6}{mj:>6.0f}"
            f"{default:>6.0f}{widths:>7}  {sizing(nodes, 'horizontal'):<21}"
            f"  {sizing(nodes, 'vertical')}"
        )
        top = Counter(prefix(x) for x in names).most_common(10)
        print("    prefixes: " + ", ".join(f"{p} {c}" for p, c in top))


if __name__ == "__main__":
    main(sys.argv[1:])
