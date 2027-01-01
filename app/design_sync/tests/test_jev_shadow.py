"""Jev shadow pass: mappings, resolver, client parsing, flag gate, errors, agreement (plan T8).

Jev is always mocked with ``httpx.MockTransport``; canned bodies follow the
documented response shape ``{model, answers, usage}`` (docs.typesafe.ai/api.md,
read 2026-09-28). Real fixtures only: the seven ``data/debug`` cases.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import functools
import hashlib
import importlib.util
import inspect
import json
import re
import sys
import textwrap
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from pydantic import SecretStr

from app.core.config import get_settings
from app.design_sync import component_matcher
from app.design_sync.figma.layout_analyzer import EmailSection, EmailSectionType, TextBlock
from app.design_sync.jev_shadow import shadow as shadow_mod
from app.design_sync.jev_shadow.client import JevClient, JevError
from app.design_sync.jev_shadow.questions import (
    EMPTY_SLOT_RULE,
    NONE_OPTION,
    SECTION_DEFINITION,
    SECTION_TYPE_OPTIONS,
    SLUG_DESCRIPTIONS,
    SURFACE_ROLE_OPTIONS,
    TEXT_ROLE_OPTIONS,
    resolve_slots,
)
from app.design_sync.jev_shadow.shadow import (
    BOUNDARY_PAIR,
    BOUNDARY_SPLIT,
    O4_SURFACE,
    O4_TEXT,
    RolePlan,
    SectionPlan,
    ShadowRecord,
    fill_sources,
    index_nodes,
    plan_boundaries,
    plan_o4,
    plan_section,
    run_boundary_shadow,
    run_jev_shadow,
    run_o4_shadow,
)
from app.design_sync.protocol import StyleRun
from app.design_sync.tests.jev_shadow_capture import CapturedCase, capture_case
from app.design_sync.tests.ladder_harness import load_target_sections

Handler = Callable[[httpx.Request], httpx.Response]


# ── Fixtures ─────────────────────────────────────────────────────


_ALL_CASES = ("5", "6", "7", "8", "9", "10", "reframe")


@pytest.fixture(scope="module")
def cases() -> dict[str, CapturedCase]:
    return {c: capture_case(c) for c in _ALL_CASES}


@pytest.fixture
def shadow_on(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    ds = get_settings().design_sync
    monkeypatch.setattr(ds, "jev_shadow_enabled", True)
    monkeypatch.setattr(ds, "jev_api_key", SecretStr("test-key"))
    out = tmp_path / "jev_shadow.jsonl"
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", out)
    yield out


def _client(handler: Handler) -> JevClient:
    return JevClient(
        "test-key", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


def _body(answers: dict[str, Any]) -> dict[str, Any]:
    return {
        "model": "jev-1.13.0",
        "answers": answers,
        "usage": {"input_tokens": 318, "output_tokens": 34},
    }


def _choice(choice: str, options: list[str], confidence: float = 0.81) -> dict[str, Any]:
    rest = (1.0 - confidence) / max(len(options) - 1, 1)
    probs = {o: (confidence if o == choice else rest) for o in options}
    return {"type": "choice", "choice": choice, "probabilities": probs, "confidence": confidence}


def _default_answers(questions: dict[str, Any]) -> dict[str, Any]:
    """A valid answer per question: first option for Choice, 0.2 for Noul."""
    out: dict[str, Any] = {}
    for qid, q in questions.items():
        if q["type"] == "noul":
            out[qid] = {"type": "noul", "noul": 0.2}
        else:
            options = list(q["criteria"])
            out[qid] = _choice(options[0], options)
    return out


def _plans(case: CapturedCase) -> dict[str, SectionPlan]:
    """Section plans keyed by the state's position string (unique per section)."""
    nodes = index_nodes(case.structure)
    total = len(case.matches)
    out: dict[str, SectionPlan] = {}
    for i, m in enumerate(case.matches):
        plan = plan_section(m, nodes[m.section.node_id], i, total)
        out[plan.section_state.state["section"]["position"]] = plan  # type: ignore[index]
    return out


def _is_o3_choice(qid: str) -> bool:
    return qid.startswith("o3_") and not qid.endswith("_empty")


def _position(request: httpx.Request) -> str:
    return str(json.loads(request.content)["state"]["section"]["position"])


# ── Mappings + resolver ──────────────────────────────────────────


