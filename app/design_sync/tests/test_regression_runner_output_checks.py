"""Regression-runner output checks: Gmail clip size state and QA lint findings.

Run against real ``data/debug/<case>/`` conversions only. ``passed``, ``score``
and ``severity`` are baseline data and are never asserted here.
"""

from __future__ import annotations

import asyncio
import json
from functools import cache
from pathlib import Path

import pytest
from lxml import html as lxml_html

from app.design_sync.converter_service import ConversionResult
from app.design_sync.tests.manifest_schema import CaseManifest
from app.design_sync.tests.regression_runner import (
    collect_metrics,
    discover_cases,
    load_case_manifest,
    run_case_conversion,
    write_report,
)
from app.qa_engine.check_config import load_defaults
from app.qa_engine.checks import deliverability
from app.qa_engine.checks._factory import get_check
from app.qa_engine.file_size_analyzer import (
    GMAIL_CLIP_BYTES,
    GMAIL_WARN_BYTES,
    gmail_clip_state,
)

_DEBUG_DIR = Path(__file__).resolve().parents[3] / "data" / "debug"
_LINT_NAMES = ("css_support", "html_validation")


def _case_ids() -> list[str]:
    return [p.name for p in discover_cases(_DEBUG_DIR)]


@cache
def _convert(case_name: str) -> ConversionResult | None:
    """Convert a case once; shared by the per-case, padding and report tests."""
    return run_case_conversion(_DEBUG_DIR / case_name)


def _load(case_name: str) -> tuple[CaseManifest, ConversionResult]:
    manifest = load_case_manifest(_DEBUG_DIR / case_name)
    if manifest.reference_only:
        pytest.skip(f"{case_name}: reference_only")
    result = _convert(case_name)
    if result is None:
        pytest.skip(f"{case_name}: missing converter inputs")
    return manifest, result


def _first_converter_case() -> tuple[CaseManifest, ConversionResult]:
    for name in _case_ids():
        manifest = load_case_manifest(_DEBUG_DIR / name)
        if manifest.reference_only:
            continue
        result = _convert(name)
        if result is not None:
            return manifest, result
    pytest.skip("no converter case available")


# ── a. Boundaries ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("size", "state"),
    [
        (88_780, "ok"),
        (88_781, "warn"),
        (104_448, "warn"),
        (104_449, "over"),
    ],
)
def test_gmail_clip_state_boundaries(size: int, state: str) -> None:
    assert gmail_clip_state(size) == state


# ── b. Matches QA today ──────────────────────────────────────────


def test_constants_match_deliverability_check() -> None:
    """Pin the Gmail clip size to the deliverability check's."""
    assert GMAIL_CLIP_BYTES == deliverability._GMAIL_CLIP_SIZE


_QA_SIZE_ISSUES: dict[str, list[str]] = {"ok": [], "warn": ["warning"], "over": ["error"]}


@pytest.mark.parametrize(
    "size",
    [GMAIL_WARN_BYTES, GMAIL_WARN_BYTES + 1, GMAIL_CLIP_BYTES, GMAIL_CLIP_BYTES + 1],
)
def test_size_state_matches_deliverability_lines(size: int) -> None:
    """The runner's warn/over lines are the deliverability check's html_hygiene size lines."""
    _, result = _first_converter_case()
    pad = size - len(result.html.encode("utf-8"))
    if pad < 0:
        pytest.skip(f"real case already larger than {size} bytes")
    html = result.html + " " * pad

    hygiene = deliverability._score_html_hygiene(lxml_html.fromstring(html), html)
    size_issues = [i.severity for i in hygiene.issues if i.description.startswith("HTML size (")]

    assert size_issues == _QA_SIZE_ISSUES[gmail_clip_state(size)]


# ── c. Per case ──────────────────────────────────────────────────


@pytest.mark.parametrize("case_name", _case_ids())
def test_case_output_checks(case_name: str) -> None:
    manifest, result = _load(case_name)
    metrics = collect_metrics(manifest, result.html, result)

    assert metrics.html_bytes == len(result.html.encode("utf-8"))
    assert metrics.size_limit_bytes == 104_448
    assert set(metrics.lint) == set(_LINT_NAMES)

    defaults = load_defaults()
    for name in _LINT_NAMES:
        check_result = asyncio.run(
            get_check(name).run(result.html, defaults.get_check_config(name))
        )
        expected = check_result.details.split("; ") if check_result.details is not None else []
        assert metrics.lint[name].findings == expected, name


# ── d. Report-only ───────────────────────────────────────────────


def test_oversize_html_is_reported_not_scored() -> None:
    manifest, result = _first_converter_case()
    base = collect_metrics(manifest, result.html, result)

    pad = 104_449 - len(result.html.encode("utf-8"))
    if pad < 0:
        pytest.skip("real case already larger than 104_449 bytes")
    padded_html = result.html + " " * pad
    assert len(padded_html.encode("utf-8")) == 104_449

    padded = collect_metrics(manifest, padded_html, result)
    assert padded.overall_score == base.overall_score
    assert padded.size_state == "over"


# ── e. Report file ───────────────────────────────────────────────


def test_report_json_carries_output_checks(tmp_path: Path) -> None:
    manifest, result = _first_converter_case()
    metrics = collect_metrics(manifest, result.html, result)
    write_report(tmp_path, metrics)

    report = json.loads((tmp_path / "report.json").read_text())
    for key in ("html_bytes", "size_state", "size_limit_bytes", "lint"):
        assert key in report
    assert isinstance(report["lint"]["css_support"]["findings"], list)
