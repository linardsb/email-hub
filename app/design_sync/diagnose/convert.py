"""Convert, render and score one design, or one of its sections (CE-21, #440).

    python -m app.design_sync.diagnose.convert data/debug/9 [--section 4] [--out DIR]
    make convert-case CASE=9 SECTION=4      # same, in the gate's pinned image

Runs the fidelity gate's own convert, render and score steps, so a score here is
the gate's score for that section in the same environment. Scores from different
environments do not compare; ``environment`` in the report names the one used.

Files in the output directory (default ``.tmpscratch/convert/<case>/``):

- ``out.html``: the converter's output, unmodified. Its image srcs are API paths,
  so images do not load when it is opened from disk; ``render.png`` shows them.
- ``render.png``, and ``composite.png`` with the design reference on its left.
- ``crops/<case>/<node>.png``: design and render side by side, per scored section.
- ``sections.json``: the ``CaseReport``.

Docs: ``docs/fidelity-gate.md`` (Converting one case).
"""

from __future__ import annotations

import argparse
import io
import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from app.design_sync import fidelity_gate
from app.design_sync.converter_service import ConversionResult
from app.shared.imaging import safe_image_open

DEFAULT_OUT = Path(".tmpscratch/convert")  # under the repo root, one directory per case

Diagnostic = dict[str, str | None]  # stage, severity, node_id, message


@dataclass(frozen=True)
class CaseFiles:
    """Where ``convert_case`` writes one case's files; listed in the module docstring."""

    out: Path

    @classmethod
    def default(cls, case: str) -> CaseFiles:
        return cls(fidelity_gate.REPO / DEFAULT_OUT / case)

    @property
    def html(self) -> Path:
        return self.out / "out.html"

    @property
    def render(self) -> Path:
        return self.out / "render.png"

    @property
    def composite(self) -> Path:
        return self.out / "composite.png"

    @property
    def report(self) -> Path:
        return self.out / "sections.json"

    @property
    def crops(self) -> Path:
        return self.out / "crops"

    def crop(self, case: str, node_id: str) -> Path:
        return fidelity_gate.crop_path(self.crops, case, node_id)


class SectionResult(BaseModel):
    """One section marker's row; ``score`` is None when the gate skipped it."""

    section: str
    node_id: str
    template: str
    confidence: float
    score: float | None
    diagnostics: list[Diagnostic]


class CaseReport(BaseModel):
    """What ``sections.json`` holds; ``diagnostics`` are the converter's, without a node id."""

    case: str
    environment: fidelity_gate.Environment
    sections: list[SectionResult]
    diagnostics: list[Diagnostic]


def _diagnostic(stage: str, severity: str, node_id: str | None, message: str) -> Diagnostic:
    return {"stage": stage, "severity": severity, "node_id": node_id, "message": message}


def _gated_case(case_dir: Path) -> str:
    """The case id of ``case_dir``, which the gate resolves by name under ``data/debug/``."""
    resolved = case_dir.resolve()
    if resolved.parent != fidelity_gate.DEBUG_DIR.resolve():
        raise fidelity_gate.GateError(f"{case_dir}: not a case directory under data/debug/")
    for name in ("manifest.yaml", fidelity_gate.REFERENCE_NAME):
        if not (resolved / name).exists():
            raise fidelity_gate.GateError(f"case {resolved.name}: missing {name}")
    return resolved.name


def _section_rows(
    result: ConversionResult, scored: fidelity_gate.CaseBaseline
) -> list[SectionResult]:
    rows: list[SectionResult] = []
    for idx, node_id in enumerate(result.section_node_ids):
        section = scored.sections.get(node_id)
        rows.append(
            SectionResult(
                section=f"section_{idx}",
                node_id=node_id,
                template=result.section_templates[idx],
                confidence=result.match_confidences[idx],
                score=section.score if section is not None else None,
                diagnostics=[]
                if section is not None
                else [_diagnostic("score", "warning", node_id, scored.skipped[node_id])],
            )
        )
    return rows


def convert_case(
    case_dir: Path, *, section: int | None = None, out: Path | None = None
) -> CaseReport:
    """Convert, render and score a case; ``section`` keeps that marker's row only.

    Synchronous, and calls ``asyncio.run``: from async code use ``asyncio.to_thread``.
    """
    case = _gated_case(case_dir)
    files = CaseFiles(out) if out is not None else CaseFiles.default(case)
    rendered = fidelity_gate.render_case(case)
    result = rendered.result
    count = len(result.section_node_ids)
    if section is not None and section not in range(count):
        raise fidelity_gate.GateError(f"case {case}: no section {section}, use 0 to {count - 1}")

    scored = fidelity_gate.score_rendered_case(case, rendered, dump_crops=files.crops)
    rows = _section_rows(result, scored)
    report = CaseReport(
        case=case,
        environment=fidelity_gate.current_environment(),
        sections=rows if section is None else [rows[section]],
        diagnostics=[
            *(_diagnostic("convert", "warning", None, w) for w in result.warnings),
            *(_diagnostic("convert", q.severity, None, q.message) for q in result.quality_warnings),
        ],
    )

    files.out.mkdir(parents=True, exist_ok=True)
    files.html.write_text(result.html, encoding="utf-8")
    files.render.write_bytes(rendered.png)
    reference = safe_image_open(fidelity_gate.DEBUG_DIR / case / fidelity_gate.REFERENCE_NAME)
    render = safe_image_open(io.BytesIO(rendered.png))
    fidelity_gate.side_by_side(reference, render).save(files.composite)
    files.report.write_text(report.model_dump_json(indent=1) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    """Run the command line; 2 when the gate refuses the case or the section."""
    parser = argparse.ArgumentParser(
        prog="python -m app.design_sync.diagnose.convert",
        description="Convert, render and score one design under data/debug/.",
    )
    parser.add_argument("case_dir", type=Path, help="case directory, e.g. data/debug/9")
    parser.add_argument("--section", type=int, help="keep only this section's row (0-based)")
    parser.add_argument("--out", type=Path, help="default: .tmpscratch/convert/<case>/")
    args = parser.parse_args(argv)
    out: Path | None = args.out
    try:
        report = convert_case(args.case_dir, section=args.section, out=out)
    except fidelity_gate.GateError as exc:
        sys.stderr.write(f"convert: {exc}\n")
        return 2
    for row in report.sections:
        score = f"{row.score:.4f}" if row.score is not None else "-"
        sys.stdout.write(
            f"{row.section:<11} {row.node_id:<10} {row.template:<24} {row.confidence:.2f} {score}\n"
        )
    shown = out if out is not None else DEFAULT_OUT / report.case
    sys.stdout.write(f"wrote {shown}/\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
