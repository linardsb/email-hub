"""CE-21 (#440) single-design, single-section convert CLI.

Unit tests (no browser) run in ``make test`` and the CI Test step on real case
data, with the committed reference standing in as the render: row shape, the
``--section`` filter, refusals and the written files. ``TestCliEqualsGate``
renders in Chromium and runs only in the pinned image (``make fidelity-gate``).
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.design_sync import fidelity_gate
from app.design_sync.converter_service import ConversionResult
from app.design_sync.diagnose import convert
from app.design_sync.fidelity_gate import (
    DEBUG_DIR,
    RenderedCase,
    gated_cases,
    load_baseline,
    score_cases,
)
from app.design_sync.tests.regression_runner import run_case_conversion

CASE_9 = DEBUG_DIR / "9"


def _fake_render(
    monkeypatch: pytest.MonkeyPatch,
    *,
    png: bytes | None = None,
    drop: str | None = None,
    conversion: ConversionResult | None = None,
) -> None:
    """Render = the committed reference (or ``png``), boxes = the baseline's design boxes."""

    async def fake(case: str, result: ConversionResult, width: int) -> RenderedCase:
        sections = load_baseline().cases[case].sections.values()
        boxes = {s.marker: s.design_box for s in sections if s.marker != drop}
        reference = (DEBUG_DIR / case / "reference_1x.png").read_bytes()
        return RenderedCase(png or reference, boxes, conversion or result)

    monkeypatch.setattr(fidelity_gate, "render_case_sections", fake)


