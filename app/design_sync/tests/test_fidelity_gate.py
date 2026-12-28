# pyright: reportPrivateUsage=false
"""CE-1 (#419) per-section fidelity gate.

Unit tests (no browser) run in ``make test`` and the CI Test step: the
``section_node_ids`` marker mapping on the real cases, crop geometry, scoring,
``compare`` rules, the baseline schema, committed fixtures and the re-stamp
guards. ``test_fidelity_gate_holds_baseline`` renders in Chromium and runs only
in the pinned image (``make fidelity-gate``).
"""

from __future__ import annotations

import html
import io
import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageOps
from pydantic import ValidationError

from app.design_sync import fidelity_gate
from app.design_sync.converter_service import ConversionResult
from app.design_sync.fidelity_case_scorer import _ASSET_SRC_RE
from app.design_sync.fidelity_gate import (
    BASELINE_PATH,
    DEBUG_DIR,
    REPO,
    Box,
    CaseBaseline,
    Environment,
    FidelityBaseline,
    GateError,
    GateReport,
    RenderedCase,
    ScoreRun,
    SectionBaseline,
    SectionRow,
    Stamp,
    check,
    compare,
    design_box,
    gated_cases,
    load_baseline,
    render_case,
    restamp,
    root_frame,
    score_cases,
    score_rendered_case,
    score_section,
)
from app.design_sync.figma.layout_analyzer import EmailSection
from app.design_sync.tests.regression_runner import load_case_manifest, run_case_conversion

CASES = ["5", "6", "7", "8", "9", "10", "reframe"]
_MARKER_RE = re.compile(r"<!-- (/?)section:section_(\d+) -->")
_ENV = Environment(image="img:1", playwright="1.0")


@cache
def _convert(case: str) -> ConversionResult:
    result = run_case_conversion(DEBUG_DIR / case)
    if result is None or result.layout is None:
        pytest.skip(f"case {case}: structure.json/tokens.json not present")
    return result


def _layout_sections(case: str) -> list[EmailSection]:
    layout = _convert(case).layout
    assert layout is not None
    return list(layout.sections)


