"""Tests for LLM-friendly response formatters."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from unittest.mock import patch

from pydantic import BaseModel

from app.email_engine.css_compiler.compiler import CompilationResult, EmailCSSCompiler
from app.mcp.formatting import (
    _apply_token_budget,
    format_css_compilation,
    format_knowledge_result,
    format_qa_result,
    format_score_percent,
    format_simple_result,
    to_dict,
    truncate_html,
)
from app.qa_engine.schemas import QACheckResult, QAResultResponse


class TestTruncateHTML:
    def test_short_html_unchanged(self) -> None:
        html = "<p>Hello</p>"
        assert truncate_html(html) == html

    def test_long_html_truncated(self) -> None:
        html = "x" * 5000
        result = truncate_html(html, max_chars=100)
        assert len(result) < 5000
        assert "truncated" in result
        assert "4,900 chars remaining" in result

    def test_includes_total_size(self) -> None:
        html = "y" * 3000
        result = truncate_html(html, max_chars=1000)
        assert "3,000 total" in result


def _qa(checks: list[QACheckResult], score: float) -> QAResultResponse:
    return QAResultResponse(
        id=1,
        overall_score=score,
        passed=all(c.passed for c in checks),
        checks_passed=sum(1 for c in checks if c.passed),
        checks_total=len(checks),
        checks=checks,
        created_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
    )


def _passing(name: str) -> QACheckResult:
    return QACheckResult(check_name=name, passed=True, score=1.0)


_FAILING_DETAILS: dict[str, tuple[str, str]] = {
    "dark_mode": ("Missing 'color-scheme: light dark' CSS property on :root", "error"),
    "image_optimization": ("3 images are missing explicit width and height attributes", "warning"),
    "personalisation_syntax": ("Unbalanced '{{' delimiter found near the greeting block", "error"),
    "liquid_syntax": ("Unclosed '{% if %}' tag; expected a matching '{% endif %}'", "warning"),
}


class TestFormatScorePercent:
    def test_rounds_to_whole_percent(self) -> None:
        assert format_score_percent(0.949) == "95%"


class TestFormatQAResult:
    def test_all_passing(self) -> None:
        checks = [_passing(f"check_{i}") for i in range(11)]
        result = format_qa_result(_qa(checks, 1.0))
        assert "PASSED" in result
        assert "100%" in result
        assert "11/11" in result
        assert "Email is ready" in result
        assert "FAILED" not in result

    def test_failing_checks_with_high_score(self) -> None:
        checks = [_passing(f"check_{i}") for i in range(10)]
        checks += [
            QACheckResult(
                check_name=name, passed=False, score=0.0, details=details, severity=severity
            )
            for name, (details, severity) in _FAILING_DETAILS.items()
        ]
        result = format_qa_result(_qa(checks, 0.949))
        assert "FAILED" in result
        assert "PASSED" not in result
        assert "95%" in result
        assert "4 of 14 checks failed" in result
        for name, (details, severity) in _FAILING_DETAILS.items():
            assert f"### {name} ({severity})" in result
            assert details in result
        assert "Fix the issues above" in result
        assert "/100" not in result

    def test_failing_check_without_details_does_not_print_none(self) -> None:
        checks = [QACheckResult(check_name="dark_mode", passed=False, score=0.0, details=None)]
        result = format_qa_result(_qa(checks, 0.5))
        assert "### dark_mode (warning)" in result
        assert "None" not in result


class TestFormatKnowledgeResult:
    def test_empty_results(self) -> None:
        result = format_knowledge_result([])
        assert "No results found" in result

    def test_formats_results_with_relevance(self) -> None:
        result = format_knowledge_result(
            [
                {
                    "title": "CSS Grid in Email",
                    "score": 0.85,
                    "domain": "compatibility",
                    "content": "CSS Grid is...",
                },
            ]
        )
        assert "CSS Grid in Email" in result
        assert "85%" in result


class TestFormatCSSCompilation:
    def test_shows_size_reduction(self) -> None:
        result = format_css_compilation(
            CompilationResult(
                html="<html>compiled</html>",
                original_size=10000,
                compiled_size=6000,
                removed_properties=[],
                conversions=[],
                warnings=[],
                compile_time_ms=1.0,
            )
        )
        assert "40%" in result
        assert "10,000" in result
        assert "<html>compiled</html>" in result

    def test_real_compiler_output_lists_conversions_and_html(self) -> None:
        html = (
            "<html><head><style>.a{display:flex;gap:8px}</style></head>"
            '<body><div class="a">x</div></body></html>'
        )
        compiled = EmailCSSCompiler().compile(html)
        assert len(compiled.conversions) >= 1
        conversion = compiled.conversions[0]

        result = format_css_compilation(compiled)

        assert compiled.html in result
        assert f"{conversion.original_property}: {conversion.original_value}" in result
        assert f"{conversion.replacement_property}: {conversion.replacement_value}" in result
        assert conversion.reason in result
        assert "`?`" not in result


class TestFormatSimpleResult:
    def test_format_list_as_bullets(self) -> None:
        """List input formatted as bullet items."""
        result = format_simple_result(["item1", "item2", "item3"], "Test")
        assert "item1" in result
        assert "item2" in result
        assert "Test" in result


class TestToDict:
    def test_pydantic_model_to_dict(self) -> None:
        """Pydantic model converts to dict via model_dump."""

        class SampleModel(BaseModel):
            name: str
            value: int

        model = SampleModel(name="test", value=42)
        result = to_dict(model)
        assert result == {"name": "test", "value": 42}

    def test_dataclass_to_dict(self) -> None:
        """Dataclass converts to dict via asdict."""

        @dataclass
        class SampleDC:
            name: str
            value: int

        dc = SampleDC(name="test", value=42)
        result = to_dict(dc)
        assert result == {"name": "test", "value": 42}


class TestApplyTokenBudget:
    def test_truncation_with_marker(self) -> None:
        """Response exceeding budget is truncated with marker."""
        long_text = "x" * 50_000

        with patch("app.mcp.formatting.get_settings") as mock_settings:
            mock_settings.return_value.mcp.max_response_tokens = 100  # 400 chars
            result = _apply_token_budget(long_text)
            assert len(result) < 50_000
            assert "truncated to fit token budget" in result