class TestConvertCase:
    def test_rows_join_node_template_and_score(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("FIDELITY_IMAGE", raising=False)
        _fake_render(monkeypatch)

        report = convert.convert_case(CASE_9, out=tmp_path)

        written: dict[str, Any] = json.loads((tmp_path / "sections.json").read_text())
        rows: list[dict[str, Any]] = written["sections"]
        baseline = load_baseline().cases["9"].sections
        assert len(rows) == 10
        assert [(r["section"], r["node_id"]) for r in rows] == [
            (s.marker, node_id) for node_id, s in baseline.items()
        ]
        assert rows[4] == {
            "section": "section_4",
            "node_id": "2833:2109",
            "template": "col-icon",
            "confidence": 0.92,
            "score": 1.0,
            "diagnostics": [],
        }
        assert (rows[7]["template"], rows[7]["confidence"]) == ("article-card", 0.9)
        assert written["case"] == "9"
        assert written["environment"]["image"] == "unpinned"
        assert written == report.model_dump(mode="json")

    def test_section_zero_filters_rows_only(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_render(monkeypatch)
        assert convert.main([str(CASE_9), "--section", "0", "--out", str(tmp_path)]) == 0
        written: dict[str, Any] = json.loads((tmp_path / "sections.json").read_text())
        rows: list[dict[str, Any]] = written["sections"]
        assert [(r["section"], r["node_id"]) for r in rows] == [("section_0", "2833:2074")]
        assert len(written["diagnostics"]) == 10

    def test_skipped_section_keeps_its_row(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_render(monkeypatch, drop="section_0")
        report = convert.convert_case(CASE_9, out=tmp_path)
        assert len(report.sections) == 10
        assert report.sections[0].score is None
        assert report.sections[0].diagnostics == [
            {
                "stage": "score",
                "severity": "warning",
                "node_id": "2833:2074",
                "message": "section_0: no render box",
            }
        ]

    def test_converter_warnings_passed_through(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        conversion = run_case_conversion(CASE_9)
        assert conversion is not None
        first, *rest = conversion.quality_warnings
        # The corpus has only "warning": one "error" shows the severity is not hard-coded.
        edited = replace(conversion, quality_warnings=[replace(first, severity="error"), *rest])
        _fake_render(monkeypatch, conversion=edited)
        report = convert.convert_case(CASE_9, out=tmp_path)
        expected = [
            ("warning", "Duplicate color removed: Black (#000000)"),
            ("error", first.message),
            *(("warning", w.message) for w in rest),
        ]
        assert len(expected) == 10
        assert report.diagnostics == [
            {"stage": "convert", "severity": severity, "node_id": None, "message": message}
            for severity, message in expected
        ]

    def test_files_hold_html_render_and_composite(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reference = Image.open(CASE_9 / "reference_1x.png").convert("RGB")
        width, height = reference.size
        solid = Image.new("RGB", (width, height + 100), "teal")
        buf = io.BytesIO()
        solid.save(buf, format="PNG")
        _fake_render(monkeypatch, png=buf.getvalue())
        conversion = run_case_conversion(CASE_9)
        assert conversion is not None

        convert.convert_case(CASE_9, out=tmp_path)

        assert (tmp_path / "out.html").read_text(encoding="utf-8") == conversion.html
        assert (tmp_path / "render.png").read_bytes() == buf.getvalue()
        composite = Image.open(tmp_path / "composite.png").convert("RGB")
        assert composite.size == (1288, height + 100)
        left = composite.crop((0, 0, width, height))
        right = composite.crop((width + 8, 0, 1288, height + 100))
        assert left.tobytes() == reference.tobytes()
        assert right.tobytes() == solid.tobytes()

    def test_crop_pair_written(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _fake_render(monkeypatch)
        convert.convert_case(CASE_9, out=tmp_path)
        assert (tmp_path / "crops/9/2833_2109.png").is_file()


class TestMainRefuses:
    @pytest.mark.parametrize("section", ["10", "-1"])
    def test_section_out_of_range(
        self,
        section: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _fake_render(monkeypatch)
        assert convert.main([str(CASE_9), "--section", section, "--out", str(tmp_path)]) == 2
        assert re.search(r"\b0\b\D{1,8}\b9\b", capsys.readouterr().err)

    # tmp_path carries the test id: keep the expected words out of both.
    @pytest.mark.parametrize(
        ("missing", "named"),
        [(None, "debug"), ("reference_1x.png",) * 2, ("manifest.yaml",) * 2],
        ids=["outside", "no_ref", "no_man"],
    )
    def test_bad_directory_before_render(
        self,
        missing: str | None,
        named: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        async def boom(case: str, result: ConversionResult, width: int) -> RenderedCase:
            raise AssertionError("rendered")

        monkeypatch.setattr(fidelity_gate, "render_case_sections", boom)
        case_dir = tmp_path / "5"
        case_dir.mkdir()
        for name in ("structure.json", "tokens.json", "manifest.yaml", "reference_1x.png"):
            if name != missing:
                shutil.copy(DEBUG_DIR / "5" / name, case_dir)
        if missing is not None:
            monkeypatch.setattr(fidelity_gate, "DEBUG_DIR", tmp_path)
            monkeypatch.setattr(fidelity_gate, "REPO", tmp_path)  # `reference` is relative to it

        assert convert.main([str(case_dir), "--out", str(tmp_path / "out")]) == 2
        assert named in capsys.readouterr().err


# ── CLI == gate (pinned image only) ──────────────────────────────


@pytest.mark.fidelity_gate
@pytest.mark.skipif(
    os.environ.get("FIDELITY_GATE_ENV") != "pinned",
    reason="fidelity gate renders only in the pinned Playwright image: run make fidelity-gate",
)
class TestCliEqualsGate:
    @pytest.mark.parametrize("case", gated_cases())
    def test_scores_equal_gate(self, case: str, tmp_path: Path) -> None:
        assert convert.main([str(DEBUG_DIR / case), "--out", str(tmp_path)]) == 0
        rows: list[dict[str, Any]] = json.loads((tmp_path / "sections.json").read_text())[
            "sections"
        ]
        gate = score_cases([case]).cases[case]
        scored = {r["node_id"]: r["score"] for r in rows if r["score"] is not None}
        assert scored == {node_id: s.score for node_id, s in gate.sections.items()}
        assert {r["node_id"] for r in rows if r["score"] is None} == set(gate.skipped)