def _dict_literal(fn: Callable[..., Any], *, values: bool = False) -> set[str]:
    """String keys (or values) of the first dict literal assigned in ``fn``."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    for node in ast.walk(tree):
        if isinstance(node, (ast.AnnAssign, ast.Assign)) and isinstance(node.value, ast.Dict):
            items = node.value.values if values else node.value.keys
            return {
                i.value for i in items if isinstance(i, ast.Constant) and isinstance(i.value, str)
            }
    raise AssertionError(f"no dict literal in {fn.__name__}")


def test_mapping_section_types_cover_enum() -> None:
    assert set(SECTION_TYPE_OPTIONS) == set(EmailSectionType)


def test_mapping_slugs_equal_builder_keys_plus_column_slugs() -> None:
    builder = _dict_literal(component_matcher._build_slot_fills)
    columns = _dict_literal(component_matcher._match_column_layout, values=True)
    assert len(builder) == 60
    assert columns == {"column-layout-2", "column-layout-3", "column-layout-4"}
    assert set(SLUG_DESCRIPTIONS) == builder | columns


def test_resolve_two_slots_prefer_same_node() -> None:
    answers = {
        "heading": {"n1": 0.9, "n2": 0.1},
        "body": {"n1": 0.6, "n2": 0.4},
    }
    assert resolve_slots(answers) == {"heading": "n1", "body": "n2"}


def test_resolve_exhausted_candidates() -> None:
    answers = {"a": {"n1": 0.95}, "b": {"n1": 0.7}, "c": {"n1": 0.8}}
    assert resolve_slots(answers) == {"a": "n1", "b": None, "c": None}


# ── Client ───────────────────────────────────────────────────────


async def test_client_parses_documented_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "jev-1.13.0"
        return httpx.Response(
            200,
            json=_body(
                {
                    "is_urgent": {"type": "noul", "noul": 0.95},
                    "department": {
                        "type": "choice",
                        "choice": "billing",
                        "probabilities": {"billing": 0.88, "technical": 0.12, "sales": 0.0},
                        "confidence": 0.81,
                    },
                }
            ),
            headers={"x-typesafe-request-id": "req_123"},
        )

    resp = await _client(handler).system_one({"text": "x"}, {})
    assert resp.request_id == "req_123"
    assert resp.usage.input_tokens == 318
    assert resp.answers["department"].type == "choice"


async def test_client_401_raises_jev_error() -> None:
    client = _client(lambda _r: httpx.Response(401, json={"error": "unauthorized"}))
    with pytest.raises(JevError) as exc:
        await client.system_one({}, {})
    assert exc.value.status == 401


async def test_client_malformed_body_raises_jev_error() -> None:
    client = _client(lambda _r: httpx.Response(200, json={"answers": {"q": {"type": "noul"}}}))
    with pytest.raises(JevError):
        await client.system_one({}, {})


# ── Flag gate ────────────────────────────────────────────────────


async def test_flag_off_makes_no_request(
    cases: dict[str, CapturedCase], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings().design_sync, "jev_shadow_enabled", False)
    monkeypatch.setattr(get_settings().design_sync, "jev_api_key", SecretStr("test-key"))

    def handler(_r: httpx.Request) -> httpx.Response:
        return httpx.Response(500)  # a request that is sent leaves an error record

    case = cases["6"]
    out = await run_jev_shadow(case.structure, case.matches, run_label="t", client=_client(handler))
    assert out == []
    out = await run_boundary_shadow(
        case.structure, case.bands, run_label="t", client=_client(handler)
    )
    assert out == []
    out = await run_o4_shadow(case.structure, case.matches, run_label="t", client=_client(handler))
    assert out == []


async def test_no_key_makes_no_request(
    cases: dict[str, CapturedCase], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings().design_sync, "jev_shadow_enabled", True)
    monkeypatch.setattr(get_settings().design_sync, "jev_api_key", SecretStr(""))

    def handler(_r: httpx.Request) -> httpx.Response:
        return httpx.Response(500)  # a request that is sent leaves an error record

    case = cases["6"]
    out = await run_jev_shadow(case.structure, case.matches, run_label="t", client=_client(handler))
    assert out == []
    out = await run_boundary_shadow(
        case.structure, case.bands, run_label="t", client=_client(handler)
    )
    assert out == []
    out = await run_o4_shadow(case.structure, case.matches, run_label="t", client=_client(handler))
    assert out == []


# ── Shadow pass ──────────────────────────────────────────────────


async def test_errors_are_recorded_and_other_sections_continue(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["6"]
    total = len(case.matches)

    def handler(request: httpx.Request) -> httpx.Response:
        position = _position(request)
        if position.startswith(f"section 1 of {total}"):
            return httpx.Response(529, json={"error": "overloaded"})
        if position.startswith(f"section 2 of {total}"):
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(
            200, json=_body(_default_answers(json.loads(request.content)["questions"]))
        )

    records = await run_jev_shadow(
        case.structure, case.matches, run_label="err", client=_client(handler)
    )
    by_section: dict[int, list[ShadowRecord]] = {}
    for r in records:
        by_section.setdefault(r.section_index, []).append(r)
    assert set(by_section) == {m.section_idx for m in case.matches}
    first, second = case.matches[0].section_idx, case.matches[1].section_idx
    assert all(r.error and "529" in r.error for r in by_section[first])
    assert all(r.error and "ReadTimeout" in r.error for r in by_section[second])
    assert all(r.jev_answer is None for r in by_section[first] + by_section[second])
    rest = [r for idx, rs in by_section.items() if idx not in (first, second) for r in rs]
    assert rest and all(r.error is None for r in rest)
    assert len(shadow_on.read_text().splitlines()) == len(records)


async def test_disagreement_on_r1_social_section(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["6"]
    target = next(m for m in case.matches if m.section.node_id == "2833:1475")
    assert target.section.section_type == EmailSectionType.SOCIAL

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        answers = _default_answers(body["questions"])
        if body["state"]["section"]["name"] == target.section.node_name:
            options = list(body["questions"]["o1_type"]["criteria"])
            answers["o1_type"] = _choice("footer", options, confidence=0.91)
        return httpx.Response(200, json=_body(answers))

    records = await run_jev_shadow(
        case.structure, [target], run_label="r1", client=_client(handler)
    )
    o1 = next(r for r in records if r.decision_point == "o1_type")
    assert o1.heuristic_answer == "social"
    assert o1.jev_answer == "footer"
    assert o1.jev_confidence == pytest.approx(0.91)
    assert o1.agree is False
    assert o1.probabilities is not None and o1.probabilities["footer"] == pytest.approx(0.91)
    assert o1.input_tokens == 318
    assert shadow_on.exists()


async def test_o3_container_fills_are_skipped_not_asked(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["5"]
    asked: set[str] = set()

    def handler(request: httpx.Request) -> httpx.Response:
        questions = json.loads(request.content)["questions"]
        asked.update(q for q in questions if q.startswith("o3_"))
        return httpx.Response(200, json=_body(_default_answers(questions)))

    records = await run_jev_shadow(
        case.structure, case.matches, run_label="o3", client=_client(handler)
    )
    # On case 5 the container fills that hold nested tables are the footer pair;
    # its ``col_N`` fills each hold one node and are asked. (The stacked link
    # list fills ``td`` with an ``attr`` slot since #598, which O3 never asks.)
    container = [
        r
        for r in records
        if r.decision_point == "o3_slot" and r.subject in {"footer_editorial", "footer_legal"}
    ]
    assert {r.subject for r in container} == {"footer_editorial", "footer_legal"}
    for r in container:
        assert r.skipped is True
        assert r.heuristic_answer in {"unmapped", "multi_node"}
        assert r.jev_answer is None
        assert not {f"o3_{r.subject}", f"o3_{r.subject}_empty"} & asked


async def test_o3_displaced_slot_carries_resolved_option_confidence(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    """Two slots top-rank the same node: the loser's confidence is its resolved option's."""
    case = cases["5"]
    asked, target = next(
        (choices, p)
        for p in _plans(case).values()
        if len(choices := [q for q in p.questions if _is_o3_choice(q)]) >= 2
    )
    winner, loser = asked[0], asked[1]
    shared, second = target.o3_candidates[:2]

    def handler(request: httpx.Request) -> httpx.Response:
        questions = json.loads(request.content)["questions"]
        answers = _default_answers(questions)
        options = list(questions[winner]["criteria"])
        answers[winner] = _choice(shared, options, confidence=0.9)
        answers[loser] = {
            "type": "choice",
            "choice": shared,
            "probabilities": dict.fromkeys(options, 0.0) | {shared: 0.8, second: 0.15},
            "confidence": 0.8,
        }
        answers[f"{winner}_empty"] = answers[f"{loser}_empty"] = {"type": "noul", "noul": 0.0}
        return httpx.Response(200, json=_body(answers))

    records = await run_jev_shadow(
        case.structure, [target.match], run_label="disp", client=_client(handler)
    )
    by_slot = {r.subject: r for r in records if r.decision_point == "o3_slot"}
    won, lost = by_slot[winner.removeprefix("o3_")], by_slot[loser.removeprefix("o3_")]
    assert won.jev_answer == target.section_state.ids[shared]
    assert won.jev_confidence == pytest.approx(0.9)
    assert lost.jev_answer == target.section_state.ids[second]
    assert lost.jev_confidence == pytest.approx(0.15)


async def test_all_agree_when_jev_echoes_heuristics(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["9"]
    plans = _plans(case)

    def handler(request: httpx.Request) -> httpx.Response:
        questions = json.loads(request.content)["questions"]
        plan = plans[_position(request)]
        section = plan.match.section
        answers = _default_answers(questions)
        answers["o1_type"] = _choice(
            section.section_type.value, list(questions["o1_type"]["criteria"])
        )
        answers["o1_template"] = _choice(
            plan.match.component_slug, list(questions["o1_template"]["criteria"])
        )
        for fid in plan.o2_candidates:
            icon = fid in {b.icon_node_id for b in section.buttons}
            short = plan.section_state.short_id(fid)
            answers[f"o2_{short}"] = {"type": "noul", "noul": 0.9 if icon else 0.1}
        for slot in plan.o3_slots:
            qid = f"o3_{slot.slot_id}"
            if qid in questions:
                short = plan.section_state.short_id(slot.sources[0])
                assert short is not None
                answers[qid] = _choice(short, list(questions[qid]["criteria"]))
        return httpx.Response(200, json=_body(answers))

    before = copy.deepcopy(case.matches)
    records = await run_jev_shadow(
        case.structure, case.matches, run_label="ok", client=_client(handler)
    )
    assert case.matches == before  # never mutates the shipped matches

    o1 = [r for r in records if r.decision_point == "o1_type"]
    assert len(o1) == len(case.matches)  # one per section, column layouts included
    assert sum(1 for r in records if r.decision_point == "o2_button_icon") == 2
    compared = [r for r in records if not r.skipped]
    assert compared and all(r.agree is True for r in compared)
    assert all(r.error is None for r in records)


async def test_section_exception_outside_request_does_not_stop_run(
    cases: dict[str, CapturedCase], shadow_on: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = cases["6"]
    failing = case.matches[0].section_idx
    real_plan = shadow_mod.plan_section

    def plan_or_raise(match: component_matcher.ComponentMatch, *args: Any) -> SectionPlan:
        if match.section_idx == failing:
            raise ValueError("boom")
        return real_plan(match, *args)

    monkeypatch.setattr(shadow_mod, "plan_section", plan_or_raise)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=_body(_default_answers(json.loads(request.content)["questions"]))
        )

    records = await run_jev_shadow(
        case.structure, case.matches, run_label="raise", client=_client(handler)
    )
    assert {r.section_index for r in records} == {m.section_idx for m in case.matches} - {failing}
    assert len(shadow_on.read_text().splitlines()) == len(records)


async def test_trace_write_failure_returns_records(
    cases: dict[str, CapturedCase], shadow_on: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = cases["9"]
    blocker = shadow_on.parent / "not_a_dir"
    blocker.write_text("")
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", blocker / "jev_shadow.jsonl")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=_body(_default_answers(json.loads(request.content)["questions"]))
        )

    records = await run_jev_shadow(
        case.structure, case.matches, run_label="disk", client=_client(handler)
    )
    assert records


def test_shadow_path_is_anchored_to_repo_root() -> None:
    repo = Path(__file__).resolve().parents[3]
    assert shadow_mod.SHADOW_PATH == repo / "traces" / "jev_shadow.jsonl"


def test_log_events_are_two_part() -> None:
    source = inspect.getsource(shadow_mod)
    events = re.findall(r'logger\.\w+\(\s*"([^"]+)"', source)
    assert events
    assert all(re.fullmatch(r"design_sync\.[a-z_]+", e) for e in events), events


# ── Report rule (scripts/jev_shadow_report.py) ───────────────────


def _report_script() -> Any:
    path = Path(__file__).resolve().parents[3] / "scripts" / "jev_shadow_report.py"
    spec = importlib.util.spec_from_file_location("jev_shadow_report", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rule_result_reports_insufficient_evidence_below_min_n() -> None:
    script = _report_script()
    assert script.rule_result(None, False, 5) == "insufficient evidence (n < 16)"
    assert script.rule_result(None, False, 92).startswith("don't wire it in (no threshold")
    assert script.rule_result("0.8", True, 92) == "don't wire it in (leave-one-design-out break)"
    assert script.rule_result("0.8", False, 92) == "wire in at t=0.8"


def test_boundary_pass_no_better_than_the_constant_is_no_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """30 parts, one of them two sections: "always one" meets the #413 rule on its own."""
    script = _report_script()
    trace = tmp_path / "jev_shadow.jsonl"
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", trace)
    ids = [f"1:{i}" for i in range(30)]
    labels = tmp_path / "labels.yaml"
    labels.write_text(
        json.dumps(
            {"5": {i: {BOUNDARY_SPLIT: {i: {"sections": 2 if i == "1:0" else 1}}} for i in ids}}
        )
    )

    def summarise(first_answer: str) -> str:
        # The heuristic over-splits part 1:1, so "one" is a fix there.
        rows = [
            _boundary_line(
                BOUNDARY_SPLIT,
                i,
                i,
                "more" if i == "1:1" else "one",
                first_answer if i == "1:0" else "one",
            )
            for i in ids
        ]
        trace.write_text("\n".join(rows) + "\n")
        assert script._summary(labels) == 0
        return capsys.readouterr().out

    assert "Rule result: no evidence to wire in (passes at t=0.5" in summarise("one")
    assert "Rule result: wire in at t=0.5." in summarise("more")