def _text(fragment: str) -> str:
    """Visible text of an HTML fragment, whitespace-collapsed and lowercased."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip().lower()


# ── section_node_ids (Task 2) ────────────────────────────────────


@pytest.mark.parametrize("case", CASES)
class TestSectionNodeIds:
    def test_markers_are_flat(self, case: str) -> None:
        depth = 0
        for m in _MARKER_RE.finditer(_convert(case).html):
            depth += -1 if m.group(1) else 1
            assert 0 <= depth <= 1, f"case {case}: nested section marker at section_{m.group(2)}"
        assert depth == 0

    def test_one_marker_per_node_id(self, case: str) -> None:
        result = _convert(case)
        opened = {int(m.group(2)) for m in _MARKER_RE.finditer(result.html) if not m.group(1)}
        assert opened == set(range(len(result.section_node_ids)))

    def test_node_ids_are_unique_layout_sections(self, case: str) -> None:
        result = _convert(case)
        layout_ids = {s.node_id for s in _layout_sections(case)}
        assert len(set(result.section_node_ids)) == len(result.section_node_ids)
        assert set(result.section_node_ids) <= layout_ids

    def test_marker_wraps_its_own_node(self, case: str) -> None:
        """Marker ``section_i`` holds the text of ``section_node_ids[i]`` (order, not just set)."""
        result = _convert(case)
        by_id = {s.node_id: s for s in _layout_sections(case)}
        checked = 0
        for i, node_id in enumerate(result.section_node_ids):
            m = re.search(
                rf"<!-- section:section_{i} -->(.*?)<!-- /section:section_{i} -->",
                result.html,
                re.DOTALL,
            )
            assert m is not None
            body = _text(m.group(1))
            texts = [t for t in (_text(x.content) for x in by_id[node_id].texts) if t]
            if not body or not texts:  # image-only render or text-less section
                continue
            assert any(t[:20] in body for t in texts), f"section_{i} does not hold {node_id}"
            checked += 1
        assert checked >= 4

    def test_unmarked_set_matches_baseline(self, case: str) -> None:
        if not BASELINE_PATH.exists():
            pytest.skip("no fidelity baseline committed yet")
        baseline = load_baseline()
        if case not in baseline.cases:
            pytest.skip(f"case {case} not in the fidelity baseline")
        marked = set(_convert(case).section_node_ids)
        unmarked = {
            s.node_id: s.section_type.value
            for s in _layout_sections(case)
            if s.node_id not in marked
        }
        assert unmarked == baseline.cases[case].unmarked, "unmarked set changed: re-stamp needed"


# ── Geometry and scoring (Task 7 b, c) ───────────────────────────


class TestDesignBox:
    def test_case6_peel_row_members_side_by_side(self) -> None:
        by_id = {s.node_id: s for s in _layout_sections("6")}
        root = fidelity_gate.root_frame("6")
        origin, width = (root.x, root.y), root.width
        boxes = [
            design_box(by_id[n], origin, (width, 10_000))
            for n in ("2833:1455", "2833:1460", "2833:1465", "2833:1470")
        ]
        assert all(b is not None for b in boxes)
        xs = [b[0] for b in boxes if b]
        assert xs == sorted(xs) and len(set(xs)) == 4
        assert len({b[1] for b in boxes if b}) == 1
        assert all(0 <= b[0] and b[0] + b[2] <= width for b in boxes if b)

    @pytest.mark.parametrize("case", CASES)
    def test_every_box_inside_frame(self, case: str) -> None:
        sections = _layout_sections(case)
        root = fidelity_gate.root_frame(case)
        for s in sections:
            assert s.x_position is not None and s.y_position is not None and s.width is not None
            assert s.x_position - root.x >= 0
            assert s.y_position - root.y >= 0
            assert round(s.x_position - root.x + s.width) <= root.width, s.node_id

    def test_clips_to_reference(self) -> None:
        s = _layout_sections("5")[-1]
        root = fidelity_gate.root_frame("5")
        box = design_box(s, (root.x, root.y), (600, 10))
        assert box is not None and box[3] == 0


class TestScoreSection:
    def test_identity_and_inversion(self) -> None:
        ref = Image.open(DEBUG_DIR / "5/reference_1x.png").convert("RGB")
        box = (0, 0, ref.width, 400)
        assert score_section(ref, ref, box, box) == 1.0
        assert score_section(ref, ImageOps.invert(ref), box, box) < 0.5

    def test_render_crop_resized_to_design_crop(self) -> None:
        ref = Image.open(DEBUG_DIR / "5/reference_1x.png").convert("RGB")
        dbox = (0, 0, 300, 200)
        doubled = ref.crop((0, 0, 300, 200)).resize((600, 400), Image.Resampling.LANCZOS)
        assert score_section(ref, doubled, dbox, (0, 0, 600, 400)) > 0.98

    def test_rendered_case_scores_reference_as_render(self) -> None:
        """Real case 5 conversion; the reference itself stands in as the render."""
        result = _convert("5")
        sections = _layout_sections("5")
        ref = Image.open(DEBUG_DIR / "5/reference_1x.png").convert("RGB")
        root = fidelity_gate.root_frame("5")
        by_id = {s.node_id: s for s in sections}
        boxes: dict[str, Box] = {}
        for i, node in enumerate(result.section_node_ids):
            box = design_box(by_id[node], (root.x, root.y), ref.size)
            assert box is not None
            boxes[f"section_{i}"] = box
        boxes.pop("section_0")  # a marker that rendered no box is skipped, not dropped
        buf = io.BytesIO()
        ref.save(buf, format="PNG")
        scored = score_rendered_case("5", RenderedCase(buf.getvalue(), boxes, result))
        first = result.section_node_ids[0]
        assert scored.skipped == {first: "section_0: no render box"}
        assert set(scored.sections) == set(result.section_node_ids) - {first}
        assert all(s.score == 1.0 for s in scored.sections.values())
        assert scored.frame_width == 600 and scored.unmarked == {}

    @pytest.mark.parametrize("held_out", [True, False])
    def test_rendered_case_reads_held_out_from_manifest(
        self, held_out: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Case 5 copied with the manifest key set; a render with no boxes is enough."""
        case_dir = tmp_path / "5"
        case_dir.mkdir()
        shutil.copy(DEBUG_DIR / "5/reference_1x.png", case_dir)
        shutil.copy(DEBUG_DIR / "5/structure.json", case_dir)
        manifest = (DEBUG_DIR / "5/manifest.yaml").read_text()
        (case_dir / "manifest.yaml").write_text(
            f"held_out: true\n{manifest}" if held_out else manifest
        )
        monkeypatch.setattr(fidelity_gate, "DEBUG_DIR", tmp_path)
        monkeypatch.setattr(fidelity_gate, "REPO", tmp_path)  # `reference` is relative to it
        png = (case_dir / "reference_1x.png").read_bytes()

        scored = score_rendered_case("5", RenderedCase(png, {}, _convert("5")))

        assert scored.reference == "5/reference_1x.png"
        assert scored.held_out is held_out


# ── Root frame origin and width (CE-5 Q6/H1) ─────────────────────


def _edit_structure(path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    data: dict[str, Any] = json.loads(path.read_text())
    edit(data)
    path.write_text(json.dumps(data))


def _case5_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, left: int, up: int, width: int
) -> Path:
    """Case 5 in ``tmp_path`` with its root moved ``left``/``up`` px and set ``width`` wide.

    Sections keep their canvas position, so they sit at (left, up) inside the root. The
    reference gets the root's canvas: magenta around the committed pixels.
    """
    case_dir = tmp_path / "5"
    case_dir.mkdir()
    for name in ("structure.json", "manifest.yaml"):
        shutil.copy(DEBUG_DIR / "5" / name, case_dir)

    def move(data: dict[str, Any]) -> None:
        root = data["pages"][0]["children"][0]
        root.update(
            x=root["x"] - left, y=root["y"] - up, width=float(width), height=root["height"] + up
        )

    _edit_structure(case_dir / "structure.json", move)
    with Image.open(DEBUG_DIR / "5/reference_1x.png") as ref:
        canvas = Image.new("RGB", (width, ref.height + up), "magenta")
        canvas.paste(ref.convert("RGB"), (left, up))
    canvas.save(case_dir / "reference_1x.png")
    monkeypatch.setattr(fidelity_gate, "DEBUG_DIR", tmp_path)
    monkeypatch.setattr(fidelity_gate, "REPO", tmp_path)  # `reference` is relative to it
    return case_dir


