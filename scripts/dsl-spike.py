#!/usr/bin/env python3
"""DSL spike runner (CE-19, #437). Report: docs/o1-spike.md.

Two steps, because the pinned scoring image has no Node:

    make dsl-spike-compile [CASES="5 6"]   # host, needs the maizzle-builder sidecar
    make dsl-spike-score                   # pinned image: case 5 against the committed baseline

Start the sidecar first (port 3001, or set MAIZZLE_BUILDER_URL):

    cd services/maizzle-builder && npm install && npm start

``compile`` converts each case as an import does, with the DSL flag on, and writes
``.tmpscratch/dsl-spike/<case>/{out.html,result.json}``. It stops at the conversion: an
import then fixes text contrast before it stores the HTML. Only case 5 is scored: no
other design may steer the rules before the verdict.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
os.environ["DESIGN_SYNC__DSL_COMPILER_ENABLED"] = "true"

from app.design_sync.converter_service import (  # noqa: E402
    ConversionResult,
    DesignConverterService,
)
from app.design_sync.diagnose.report import (  # noqa: E402
    load_structure_from_json,
    load_tokens_from_json,
)
from app.design_sync.dsl.builder import build_body  # noqa: E402
from app.design_sync.email_design_document import EmailDesignDocument  # noqa: E402
from app.design_sync.exceptions import MjmlCompileError  # noqa: E402
from app.design_sync.fidelity_gate import (  # noqa: E402
    DEBUG_DIR,
    GateError,
    gated_cases,
    render_case_sections,
    root_frame,
    score_rendered_case,
)
from app.design_sync.fidelity_runner import check_conversion  # noqa: E402
from app.design_sync.figma.tree_normalizer import normalize_tree  # noqa: E402
from app.qa_engine.file_size_analyzer import gmail_clip_state  # noqa: E402

OUT = REPO / ".tmpscratch/dsl-spike"
SCORED_CASE = "5"
START_SIDECAR = (
    "start the sidecar with: cd services/maizzle-builder && npm install && npm start "
    "(port 3001, or set MAIZZLE_BUILDER_URL)"
)


def load_document(case: str) -> EmailDesignDocument:
    structure = load_structure_from_json(DEBUG_DIR / case / "structure.json")
    tokens = load_tokens_from_json(DEBUG_DIR / case / "tokens.json")
    return EmailDesignDocument.from_legacy(structure, tokens, with_body=True)


def tree_warnings(case: str, document: EmailDesignDocument) -> list[tuple[str, str, str]]:
    """The builder's warnings, which a document does not store."""
    structure, _ = normalize_tree(load_structure_from_json(DEBUG_DIR / case / "structure.json"))
    layout = document.to_layout_description()
    body, warnings = build_body(
        structure, layout.sections, container_width=document.layout.container_width
    )
    if body != document.body:
        raise GateError(f"case {case}: the tree built here differs from the document's")
    return [(w.code, w.node_id, w.detail) for w in warnings]


async def compile_case(case: str) -> None:
    document = load_document(case)
    urls = {
        node_id: f"/api/v1/design-sync/assets/{node_id}.png"
        for path in sorted((DEBUG_DIR / case / "assets").glob("*.png"))
        for node_id in [path.stem.replace("_", ":")]
    }
    result = await DesignConverterService().convert_document_mjml(document, image_urls=urls)
    built = tree_warnings(case, document)
    size = len(result.html.encode())
    out = OUT / case
    out.mkdir(parents=True, exist_ok=True)
    (out / "out.html").write_text(result.html, encoding="utf-8")
    payload = {
        "section_node_ids": list(result.section_node_ids),
        "html_bytes": size,
        "gmail": gmail_clip_state(size),
        "tree_warning_counts": dict(sorted(Counter(code for code, _, _ in built).items())),
        "tree_warnings": built,
        "conversion_warnings": result.warnings,
        "quality_warnings": [str(w) for w in result.quality_warnings],
    }
    (out / "result.json").write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    print(
        f"case {case}: {len(result.section_node_ids)} sections, {size} bytes "
        f"({payload['gmail']}), {payload['tree_warning_counts']}, "
        f"{len(result.warnings)} conversion warnings"
    )


def score(case: str) -> int:
    """Compare the compiled HTML with the committed baseline; write crops and box heights."""
    out = OUT / case
    if not (out / "out.html").exists():
        raise GateError(f"case {case}: run make dsl-spike-compile first")
    payload = json.loads((out / "result.json").read_text())
    ids = tuple(payload["section_node_ids"])
    result = ConversionResult(
        html=(out / "out.html").read_text(encoding="utf-8"),
        sections_count=len(ids),
        layout=load_document(case).to_layout_description(),
        section_node_ids=ids,
    )
    report = check_conversion(case, result)
    rendered = asyncio.run(render_case_sections(case, result, root_frame(case).width))
    scored = score_rendered_case(case, rendered, dump_crops=out / "crops")
    (out / "render.png").write_bytes(rendered.png)
    (out / "scores.txt").write_text(report.format() + "\n")
    print(report.format())
    print("node         design height  render height")
    for node_id, section in scored.sections.items():
        print(f"{node_id:<12} {section.design_box[3]:>13} {rendered.boxes[section.marker][3]:>14}")
    return 1 if report.failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_compile = sub.add_parser("compile", help="compile cases through the sidecar")
    p_compile.add_argument("cases", nargs="*", help="case ids (default: all gated)")
    p_score = sub.add_parser("score", help="score a compiled case (pinned image only)")
    p_score.add_argument("case", choices=[SCORED_CASE])
    args = parser.parse_args()
    try:
        if args.cmd == "score":
            return score(args.case)
        for case in args.cases or gated_cases():
            asyncio.run(compile_case(case))
    except GateError as exc:
        print(f"dsl-spike: {exc}", file=sys.stderr)
        return 2
    except MjmlCompileError as exc:
        print(f"dsl-spike: {exc}. If it is not running, {START_SIDECAR}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