@pytest.mark.parametrize(
    ("break_case", "break_confidence", "expected"),
    [
        # As confident as the fixes: no threshold has fixes without the break.
        ("5", 0.95, "don't wire it in (no threshold meets"),
        # t=0.7 passes on all rows, but design 5 alone gives 0.5, which breaks on design 6.
        ("6", 0.6, "don't wire it in (leave-one-design-out break)"),
    ],
)
def test_boundary_summary_refuses_a_break(
    break_case: str,
    break_confidence: float,
    expected: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Two designs of 20 parts; Jev finds the two that hold 2 sections and breaks one other."""
    script = _report_script()
    fixes = {("5", "1:0"), ("5", "1:1")}
    broken = (break_case, "1:2")
    ids = [f"1:{i}" for i in range(20)]
    labels: dict[str, Any] = {}
    lines: list[str] = []
    for case in ("5", "6"):
        for i in ids:
            key = (case, i)
            sections = 2 if key in fixes else 1
            labels.setdefault(case, {})[i] = {BOUNDARY_SPLIT: {i: {"sections": sections}}}
            jev = "more" if key in fixes or key == broken else "one"
            confidence = break_confidence if key == broken else 0.95
            lines.append(
                _boundary_line(BOUNDARY_SPLIT, i, i, "one", jev, case=case, confidence=confidence)
            )
    trace = tmp_path / "jev_shadow.jsonl"
    trace.write_text("\n".join(lines) + "\n")
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", trace)
    path = tmp_path / "labels.yaml"
    path.write_text(json.dumps(labels))
    assert script._summary(path) == 0
    assert f"Rule result: {expected}" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("groups", "expected"),
    [
        # Wilson >= 0.80: a fix and no break, but 19 of 20 right gives a bound of 0.764.
        (
            [("5", 1, 2, "more", 0.95), ("5", 1, 2, "one", 0.95), ("5", 18, 1, "one", 0.95)],
            "don't wire it in (no threshold meets",
        ),
        # fixes >= 1: all right, but Jev only repeats the heuristic.
        ([("5", 20, 1, "one", 0.95)], "don't wire it in (no threshold meets"),
        # fixes >= 1 in the held-out pick: design 6 has no fix, so it picks no threshold.
        # A pick of 0.5 there would meet the break on design 5.
        (
            [
                ("5", 1, 2, "more", 0.9),
                ("5", 1, 1, "more", 0.6),
                ("5", 18, 1, "one", 0.9),
                ("6", 20, 1, "one", 0.9),
            ],
            "no evidence to wire in (passes at t=0.7,",
        ),
    ],
    ids=["wilson", "no-fix", "held-out-pick"],
)
def test_boundary_summary_needs_each_rule_condition(
    groups: list[tuple[str, int, int, str, float]],
    expected: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Groups are (design, rows, labelled sections, Jev, confidence); the heuristic says "one"."""
    script = _report_script()
    labels: dict[str, Any] = {}
    lines: list[str] = []
    for case, count, sections, jev, confidence in groups:
        for _ in range(count):
            i = f"1:{len(lines)}"
            labels.setdefault(case, {})[i] = {BOUNDARY_SPLIT: {i: {"sections": sections}}}
            lines.append(
                _boundary_line(BOUNDARY_SPLIT, i, i, "one", jev, case=case, confidence=confidence)
            )
    trace = tmp_path / "jev_shadow.jsonl"
    trace.write_text("\n".join(lines) + "\n")
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", trace)
    path = tmp_path / "labels.yaml"
    path.write_text(json.dumps(labels))
    assert script._summary(path) == 0
    [result] = re.findall(r"^Rule result: .*$", capsys.readouterr().out, re.MULTILINE)
    assert result.startswith(f"Rule result: {expected}")


def test_run_fails_when_trace_write_is_lost(
    cases: dict[str, CapturedCase], shadow_on: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _report_script()
    readonly = shadow_on.parent / "readonly"
    readonly.mkdir()
    readonly.chmod(0o500)
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", readonly / "jev_shadow.jsonl")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=_body(_default_answers(json.loads(request.content)["questions"]))
        )

    def capture(case_id: str) -> CapturedCase:
        return cases[case_id]

    monkeypatch.setattr(script, "capture_case", capture)
    monkeypatch.setattr(
        script, "run_jev_shadow", functools.partial(run_jev_shadow, client=_client(handler))
    )
    try:
        assert script._run(["9"]) == 1
    finally:
        readonly.chmod(0o700)


def test_run_fails_when_a_request_leaves_no_record(
    cases: dict[str, CapturedCase],
    shadow_on: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = _report_script()
    failing = json.dumps(plan_boundaries(cases["9"].structure, cases["9"].bands)[0].state)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if json.dumps(body["state"]) == failing:
            raise ValueError("boom")
        return httpx.Response(200, json=_body(_default_answers(body["questions"])))

    monkeypatch.setattr(script, "capture_case", cases.__getitem__)
    monkeypatch.setattr(
        script,
        "run_boundary_shadow",
        functools.partial(run_boundary_shadow, client=_client(handler)),
    )
    assert script._run(["9"], mode="o5") == 1
    assert "10 of 11 requests recorded" in capsys.readouterr().err


def test_append_writes_the_payload_in_one_call(monkeypatch: pytest.MonkeyPatch) -> None:
    writes: list[str] = []

    class Handle:
        def __enter__(self) -> Handle:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def write(self, data: str) -> int:
            writes.append(data)
            return len(data)

    class Target:
        parent = Path()

        def open(self, *args: Any, **kwargs: Any) -> Handle:
            return Handle()

    rec: dict[str, Any] = {f.name: None for f in dataclasses.fields(ShadowRecord)}
    records = [dataclasses.replace(ShadowRecord(**rec), subject=str(i)) for i in range(3)]
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", Target())
    shadow_mod._append(records)
    assert len(writes) == 1
    assert writes[0].endswith("\n")
    assert [json.loads(line)["subject"] for line in writes[0].splitlines()] == ["0", "1", "2"]


def _shadow_line(jev_answer: str | None) -> str:
    return json.dumps(
        {
            "run_label": "5",
            "section_node_id": "1:2",
            "decision_point": "o1_type",
            "subject": "section",
            "heuristic_answer": "hero",
            "jev_answer": jev_answer,
            "jev_confidence": 0.9 if jev_answer else None,
            "skipped": False,
        }
    )


@pytest.mark.parametrize(
    "lines",
    [
        [_shadow_line("hero"), _shadow_line(None)],  # later failed run supersedes a good one
        [],  # section produced no record at all
    ],
)
def test_summary_fails_when_a_labelled_row_has_no_usable_record(
    lines: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _report_script()
    trace = tmp_path / "jev_shadow.jsonl"
    trace.write_text("".join(line + "\n" for line in lines))
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", trace)
    labels = tmp_path / "labels.yaml"
    labels.write_text('"5":\n  "1:2":\n    o1_type:\n      section:\n        label: hero\n')
    assert script._summary(labels) == 1


async def test_section_failure_log_carries_traceback(
    cases: dict[str, CapturedCase], shadow_on: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    class Recorder:
        def __getattr__(self, _level: str) -> Callable[..., None]:
            def log(event: str, **kw: Any) -> None:
                calls.append((event, kw))

            return log

    monkeypatch.setattr(shadow_mod, "logger", Recorder())

    def plan_or_raise(*_args: Any) -> SectionPlan:
        raise ValueError("boom")

    monkeypatch.setattr(shadow_mod, "plan_section", plan_or_raise)
    case = cases["6"]
    await run_jev_shadow(
        case.structure, case.matches, run_label="tb", client=_client(lambda _r: httpx.Response(500))
    )
    failed = [kw for event, kw in calls if event == "design_sync.jev_shadow_section_failed"]
    assert failed
    assert all(kw.get("exc_info") is True for kw in failed)


# ── Section boundaries (O5) ──────────────────────────────────────

_SPLIT_BY_HEURISTIC = {"2833:1641", "2833:1727", "2833:1440", "2833:1453"}


def test_boundary_plans_ask_the_right_items(cases: dict[str, CapturedCase]) -> None:
    counts = {}
    for case_id, case in cases.items():
        plans = plan_boundaries(case.structure, case.bands)
        points = [p.decision_point for p in plans]
        counts[case_id] = (points.count(BOUNDARY_SPLIT), points.count(BOUNDARY_PAIR))
    assert counts == {
        "5": (6, 8),
        "6": (4, 4),
        "7": (5, 7),
        "8": (7, 9),
        "9": (4, 7),
        "10": (7, 11),
        "reframe": (5, 10),
    }


def test_boundary_heuristic_is_the_rendered_bands(cases: dict[str, CapturedCase]) -> None:
    plans = [p for case in cases.values() for p in plan_boundaries(case.structure, case.bands)]
    more = {p.nodes[0].id for p in plans if p.heuristic_answer == "more"}
    assert more == _SPLIT_BY_HEURISTIC
    pairs = {p.heuristic_answer for p in plans if p.decision_point == BOUNDARY_PAIR}
    assert pairs == {"different"}


async def test_boundary_pass_agrees_when_jev_echoes_heuristics(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["6"]
    plans = plan_boundaries(case.structure, case.bands)
    yes = {json.dumps(p.state) for p in plans if p.heuristic_answer in {"more", "same"}}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        (qid,) = body["questions"]
        noul = 0.9 if json.dumps(body["state"]) in yes else 0.2
        return httpx.Response(200, json=_body({qid: {"type": "noul", "noul": noul}}))

    records = await run_boundary_shadow(
        case.structure, case.bands, run_label="6", client=_client(handler)
    )
    assert len(records) == len(plans)
    assert all(r.agree is True and r.error is None for r in records)
    assert {r.jev_confidence for r in records} == {0.9, 0.8}
    # One request per record, each with its own tokens and latency.
    assert all(r.input_tokens == 318 and r.latency_ms is not None for r in records)
    assert len(shadow_on.read_text().splitlines()) == len(records)


async def test_boundary_request_failure_is_recorded_and_others_continue(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["6"]

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["state"].get("part", {}).get("position") == "part 2 of 5":
            return httpx.Response(500)
        return httpx.Response(200, json=_body(_default_answers(body["questions"])))

    records = await run_boundary_shadow(
        case.structure, case.bands, run_label="6", client=_client(handler)
    )
    failed = [r for r in records if r.error]
    assert [(r.decision_point, r.subject) for r in failed] == [(BOUNDARY_SPLIT, "2833:1430")]
    assert failed[0].jev_answer is None and failed[0].latency_ms is None
    assert all(r.jev_answer is not None for r in records if not r.error)


async def test_tokens_and_latency_are_stamped_once_per_answered_request(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["6"]

    def handler(request: httpx.Request) -> httpx.Response:
        if _position(request).startswith("section 1 of"):
            return httpx.Response(500)
        return httpx.Response(
            200, json=_body(_default_answers(json.loads(request.content)["questions"]))
        )

    records = await run_jev_shadow(
        case.structure, case.matches, run_label="6", client=_client(handler)
    )
    stamped = [r for r in records if r.input_tokens is not None]
    assert len(stamped) == len(case.matches) - 1
    assert all(r.decision_point == "o1_type" and r.latency_ms is not None for r in stamped)
    assert sum(r.latency_ms is not None for r in records) == len(stamped)


def test_labelling_rules_open_with_the_definition_jev_gets() -> None:
    repo = Path(__file__).resolve().parents[3]
    rules = (repo / "data" / "debug" / "jev_shadow_o5_labeling_rules.md").read_text()
    assert SECTION_DEFINITION in rules


def test_boundary_label_template_is_blind_and_keeps_labels(
    cases: dict[str, CapturedCase], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _report_script()
    monkeypatch.setattr(script, "capture_case", cases.__getitem__)
    path = tmp_path / "labels.yaml"
    assert script._emit_label_template(path, ["6"], mode="o5") == 0
    rows = script._load_labels(path)
    assert len(rows) == 8
    fields = {(key[2], *entry) for key, entry in rows.items()}
    assert fields == {
        (BOUNDARY_SPLIT, "where", "hint", "sections", "source", "label"),  # label is derived
        (BOUNDARY_PAIR, "where", "hint", "label", "source"),
    }
    assert all(entry["label"] is None for entry in rows.values())

    path.write_text(path.read_text().replace("sections: null", "sections: 2", 1))
    labelled = path.read_text()
    assert script._emit_label_template(path, ["6"], mode="o5") == 1
    assert path.read_text() == labelled


_BOUNDARY_LABELS = """\
"5":
  "1:1":
    o5_boundary_split: {"1:1": {sections: 2, source: hand_build}}
    o5_boundary_pair: {"1:2": {label: same, source: hand_build}}
  "1:2":
    o5_boundary_pair: {"1:3": {label: different, source: hand_build}}
"""


def _boundary_line(
    point: str,
    upper: str,
    subject: str,
    heuristic: str,
    jev: str | None,
    *,
    case: str = "5",
    confidence: float = 0.9,
) -> str:
    return json.dumps(
        {
            "run_label": case,
            "section_node_id": upper,
            "decision_point": point,
            "subject": subject,
            "heuristic_answer": heuristic,
            "jev_answer": jev,
            "jev_confidence": confidence if jev else None,
            "model": "jev-1.13.0",
            "skipped": False,
        }
    )


def _summarise_boundaries(
    split_answer: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Any, int]:
    script = _report_script()
    trace = tmp_path / "jev_shadow.jsonl"
    lines = [
        _boundary_line(BOUNDARY_SPLIT, "1:1", "1:1", "one", split_answer),
        _boundary_line(BOUNDARY_PAIR, "1:1", "1:2", "different", "different"),
        _boundary_line(BOUNDARY_PAIR, "1:2", "1:3", "different", "different"),
    ]
    trace.write_text("\n".join(lines) + "\n")
    monkeypatch.setattr(shadow_mod, "SHADOW_PATH", trace)
    labels = tmp_path / "labels.yaml"
    labels.write_text(_BOUNDARY_LABELS)
    return script, script._summary(labels)


def test_mammut_target_is_the_count_its_labels_imply() -> None:
    script = _report_script()
    implied = script.implied_sections(script._load_labels(script.DEFAULT_LABELS_O5))
    assert load_target_sections()["10"] == implied["10"]


def test_boundary_summary_prints_every_row_and_the_constant_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _script, code = _summarise_boundaries("more", tmp_path, monkeypatch)
    out = capsys.readouterr().out
    assert code == 0
    digest = hashlib.sha256((tmp_path / "labels.yaml").read_bytes()).hexdigest()
    assert f"labels sha256: {digest}" in out
    assert "model: jev-1.13.0" in out
    # Three candidates, one holding 2 sections, one section shared across a join: 3 + 1 - 1.
    assert "| 5 | 3 | 13 |" in out
    split, pair = out.split("## o5_boundary_pair")
    assert "| 5 | 1:1 | 1:1 | one | more | 0.90 | more |" in split
    assert "Constant answer 'one': right 0/1, fixes 0, breaks 0" in split
    assert "Better than constant: yes." in split
    # Agreements are listed too: the printed text is all the report writer receives.
    assert "| 5 | 1:2 | 1:3 | different | different | 0.90 | different |" in pair
    assert "Constant answer 'different': right 1/2" in pair
    assert "Better than constant: no." in pair
    assert "o1_type" not in out


def test_boundary_summary_fails_when_a_row_has_no_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _script, code = _summarise_boundaries(None, tmp_path, monkeypatch)
    assert code == 1


# ── Text and surface roles (O4), with O3 on its own ──────────────

_O4_CASES = ("5", "6", "7", "9", "10", "reframe")


def _roles(case: CapturedCase) -> list[RolePlan]:
    return [p for p in plan_o4(case.structure, case.matches) if isinstance(p, RolePlan)]


def _slots(case: CapturedCase) -> list[SectionPlan]:
    return [p for p in plan_o4(case.structure, case.matches) if isinstance(p, SectionPlan)]


def _echo(case: CapturedCase) -> Handler:
    """Jev repeats the converter's answer to every O4-run question."""
    answers: dict[str, dict[str, Any]] = {}
    for plan in plan_o4(case.structure, case.matches):
        if isinstance(plan, RolePlan):
            state = plan.state
            chosen = dict(zip(plan.questions, plan.heuristics.values(), strict=True))
        else:
            state = plan.section_state.state
            short = {fid: s for s, fid in plan.section_state.ids.items()}
            chosen = {f"o3_{s.slot_id}": short[s.sources[0]] for s in plan.o3_slots if s.sources}
        answers[json.dumps(state)] = chosen

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        chosen = answers[json.dumps(body["state"])]
        out = _default_answers(body["questions"])
        for qid, question in body["questions"].items():
            if question["type"] == "choice":
                out[qid] = _choice(chosen[qid], list(question["criteria"]))
        return httpx.Response(200, json=_body(out))

    return handler


def test_o4_baselines_are_what_the_converter_shipped(cases: dict[str, CapturedCase]) -> None:
    counts: Counter[str] = Counter()
    for plan in (p for c in _O4_CASES for p in _roles(cases[c])):
        section = plan.match.section
        baseline = plan.heuristics
        counts.update(baseline.values())
        # Each answer sits on its own subject, not only in the right total.
        assert {f for f, h in baseline.items() if h == "heading"} == {
            t.node_id for t in section.texts if t.is_heading
        }
        assert {f for f, h in baseline.items() if h == "button_fill"} <= {
            b.node_id for b in section.buttons
        }
        assert {f for f, h in baseline.items() if h in {"section_band", "card_surface"}} <= {
            section.node_id
        }
    assert counts == {
        "heading": 26,
        "body": 81,
        "section_band": 37,
        "button_fill": 23,
        "card_surface": 12,
        "none": 8,
    }


def test_o3_asks_described_nodes_and_an_empty_question_per_slot(
    cases: dict[str, CapturedCase],
) -> None:
    slots = {}
    for case_id in _O4_CASES:
        plans = _slots(cases[case_id])
        slots[case_id] = sum(q.endswith("_empty") for p in plans for q in p.questions)
        for plan in plans:
            asked = [s.slot_id for s in plan.o3_slots if len(s.sources) == 1]
            expected = {f"o3_{s}_empty": "noul" for s in asked}
            if len(plan.o3_candidates) > 1:  # one candidate: nothing to choose
                expected |= {f"o3_{s}": "choice" for s in asked}
            assert {qid: q["type"] for qid, q in plan.questions.items()} == expected
            for question in plan.questions.values():
                if question["type"] == "choice":
                    options: Any = question["criteria"]
                    assert tuple(options) == plan.o3_candidates
                    assert NONE_OPTION not in options
                    # Text sizes in neutral words: "body" or "small-print" would name a role.
                    size = r"\((very small|small|medium|large)\)"
                    described = re.compile(
                        rf'text: ".+" {size}|image: [\w-]+|button: ".+"', re.DOTALL
                    )
                    assert all(described.fullmatch(d) for d in options.values())
                else:
                    assert EMPTY_SLOT_RULE in str(question["instructions"])
    assert slots == {"5": 3, "6": 5, "7": 9, "9": 7, "10": 8, "reframe": 8}
    single = [p for c in _O4_CASES for p in _slots(cases[c]) if len(p.o3_candidates) == 1]
    assert sum(len(p.questions) for p in single) == 7


@pytest.mark.parametrize(
    ("section_id", "p_empty", "chosen", "confidence"),
    [
        ("2833:2132", 0.7, None, 0.7),
        ("2833:2132", 0.5, None, 0.5),
        ("2833:2132", 0.2, 1, 0.72),  # (1 - 0.2) x 0.9
        ("2833:2085", 0.1, 0, 0.9),  # one candidate: no Choice, p(option) = 1
    ],
    ids=["empty", "empty-at-half", "node", "single-candidate"],
)
async def test_o3_answer_joins_the_empty_question_and_the_choice(
    cases: dict[str, CapturedCase],
    shadow_on: Path,
    section_id: str,
    p_empty: float,
    chosen: int | None,
    confidence: float,
) -> None:
    case = cases["9"]
    plan = next(p for p in _slots(case) if p.match.section.node_id == section_id)
    node = None if chosen is None else plan.section_state.ids[plan.o3_candidates[chosen]]
    wanted = plan.o3_candidates[0 if chosen is None else chosen]

    def handler(request: httpx.Request) -> httpx.Response:
        questions = json.loads(request.content)["questions"]
        answers = _default_answers(questions)
        if "o3_heading_empty" in questions:
            answers["o3_heading_empty"] = {"type": "noul", "noul": p_empty}
        if "o3_heading" in questions:
            # The API's confidence is not the option's probability; only the latter counts.
            options = list(questions["o3_heading"]["criteria"])
            answers["o3_heading"] = _choice(wanted, options, confidence=0.9) | {"confidence": 0.5}
        return httpx.Response(200, json=_body(answers))

    records = await run_o4_shadow(
        case.structure, [plan.match], run_label="9", client=_client(handler)
    )
    [heading] = [r for r in records if (r.decision_point, r.subject) == ("o3_slot", "heading")]
    assert heading.jev_answer == (node or NONE_OPTION)
    assert heading.jev_confidence == pytest.approx(confidence)


async def test_o3_empty_slot_leaves_its_node_to_the_other_slot(
    cases: dict[str, CapturedCase], shadow_on: Path
) -> None:
    case = cases["9"]
    plan = next(p for p in _slots(case) if p.match.section.node_id == "2833:2132")
    node = plan.o3_candidates[1]

    def handler(request: httpx.Request) -> httpx.Response:
        questions = json.loads(request.content)["questions"]
        answers = _default_answers(questions)
        if "o3_heading" in questions:
            for slot, p, p_empty in (("heading", 0.9, 0.7), ("cta_text", 0.8, 0.0)):
                answers[f"o3_{slot}"] = _choice(node, list(plan.o3_candidates), confidence=p)
                answers[f"o3_{slot}_empty"] = {"type": "noul", "noul": p_empty}
        return httpx.Response(200, json=_body(answers))

    records = await run_o4_shadow(
        case.structure, [plan.match], run_label="9", client=_client(handler)
    )
    answers = {r.subject: r.jev_answer for r in records if r.decision_point == "o3_slot"}
    assert answers["heading"] == NONE_OPTION
    assert answers["cta_text"] == plan.section_state.ids[node]


@pytest.mark.parametrize("case_id", _O4_CASES)
async def test_o4_pass_agrees_when_jev_echoes_the_converter(
    cases: dict[str, CapturedCase], shadow_on: Path, case_id: str
) -> None:
    case = cases[case_id]
    before = copy.deepcopy(case.matches)
    records = await run_o4_shadow(
        case.structure, case.matches, run_label=case_id, client=_client(_echo(case))
    )
    assert case.matches == before
    assert {r.decision_point for r in records} == {"o3_slot", O4_TEXT, O4_SURFACE}
    compared = [r for r in records if not r.skipped]
    assert len(compared) == sum(len(p.questions) for p in _roles(case)) + sum(
        q.endswith("_empty") for p in _slots(case) for q in p.questions
    )
    assert all(r.agree is True and r.error is None for r in compared)
    assert len(shadow_on.read_text().splitlines()) == len(records)


def _o4_script(case: CapturedCase, handler: Handler, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The report script with ``case`` captured already and Jev answered by ``handler``."""
    script = _report_script()
    monkeypatch.setattr(script, "capture_case", {case.case_id: case}.__getitem__)
    monkeypatch.setattr(
        script, "run_o4_shadow", functools.partial(run_o4_shadow, client=_client(handler))
    )
    return script


def test_o4_run_records_a_failed_request_and_answers_the_others(
    cases: dict[str, CapturedCase],
    shadow_on: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    case = cases["6"]
    echo = _echo(case)

    def handler(request: httpx.Request) -> httpx.Response:
        if "o3_event_name" in json.loads(request.content)["questions"]:
            return httpx.Response(500)
        return echo(request)

    script = _o4_script(case, handler, monkeypatch)
    assert script._run(["6"], mode="o4") == 1
    printed = capsys.readouterr()
    assert "case 6: requests=10 " in printed.out  # 8 role requests, 2 slot requests
    assert "--cases 6" in printed.err
    records = [json.loads(line) for line in shadow_on.read_text().splitlines()]
    failed = {(r["section_node_id"], r["decision_point"]) for r in records if r["error"]}
    assert failed == {("2833:1445", "o3_slot")}  # the section's role request is not affected
    for r in (r for r in records if not r["skipped"]):
        assert (r["jev_answer"] is None) is bool(r["error"])


def test_o4_label_template_is_blind_and_keeps_labels(
    cases: dict[str, CapturedCase], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _report_script()
    monkeypatch.setattr(script, "capture_case", cases.__getitem__)
    path = tmp_path / "labels.yaml"
    assert script._emit_label_template(path, list(_O4_CASES), mode="o4") == 0
    rows = script._load_labels(path)
    assert Counter(key[2] for key in rows) == {"o3_slot": 40, O4_TEXT: 107, O4_SURFACE: 80}
    role_fields = ("where", "hint", "label", "source")
    assert {(key[2], *entry) for key, entry in rows.items()} == {
        ("o3_slot", "where", "template", "slot_type", "candidates", "label", "source"),
        (O4_TEXT, *role_fields),
        (O4_SURFACE, *role_fields),
    }
    assert all(entry["label"] is None and entry["source"] is None for entry in rows.values())

    path.write_text(path.read_text().replace("label: null", "label: body", 1))
    labelled = path.read_text()
    assert script._emit_label_template(path, ["6"], mode="o4") == 1
    assert path.read_text() == labelled


def _main(script: Any, monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["jev_shadow_report.py", *args])
    return int(script.main())


@pytest.mark.parametrize(
    ("question_set", "expected"),
    [((), _ALL_CASES), (("--o4",), _O4_CASES), (("--o5",), _ALL_CASES)],
    ids=["o1-o3", "o4", "o5"],
)
def test_each_question_set_runs_its_own_designs_by_default(
    question_set: tuple[str, ...],
    expected: tuple[str, ...],
    cases: dict[str, CapturedCase],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = _report_script()
    monkeypatch.setattr(script, "capture_case", cases.__getitem__)
    assert _main(script, monkeypatch, *question_set, "--dry-run") == 0
    built = re.findall(r"^case (\w+): \d+ requests built$", capsys.readouterr().out, re.MULTILINE)
    assert tuple(built) == expected


@pytest.mark.parametrize(("given", "named"), [("5,99", "99"), ("", ""), (" , ", "")])
def test_unknown_or_empty_cases_are_refused_in_one_line(
    given: str,
    named: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = _report_script()
    assert _main(script, monkeypatch, "--cases", given, "--dry-run") != 0
    printed = capsys.readouterr()
    assert "requests built" not in printed.out  # nothing starts, not even the known id
    [line] = printed.err.splitlines()
    assert named in line
    assert "5, 6, 7, 8, 9, 10, reframe" in line


def test_o4_summary_prints_every_row_and_needs_every_o3_label(
    cases: dict[str, CapturedCase],
    shadow_on: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Template, run and summary on case 6: 5 slots, 9 texts, 4 frames, Jev agrees on all."""
    script = _o4_script(cases["6"], _echo(cases["6"]), monkeypatch)
    path = shadow_on.parent / "labels.yaml"
    assert script._emit_label_template(path, ["6"], mode="o4") == 0
    assert script._run(["6"], mode="o4") == 0
    records = script._load_records()
    labels = yaml.safe_load(path.read_text())
    entries = {
        (section, point, subject): entry
        for section, points in labels["6"].items()
        for point, subjects in points.items()
        for subject, entry in subjects.items()
    }
    for key, entry in entries.items():
        entry["label"] = records["6", *key]["heuristic_answer"]
    path.write_text(yaml.safe_dump(labels))
    capsys.readouterr()

    assert _main(script, monkeypatch, "--o4", "--summary", "--labels", str(path)) == 0
    out = capsys.readouterr().out
    assert f"labels sha256: {hashlib.sha256(path.read_bytes()).hexdigest()}" in out
    assert "model: jev-1.13.0" in out
    assert re.findall(r"^## (\w+) \(n=(\d+)\)", out, re.MULTILINE) == [
        ("o3_slot", "5"),
        (O4_TEXT, "9"),
        (O4_SURFACE, "4"),
    ]
    assert out.count("\nRule result: ") == 3
    for (section, _point, subject), entry in entries.items():
        answer = entry["label"]
        assert f"| 6 | {section} | {subject} | {answer} | {answer} | " in out

    next(e for (_s, point, _subj), e in entries.items() if point == "o3_slot")["label"] = None
    path.write_text(yaml.safe_dump(labels))
    assert _main(script, monkeypatch, "--o4", "--summary", "--labels", str(path)) == 1
    assert capsys.readouterr().err.count("1 required labels still null") == 1


def test_default_summary_still_accepts_the_o1_o3_label_file(
    shadow_on: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The records are rebuilt from the answers the first run left in its label file."""
    script = _report_script()
    labels = script._load_labels(script.DEFAULT_LABELS)
    assert any(k[2] == "o3_slot" and e["label"] is None for k, e in labels.items())
    shadow_on.write_text(
        "".join(
            _boundary_line(
                point,
                section,
                subject,
                e["heuristic"],
                e["jev"],
                case=case,
                confidence=e["jev_confidence"],
            )
            + "\n"
            for (case, section, point, subject), e in labels.items()
        )
    )
    assert _main(script, monkeypatch, "--summary") == 0
    assert "\n## o3_slot (n=20)\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("document", "line"),
    [
        ("jev_shadow_o4_labeling_rules.md", "- `{name}`: {description}\n"),
        ("jev_shadow_o4_preregistration.md", '- `{name}`: "{description}"\n'),
    ],
)
def test_o4_documents_state_the_options_and_rule_jev_gets(document: str, line: str) -> None:
    text = (Path(__file__).resolve().parents[3] / "data" / "debug" / document).read_text()
    for name, description in (TEXT_ROLE_OPTIONS | SURFACE_ROLE_OPTIONS).items():
        assert line.format(name=name, description=description) in text
    assert EMPTY_SLOT_RULE in text


def test_fill_source_is_found_when_a_run_covers_part_of_a_word() -> None:
    """A bold run on "VIDEOPOWER" leaves "VIDEOPOWER*" one word for the text match."""
    content = "Save with VIDEOPOWER* today."
    run = StyleRun(10, 20, bold=True)
    section = EmailSection(
        EmailSectionType.CONTENT,
        "s-1",
        "Section",
        texts=[
            TextBlock("t-h", "Our offer", is_heading=True),
            TextBlock("t-b", content, style_runs=(run,)),
        ],
    )
    match = component_matcher.match_section(section, 0)
    [body] = [fill for fill in match.slot_fills if fill.slot_id == "body"]
    assert ">VIDEOPOWER</span>*" in body.value, "precondition: the run splits the word"
    assert fill_sources(body, section) == ("t-b",)