def _render_of(case_dir: Path, result: ConversionResult, boxes: dict[str, Box]) -> RenderedCase:
    """The case's reference standing in as the render; ``boxes`` is keyed by node id."""
    return RenderedCase(
        (case_dir / "reference_1x.png").read_bytes(),
        {f"section_{i}": boxes[node] for i, node in enumerate(result.section_node_ids)},
        result,
    )


class TestRootFrameGeometry:
    @pytest.mark.parametrize(
        ("left", "up", "width"),
        [
            pytest.param(0, 100, 600, id="content-below-root-top"),
            pytest.param(40, 100, 640, id="content-right-of-and-below-root"),
            pytest.param(100, 0, 800, id="F6-wide-canvas"),
        ],
    )
    def test_boxes_measured_from_root(
        self, left: int, up: int, width: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        case_dir = _case5_copy(tmp_path, monkeypatch, left=left, up=up, width=width)
        expected = {
            n: (s.design_box[0] + left, s.design_box[1] + up, *s.design_box[2:])
            for n, s in load_baseline().cases["5"].sections.items()
        }

        scored = score_rendered_case("5", _render_of(case_dir, _convert("5"), expected))

        assert {n: s.design_box for n, s in scored.sections.items()} == expected
        assert {s.score for s in scored.sections.values()} == {1.0}
        assert scored.frame_width == width
        if left == 100:  # F6: every full-width section at x=100, 600 wide
            assert (100, 600) in {(b[0], b[2]) for b in expected.values()}
            assert min(b[0] for b in expected.values()) == 100
            assert max(b[0] + b[2] for b in expected.values()) == 700

    def test_undetected_top_section_moves_no_other_box(self) -> None:
        """H1: the origin must not depend on which sections the converter detects."""
        result = _convert("5")
        assert result.layout is not None
        committed = {n: s.design_box for n, s in load_baseline().cases["5"].sections.items()}
        top = min(committed, key=lambda n: committed[n][1])
        fewer = replace(
            result,
            section_node_ids=tuple(n for n in result.section_node_ids if n != top),
            layout=replace(
                result.layout, sections=[s for s in result.layout.sections if s.node_id != top]
            ),
        )

        scored = score_rendered_case("5", _render_of(DEBUG_DIR / "5", fewer, committed))

        assert {n: s.design_box for n, s in scored.sections.items()} == {
            n: b for n, b in committed.items() if n != top
        }
        assert {s.score for s in scored.sections.values()} == {1.0}

    def test_reference_at_section_width_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        case_dir = _case5_copy(tmp_path, monkeypatch, left=100, up=0, width=800)
        shutil.copy(DEBUG_DIR / "5/reference_1x.png", case_dir)
        png = (case_dir / "reference_1x.png").read_bytes()
        with pytest.raises(GateError, match=r"reference_1x\.png is 600px wide, frame is 800px"):
            score_rendered_case("5", RenderedCase(png, {}, _convert("5")))

    def test_score_cases_renders_at_root_width(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        case_dir = _case5_copy(tmp_path, monkeypatch, left=100, up=0, width=800)
        widths: list[int] = []

        async def fake_render(case: str, result: ConversionResult, width: int) -> RenderedCase:
            widths.append(width)
            return RenderedCase((case_dir / "reference_1x.png").read_bytes(), {}, result)

        def fake_convert(path: Path) -> ConversionResult:
            return _convert("5")

        monkeypatch.setattr(fidelity_gate, "render_case_sections", fake_render)
        monkeypatch.setattr(fidelity_gate, "run_case_conversion", fake_convert)
        _convert("5")

        run = score_cases(["5"])

        assert widths == [800]
        assert run.cases["5"].frame_width == 800


# ── Sections against the root frame's edges (CE-5 Q10) ───────────

# Case 5 sections: first, a full-width one in the middle, last (ends on the root's bottom).
_TOP, _MID, _LAST = "2833:1624", "2833:1655", "2833:1738"


def _committed_boxes(case: str) -> dict[str, Box]:
    return {n: s.design_box for n, s in load_baseline().cases[case].sections.items()}


def _case5_moved(node_id: str, dx: float, dy: float) -> ConversionResult:
    """The real case 5 conversion with one section's design position shifted."""
    result = _convert("5")
    assert result.layout is not None
    sections: list[EmailSection] = []
    for s in result.layout.sections:
        if s.node_id == node_id:
            assert s.x_position is not None and s.y_position is not None
            s = replace(s, x_position=s.x_position + dx, y_position=s.y_position + dy)
        sections.append(s)
    return replace(result, layout=replace(result.layout, sections=sections))


class TestSectionOutsideRoot:
    """A clipped design crop against a whole render crop scores a perfect render low."""

    @staticmethod
    def _assert_refused(rendered: RenderedCase, node_id: str) -> None:
        with pytest.raises(GateError) as exc:
            score_rendered_case("5", rendered)
        message = str(exc.value)
        assert "case 5" in message
        assert node_id in message
        assert "outside the root frame" in message

    @pytest.mark.parametrize(
        ("node_id", "dx", "dy"),
        [
            pytest.param(_MID, -2, 0, id="left-2px"),
            pytest.param(_TOP, 0, -2, id="top-2px"),
            pytest.param(_MID, 2, 0, id="right-2px"),
            pytest.param(_LAST, 0, 2, id="bottom-2px"),
            pytest.param(_LAST, 0, 88, id="bottom-half-out"),
            pytest.param(_LAST, 0, 172, id="bottom-4px-left-inside"),  # under the 8px crop minimum
        ],
    )
    def test_partly_outside_refused(self, node_id: str, dx: int, dy: int) -> None:
        result = _case5_moved(node_id, dx, dy)
        self._assert_refused(_render_of(DEBUG_DIR / "5", result, _committed_boxes("5")), node_id)

    @pytest.mark.parametrize("rbox", [None, (0, 0, 0, 0)], ids=["no-box", "empty-box"])
    def test_partly_outside_refused_without_render_box(self, rbox: Box | None) -> None:
        result = _case5_moved(_LAST, 0, 88)
        rendered = _render_of(DEBUG_DIR / "5", result, _committed_boxes("5"))
        marker = f"section_{result.section_node_ids.index(_LAST)}"
        del rendered.boxes[marker]
        if rbox is not None:
            rendered.boxes[marker] = rbox
        self._assert_refused(rendered, _LAST)

    @pytest.mark.parametrize(
        ("node_id", "dx", "dy"),
        [
            pytest.param(_MID, -1, 0, id="left"),
            pytest.param(_TOP, 0, -1, id="top"),
            pytest.param(_MID, 1, 0, id="right"),
            pytest.param(_LAST, 0, 1, id="bottom"),
        ],
    )
    def test_one_px_out_is_rounding(self, node_id: str, dx: int, dy: int) -> None:
        result = _case5_moved(node_id, dx, dy)
        committed = _committed_boxes("5")
        scored = score_rendered_case("5", _render_of(DEBUG_DIR / "5", result, committed))
        assert set(scored.sections) == set(committed) and scored.skipped == {}

    @pytest.mark.parametrize(
        ("node_id", "dx", "dy", "crop"),
        [
            pytest.param(_MID, -700, 0, "0x71", id="left"),
            pytest.param(_TOP, 0, -900, "600x0", id="above"),
            pytest.param(_MID, 700, 0, "0x71", id="right"),
            pytest.param(_MID, 600, 0, "0x71", id="right-touching-edge"),
            pytest.param(_LAST, 0, 300, "600x0", id="below"),
        ],
    )
    def test_wholly_outside_skipped(self, node_id: str, dx: int, dy: int, crop: str) -> None:
        result = _case5_moved(node_id, dx, dy)
        committed = _committed_boxes("5")
        scored = score_rendered_case("5", _render_of(DEBUG_DIR / "5", result, committed))
        marker = f"section_{result.section_node_ids.index(node_id)}"
        assert scored.skipped == {node_id: f"{marker}: design crop {crop} < 8px"}
        assert set(scored.sections) == set(committed) - {node_id}
        assert {s.score for s in scored.sections.values()} == {1.0}

    @pytest.mark.parametrize("case", CASES)
    def test_committed_cases_still_score(self, case: str) -> None:
        committed = _committed_boxes(case)
        scored = score_rendered_case(case, _render_of(DEBUG_DIR / case, _convert(case), committed))
        assert {n: s.design_box for n, s in scored.sections.items()} == committed
        assert {s.score for s in scored.sections.values()} == {1.0}
        assert scored.skipped == load_baseline().cases[case].skipped


def _drop_key(key: str) -> Callable[[dict[str, Any]], None]:
    def edit(data: dict[str, Any]) -> None:
        data["pages"][0]["children"][0][key] = None

    return edit


def _no_pages(data: dict[str, Any]) -> None:
    data["pages"] = []


def _two_pages(data: dict[str, Any]) -> None:
    data["pages"] *= 2


def _no_root(data: dict[str, Any]) -> None:
    data["pages"][0]["children"] = []


def _two_roots(data: dict[str, Any]) -> None:
    data["pages"][0]["children"] *= 2


class TestRootFrame:
    @staticmethod
    def _copy(
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        edit: Callable[[dict[str, Any]], None] | None,
    ) -> None:
        case_dir = tmp_path / "ce5case"
        case_dir.mkdir()
        if edit is not None:
            shutil.copy(DEBUG_DIR / "5/structure.json", case_dir)
            _edit_structure(case_dir / "structure.json", edit)
        monkeypatch.setattr(fidelity_gate, "DEBUG_DIR", tmp_path)

    @pytest.mark.parametrize(
        "edit",
        [
            pytest.param(None, id="no-structure-json"),
            pytest.param(_no_pages, id="no-pages"),
            pytest.param(_two_pages, id="two-pages"),
            pytest.param(_no_root, id="no-root"),
            pytest.param(_two_roots, id="two-roots"),
            pytest.param(_drop_key("x"), id="no-x"),
            pytest.param(_drop_key("y"), id="no-y"),
            pytest.param(_drop_key("width"), id="no-width"),
        ],
    )
    def test_bad_structure_refused(
        self,
        edit: Callable[[dict[str, Any]], None] | None,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._copy(tmp_path, monkeypatch, edit)
        with pytest.raises(GateError, match="case ce5case"):
            fidelity_gate.root_frame("ce5case")

    def test_width_rounded_and_zero_position_kept(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def at_zero(data: dict[str, Any]) -> None:
            data["pages"][0]["children"][0].update(x=0, y=0, width=599.6)

        self._copy(tmp_path, monkeypatch, at_zero)
        assert fidelity_gate.root_frame("ce5case") == fidelity_gate.RootFrame(0.0, 0.0, 600)

    def test_position_not_rounded(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        def fractional(data: dict[str, Any]) -> None:
            data["pages"][0]["children"][0].update(x=-12.25, y=7.75)

        self._copy(tmp_path, monkeypatch, fractional)
        assert fidelity_gate.root_frame("ce5case") == fidelity_gate.RootFrame(-12.25, 7.75, 600)

    @pytest.mark.parametrize("case", CASES)
    def test_committed_boxes_do_not_move(self, case: str) -> None:
        baseline = load_baseline().cases[case]
        root = fidelity_gate.root_frame(case)
        assert root.width == baseline.frame_width
        by_id = {s.node_id: s for s in _layout_sections(case)}
        with Image.open(REPO / baseline.reference) as ref:
            size = ref.size
        assert baseline.sections
        assert {n: design_box(by_id[n], (root.x, root.y), size) for n in baseline.sections} == {
            n: s.design_box for n, s in baseline.sections.items()
        }


# ── compare (Task 7 a) ───────────────────────────────────────────


def _case(**scores: float) -> CaseBaseline:
    return CaseBaseline(
        design="d",
        frame_width=600,
        reference="r.png",
        sections={
            n: SectionBaseline(marker=f"section_{i}", score=v, design_box=(0, 0, 1, 1))
            for i, (n, v) in enumerate(scores.items())
        },
    )


def _held_out_case(**scores: float) -> CaseBaseline:
    return CaseBaseline.model_validate({**_case(**scores).model_dump(), "held_out": True})


def _baseline(**scores: float) -> FidelityBaseline:
    return FidelityBaseline(margin=0.005, environment=_ENV, cases={"5": _case(**scores)})


def _run(**scores: float) -> ScoreRun:
    return ScoreRun(environment=_ENV, commit="abc", cases={"5": _case(**scores)})


class TestCompare:
    def test_drop_beyond_margin_fails(self) -> None:
        report = compare(_baseline(a=0.9), _run(a=0.8949))
        assert report.failed and report.rows[0].status == "drop"

    def test_drop_equal_to_margin_passes(self) -> None:
        report = compare(_baseline(a=0.9), _run(a=0.895))
        assert not report.failed and report.rows[0].status == "pass"

    def test_lost_section_fails(self) -> None:
        report = compare(_baseline(a=0.9, b=0.9), _run(a=0.9))
        assert report.failed
        assert [(r.node_id, r.status) for r in report.failures] == [("b", "lost")]

    def test_new_section_fails(self) -> None:
        report = compare(_baseline(a=0.9), _run(a=0.9, b=0.5))
        assert [(r.node_id, r.status) for r in report.failures] == [("b", "new")]

    def test_improvement_passes_and_is_reported(self) -> None:
        report = compare(_baseline(a=0.8), _run(a=0.9))
        assert not report.failed and report.rows[0].status == "improved"
        assert "improved" in report.format() and "PASS" in report.format()

    def test_case_missing_from_run_loses_every_section(self) -> None:
        run = ScoreRun(environment=_ENV, commit="abc", cases={})
        report = compare(_baseline(a=0.9, b=0.9), run)
        assert {r.status for r in report.rows} == {"lost"}


class TestCompareHeldOut:
    """CE-5 (#423): held-out sections are flagged and gated like tuned ones."""

    @staticmethod
    def _report(base: dict[str, CaseBaseline], now: dict[str, CaseBaseline]) -> GateReport:
        return compare(
            FidelityBaseline(margin=0.005, environment=_ENV, cases=base),
            ScoreRun(environment=_ENV, commit="abc", cases=now),
        )

    def test_held_out_drop_fails(self) -> None:
        report = self._report(
            {"5": _case(a=0.9), "11": _held_out_case(b=0.9)},
            {"5": _case(a=0.9), "11": _held_out_case(b=0.8)},
        )
        assert report.failed
        assert [(r.node_id, r.status, r.held_out) for r in report.rows] == [
            ("a", "pass", False),
            ("b", "drop", True),
        ]

    def test_flag_comes_from_the_baseline_case(self) -> None:
        report = self._report(
            {"11": _held_out_case(a=0.9), "12": _case(b=0.9)},
            {"11": _case(a=0.9), "12": _held_out_case(b=0.9)},
        )
        assert [(r.node_id, r.held_out) for r in report.rows] == [("a", True), ("b", False)]

    def test_unbaselined_case_takes_the_run_flag(self) -> None:
        report = self._report({}, {"11": _held_out_case(a=0.9), "12": _case(b=0.9)})
        assert [(r.status, r.held_out) for r in report.rows] == [("new", True), ("new", False)]

    def test_lost_and_new_sections_of_a_held_out_case_are_flagged(self) -> None:
        report = self._report({"11": _held_out_case(a=0.9)}, {"11": _held_out_case(b=0.9)})
        assert [(r.status, r.held_out) for r in report.rows] == [("lost", True), ("new", True)]

    def test_held_out_case_missing_from_run_is_flagged(self) -> None:
        report = self._report({"11": _held_out_case(a=0.9)}, {})
        assert [(r.status, r.held_out) for r in report.rows] == [("lost", True)]


# ── Report format: held-out block (CE-5 Task 4) ──────────────────

_HELD_OUT_HEADER = "-- held-out cases --"


def _row(case: str, node: str, *, held_out: bool, drop: bool = False) -> SectionRow:
    return SectionRow(
        case=case,
        node_id=node,
        marker="section_0",
        baseline=0.9,
        now=0.8 if drop else 0.9,
        status="drop" if drop else "pass",
        held_out=held_out,
    )


def _line(lines: list[str], text: str) -> int:
    """Index of the only line containing ``text``."""
    found = [i for i, line in enumerate(lines) if text in line]
    assert len(found) == 1, f"{text!r} on {len(found)} lines: {lines}"
    return found[0]


class TestFormatHeldOut:
    """CE-5 (#423): held-out rows print in their own block with their own verdict."""

    @staticmethod
    def _lines(*, tuned_drop: bool, held_out_drop: bool, verdict: bool = True) -> list[str]:
        # The held-out case sits between two tuned ones, so row order alone
        # cannot satisfy the grouping assertions.
        rows = [
            _row("5", "t:1", held_out=False, drop=tuned_drop),
            _row("6", "h:1", held_out=True, drop=held_out_drop),
            _row("6", "h:2", held_out=True, drop=held_out_drop),
            _row("6", "h:3", held_out=True),
            _row("7", "t:2", held_out=False),
        ]
        return GateReport(margin=0.005, rows=rows).format(verdict=verdict).splitlines()

    @staticmethod
    def _verdicts(lines: list[str]) -> tuple[str, str]:
        tuned = [line for line in lines if line.startswith("tuned: ")]
        held_out = [line for line in lines if line.startswith("held-out: ")]
        assert len(tuned) == len(held_out) == 1, lines
        return tuned[0], held_out[0]

    def test_block_order(self) -> None:
        lines = self._lines(tuned_drop=False, held_out_drop=False)
        header = lines.index(_HELD_OUT_HEADER)
        assert max(_line(lines, n) for n in ("t:1", "t:2")) < header
        held_out = [_line(lines, n) for n in ("h:1", "h:2", "h:3")]
        assert header < held_out[0] < held_out[1] < held_out[2]
        tuned_verdict, held_out_verdict = self._verdicts(lines)
        assert held_out[2] < lines.index(tuned_verdict) < lines.index(held_out_verdict)
        assert lines.index(held_out_verdict) < _line(lines, "margin 0.005")

    def test_both_pass(self) -> None:
        lines = self._lines(tuned_drop=False, held_out_drop=False)
        tuned, held_out = self._verdicts(lines)
        assert tuned.startswith("tuned: PASS") and held_out.startswith("held-out: PASS")
        assert "margin 0.005  ->  PASS" in lines

    def test_only_tuned_fails(self) -> None:
        lines = self._lines(tuned_drop=True, held_out_drop=False)
        tuned, held_out = self._verdicts(lines)
        assert tuned == "tuned: FAIL (1)" and held_out.startswith("held-out: PASS")
        assert "margin 0.005  ->  FAIL (1 sections)" in lines

    def test_only_held_out_fails(self) -> None:
        lines = self._lines(tuned_drop=False, held_out_drop=True)
        tuned, held_out = self._verdicts(lines)
        assert tuned.startswith("tuned: PASS") and held_out == "held-out: FAIL (2)"
        assert "margin 0.005  ->  FAIL (2 sections)" in lines

    def test_both_fail(self) -> None:
        lines = self._lines(tuned_drop=True, held_out_drop=True)
        assert self._verdicts(lines) == ("tuned: FAIL (1)", "held-out: FAIL (2)")
        assert "margin 0.005  ->  FAIL (3 sections)" in lines

    def test_without_verdict_keeps_block_and_drops_verdict_lines(self) -> None:
        lines = self._lines(tuned_drop=True, held_out_drop=True, verdict=False)
        header = lines.index(_HELD_OUT_HEADER)
        assert _line(lines, "t:2") < header < _line(lines, "h:1")
        assert not [line for line in lines if line.startswith(("tuned:", "held-out:", "margin"))]

    def test_no_held_out_rows_no_header(self) -> None:
        text = compare(_baseline(a=0.9), _run(a=0.8)).format()
        assert _HELD_OUT_HEADER not in text
        assert "margin 0.005  ->  FAIL (1 sections)" in text.splitlines()

    @pytest.mark.parametrize(
        ("held_out", "expected"),
        [
            (False, ["tuned: FAIL (2)", "held-out: PASS (0)"]),
            (True, ["tuned: PASS (0)", "held-out: FAIL (2)"]),
        ],
    )
    def test_lost_and_new_rows_count_as_failures(self, held_out: bool, expected: list[str]) -> None:
        """L4: a re-keyed section (one lost, one new) fails its own group's verdict."""
        rekeyed, steady = ("11", "5") if held_out else ("5", "11")
        base = {"5": _case(a=0.9), "11": _held_out_case(h=0.9)}
        now = {
            steady: base[steady],
            rekeyed: (_held_out_case if held_out else _case)(z=0.9),
        }
        report = TestCompareHeldOut._report(base, now)
        assert sorted(r.status for r in report.failures) == ["lost", "new"]

        lines = report.format().splitlines()

        assert [ln for ln in lines if ln.startswith(("tuned:", "held-out:"))] == expected
        assert "margin 0.005  ->  FAIL (2 sections)" in lines

    @pytest.mark.parametrize("drop", [False, True])
    def test_only_held_out_rows_print_no_tuned_verdict(self, drop: bool) -> None:
        """L5: a group with no rows gets no verdict line."""
        rows = [_row("11", "h:1", held_out=True, drop=drop)]
        lines = GateReport(margin=0.005, rows=rows).format().splitlines()
        assert not [ln for ln in lines if ln.startswith("tuned:")]
        verdict = "FAIL (1)" if drop else "PASS (0)"
        assert [ln for ln in lines if ln.startswith("held-out:")] == [f"held-out: {verdict}"]


# L3: without held-out rows the report text is exactly what it was before CE-5.
_PLAIN_FAIL = """\
case  node       marker        base    now   delta  status
   5  a:1        section_0   0.9000 0.9000 +0.0000  pass
   5  b:1        section_1   0.9000 0.8000 -0.1000  drop
   6  c:1        section_0   0.8000 0.9000 +0.1000  improved
   6  d:1        section_1   0.9000      -       -  lost  gone
reframe  2833:14910 section_10       - 0.5000       -  new"""
_PLAIN_PASS = """\
case  node       marker        base    now   delta  status
   5  a:1        section_0   0.9000 0.9000 +0.0000  pass"""


class TestFormatWithoutHeldOut:
    _PASS = SectionRow("5", "a:1", "section_0", 0.9, 0.9, "pass")
    _FAIL_ROWS = (
        _PASS,
        SectionRow("5", "b:1", "section_1", 0.9, 0.8, "drop"),
        SectionRow("6", "c:1", "section_0", 0.8, 0.9, "improved"),
        SectionRow("6", "d:1", "section_1", 0.9, None, "lost", "gone"),
        SectionRow("reframe", "2833:14910", "section_10", None, 0.5, "new"),
    )

    def test_failing_report_text(self) -> None:
        report = GateReport(margin=0.005, rows=list(self._FAIL_ROWS))
        assert report.format() == f"{_PLAIN_FAIL}\nmargin 0.005  ->  FAIL (3 sections)"
        assert report.format(verdict=False) == _PLAIN_FAIL

    def test_passing_report_text(self) -> None:
        report = GateReport(margin=0.005, rows=[self._PASS])
        assert report.format() == f"{_PLAIN_PASS}\nmargin 0.005  ->  PASS"
        assert report.format(verdict=False) == _PLAIN_PASS


# ── Baseline schema and committed fixtures (Task 7 d, e, f) ──────


class TestBaselineSchema:
    def test_round_trip(self) -> None:
        b = _baseline(a=0.9).model_copy(
            update={"stamps": [Stamp(date="2026-09-30", commit="abc", reason="r", cases=["5"])]}
        )
        assert FidelityBaseline.model_validate_json(b.model_dump_json()) == b

    def test_stamp_requires_reason(self) -> None:
        with pytest.raises(ValidationError):
            Stamp.model_validate({"date": "d", "commit": "c", "cases": []})
        with pytest.raises(ValidationError):
            Stamp(date="d", commit="c", reason="", cases=[])

    def test_case_without_held_out_key_loads_as_tuned(self) -> None:
        data = json.loads(_baseline(a=0.9).model_dump_json())
        data["cases"]["5"].pop("held_out", None)  # a baseline stamped before CE-5
        loaded = FidelityBaseline.model_validate_json(json.dumps(data))
        assert loaded.cases["5"].held_out is False

    def test_unknown_field_rejected(self) -> None:
        data = _baseline(a=0.9).model_dump()
        data["extra"] = 1
        with pytest.raises(ValidationError):
            FidelityBaseline.model_validate(data)


def _tracked(paths: list[str]) -> set[str]:
    out = subprocess.run(  # noqa: S603
        ["git", "ls-files", "--", *paths],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
        cwd=REPO,
    ).stdout
    return set(out.split())


class TestCommittedFixtures:
    def test_baseline_covers_every_case(self) -> None:
        baseline = load_baseline()
        assert set(baseline.cases) == set(gated_cases())
        assert set(CASES) <= set(baseline.cases)
        assert baseline.margin > 0
        assert baseline.stamps, "baseline has no stamp history"

    def test_held_out_matches_case_manifest(self) -> None:
        cases = load_baseline().cases
        assert {c: b.held_out for c, b in cases.items()} == {
            c: load_case_manifest(DEBUG_DIR / c).held_out for c in cases
        }

    @pytest.mark.parametrize("case", CASES)
    def test_inputs_and_reference_committed(self, case: str) -> None:
        baseline = load_baseline().cases[case]
        tracked = _tracked([f"data/debug/{case}"])
        for name in ("structure.json", "tokens.json", "reference_1x.png"):
            assert f"data/debug/{case}/{name}" in tracked, f"case {case}: {name} not committed"
        assert baseline.reference == f"data/debug/{case}/reference_1x.png"
        with Image.open(REPO / baseline.reference) as ref:
            assert ref.width == baseline.frame_width == fidelity_gate.root_frame(case).width

    @pytest.mark.parametrize("case", CASES)
    def test_every_referenced_asset_committed(self, case: str) -> None:
        nodes = {m.group(1).replace(":", "_") for m in _ASSET_SRC_RE.finditer(_convert(case).html)}
        tracked = _tracked([f"data/debug/{case}/assets"])
        missing = sorted(n for n in nodes if f"data/debug/{case}/assets/{n}.png" not in tracked)
        assert not missing, f"case {case}: assets referenced but not committed: {missing}"


# ── Re-stamp guards (Task 9) ─────────────────────────────────────


class TestRestamp:
    def test_blank_reason_refused(self) -> None:
        with pytest.raises(GateError, match="reason"):
            restamp("  ")

    def test_outside_pinned_env_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("FIDELITY_GATE_ENV", raising=False)
        with pytest.raises(GateError, match="make fidelity-restamp"):
            restamp("reason")

    def test_from_scores_file_appends_stamp(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FIDELITY_GATE_ENV", "pinned")
        monkeypatch.setenv("FIDELITY_COMMIT", "feed123")
        path = tmp_path / "baseline.json"
        path.write_text(_baseline(a=0.9).model_dump_json())
        scores = tmp_path / "scores.json"
        scores.write_text(_run(a=0.95).model_dump_json())

        new, report = restamp("CI stamp", from_path=scores, path=path)

        assert report.rows[0].status == "improved"
        saved = FidelityBaseline.model_validate_json(path.read_text())
        assert saved == new
        assert saved.cases["5"].sections["a"].score == 0.95
        assert [(s.commit, s.reason, s.cases) for s in saved.stamps] == [
            ("feed123", "CI stamp", ["5"])
        ]

    def test_from_scores_file_other_image_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FIDELITY_GATE_ENV", "pinned")
        path = tmp_path / "baseline.json"
        path.write_text(_baseline(a=0.9).model_dump_json())
        other = _run(a=0.9).model_copy(
            update={"environment": Environment(image="x", playwright="1")}
        )
        scores = tmp_path / "scores.json"
        scores.write_text(other.model_dump_json())
        with pytest.raises(GateError, match="scored in x"):
            restamp("r", from_path=scores, path=path)


# ── The gate (pinned image only, Task 10) ────────────────────────


_pinned_image_only = pytest.mark.skipif(
    os.environ.get("FIDELITY_GATE_ENV") != "pinned",
    reason="fidelity gate renders only in the pinned Playwright image: run make fidelity-gate",
)


@pytest.mark.fidelity_gate
@_pinned_image_only
def test_fidelity_gate_holds_baseline() -> None:
    report = check()
    print(report.format())  # noqa: T201
    assert not report.failed, report.format()


@pytest.mark.fidelity_gate
@_pinned_image_only
@pytest.mark.parametrize("case", gated_cases())
def test_render_has_no_sideways_scroll(case: str) -> None:
    # A full-page render is as wide as the page's scroll width.
    with Image.open(io.BytesIO(render_case(case).png)) as png:
        assert png.width == root_frame(case).width
