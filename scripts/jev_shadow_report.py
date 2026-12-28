"""Jev shadow classifier: offline runner and disagreement report (plan T9).

Drives each design through the real ``convert_document`` path, captures the
component matches that shipped, runs the Jev shadow pass on them and appends
the records to ``traces/jev_shadow.jsonl``. ``--summary`` joins the records with
hand-authored labels and prints the report tables. ``--o4`` switches every mode
from the O1-O3 questions to the O4 role questions plus O3 on its own, ``--o5`` to
the O5 section-boundary questions.

Usage (from repo root):

    uv run python scripts/jev_shadow_report.py --check-key
    uv run python scripts/jev_shadow_report.py --cases 6 --dry-run
    DESIGN_SYNC__JEV_SHADOW_ENABLED=true uv run python scripts/jev_shadow_report.py
    uv run python scripts/jev_shadow_report.py --emit-label-template
    uv run python scripts/jev_shadow_report.py --summary
    uv run python scripts/jev_shadow_report.py --o4 --dry-run
    DESIGN_SYNC__JEV_SHADOW_ENABLED=true uv run python scripts/jev_shadow_report.py --o4
    uv run python scripts/jev_shadow_report.py --o4 --summary
    uv run python scripts/jev_shadow_report.py --o5 --dry-run
    DESIGN_SYNC__JEV_SHADOW_ENABLED=true uv run python scripts/jev_shadow_report.py --o5
    uv run python scripts/jev_shadow_report.py --o5 --summary

It is a script, not a test: CI never calls the Jev API.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app.core.config import get_settings  # noqa: E402
from app.design_sync.jev_shadow import shadow  # noqa: E402
from app.design_sync.jev_shadow.client import JevClient, JevError  # noqa: E402
from app.design_sync.jev_shadow.questions import SLUG_DESCRIPTIONS  # noqa: E402
from app.design_sync.jev_shadow.shadow import (  # noqa: E402
    BOUNDARY_ANSWERS,
    BOUNDARY_PAIR,
    BOUNDARY_SPLIT,
    BUTTON_ICON,
    O4_SURFACE,
    O4_TEXT,
    BoundaryPlan,
    RolePlan,
    SectionPlan,
    index_nodes,
    plan_boundaries,
    plan_o4,
    plan_section,
    run_boundary_shadow,
    run_jev_shadow,
    run_o4_shadow,
)
from app.design_sync.jev_shadow.state import candidate_descriptions  # noqa: E402
from app.design_sync.protocol import DesignNode, DesignNodeType  # noqa: E402
from app.design_sync.tests.jev_shadow_capture import CapturedCase, capture_case  # noqa: E402
from app.design_sync.tests.ladder_harness import load_target_sections  # noqa: E402
from app.design_sync.tests.test_snapshot_regression import _normalize_html  # noqa: E402

ALL_CASES = ("5", "6", "7", "8", "9", "10", "reframe")
O4_CASES = tuple(c for c in ALL_CASES if c != "8")  # no hand build of case 8 to label from
DEFAULT_LABELS = REPO / "data" / "debug" / "jev_shadow_labels.yaml"
THRESHOLDS = (0.5, 0.6, 0.7, 0.8, 0.9)
DEFAULT_LABELS_O4 = REPO / "data" / "debug" / "jev_shadow_labels_o4.yaml"
DEFAULT_LABELS_O5 = REPO / "data" / "debug" / "jev_shadow_labels_o5.yaml"
SECTION_POINTS = ("o1_type", "o1_template", "o2_button_icon", "o3_slot")
ROLE_POINTS = (O4_TEXT, O4_SURFACE)
DECISION_POINTS = (*SECTION_POINTS, *ROLE_POINTS, BOUNDARY_SPLIT, BOUNDARY_PAIR)
O4_POINTS = frozenset({"o3_slot", *ROLE_POINTS})
REQUIRED_LABELS = frozenset(DECISION_POINTS) - {"o3_slot"}
# The answer that is right most often without looking (pre-registration, D6): "no" to both.
CONSTANT_ANSWERS = {point: no for point, (_yes, no) in BOUNDARY_ANSWERS.items()}
MIN_N = 16  # zero-error Wilson lower bound reaches 0.80 only at n >= 16 (plan T12)
Z = 1.96

Key = tuple[str, str, str, str]  # case, section_node_id, decision_point, subject


# ── Run ──────────────────────────────────────────────────────────


def _shadow(captured: CapturedCase, *, mode: str) -> list[shadow.ShadowRecord]:
    label = captured.case_id
    if mode == "o4":
        return asyncio.run(run_o4_shadow(captured.structure, captured.matches, run_label=label))
    if mode == "o5":
        return asyncio.run(run_boundary_shadow(captured.structure, captured.bands, run_label=label))
    return asyncio.run(run_jev_shadow(captured.structure, captured.matches, run_label=label))


def _run(cases: list[str], *, mode: str = "o1-o3") -> int:
    settings = get_settings().design_sync
    if not settings.jev_shadow_enabled:
        print(
            "DESIGN_SYNC__JEV_SHADOW_ENABLED is off; set it to true for a real run.",
            file=sys.stderr,
        )
        return 1
    if not settings.jev_api_key.get_secret_value():
        print("DESIGN_SYNC__JEV_API_KEY is empty.", file=sys.stderr)
        return 1
    all_records: list[shadow.ShadowRecord] = []
    for case_id in cases:
        captured = capture_case(case_id)
        if case_id != "reframe":
            expected = (REPO / "data" / "debug" / case_id / "expected.html").read_text()
            if _normalize_html(captured.html) != _normalize_html(expected):
                print(
                    f"case {case_id}: HTML differs from expected.html under capture",
                    file=sys.stderr,
                )
                return 1
        lines_before = _trace_lines()
        records = _shadow(captured, mode=mode)
        planned = len(_requests(captured, mode=mode))
        if _request_count(records) != planned:
            print(
                f"case {case_id}: {_request_count(records)} of {planned} requests recorded; "
                "see the log for the failed ones",
                file=sys.stderr,
            )
            return 1
        if _trace_lines() - lines_before != len(records):
            print(
                f"case {case_id}: {len(records)} records not appended to {shadow.SHADOW_PATH}",
                file=sys.stderr,
            )
            return 1
        print(f"case {case_id}: {_totals(records)}")
        all_records += records
    latencies = [r.latency_ms for r in all_records if r.latency_ms is not None]
    print(f"total: {_totals(all_records)}")
    if latencies:
        print(
            f"model={', '.join(sorted({r.model for r in all_records}))} "
            f"latency_ms median={statistics.median(latencies):.0f} max={max(latencies):.0f}"
        )
    print(f"records appended to {shadow.SHADOW_PATH}")
    failed = list(dict.fromkeys(r.run_label for r in all_records if r.error))
    if failed:
        print(f"requests failed; run again with --cases {','.join(failed)}", file=sys.stderr)
        return 1
    return 0


def _request_count(records: list[shadow.ShadowRecord]) -> int:
    # A section's O1-O3 records share a request, and so do its O4 roles; an O5 record is its own.
    def request(r: shadow.ShadowRecord) -> tuple[str, str, str]:
        point = r.decision_point
        kind = "roles" if point in ROLE_POINTS else "slots" if point in SECTION_POINTS else point
        return r.run_label, r.section_node_id, kind

    return len({request(r) for r in records})


def _totals(records: list[shadow.ShadowRecord]) -> str:
    requests = _request_count(records)
    errors = sum(1 for r in records if r.error)
    tokens = sum(r.input_tokens or 0 for r in records)
    return f"requests={requests} records={len(records)} errors={errors} input_tokens={tokens}"


def _trace_lines() -> int:
    path = shadow.SHADOW_PATH
    return path.read_bytes().count(b"\n") if path.exists() else 0


def _requests(
    captured: CapturedCase, *, mode: str
) -> list[tuple[dict[str, object], dict[str, dict[str, object]]]]:
    """The (state, questions) of every request a run would send for one case."""
    if mode == "o4":
        return [
            (
                p.state if isinstance(p, RolePlan) else p.section_state.state,
                p.questions,
            )
            for p in plan_o4(captured.structure, captured.matches)
        ]
    if mode == "o5":
        boundaries = plan_boundaries(captured.structure, captured.bands)
        return [(p.state, p.questions) for p in boundaries]
    nodes = index_nodes(captured.structure)
    total = len(captured.matches)
    plans = [
        plan_section(match, nodes[match.section.node_id], i, total)
        for i, match in enumerate(captured.matches)
    ]
    return [(p.section_state.state, p.questions) for p in plans]


def _dry_run(cases: list[str], *, mode: str = "o1-o3") -> int:
    requests = questions = 0
    for case_id in cases:
        built = _requests(capture_case(case_id), mode=mode)
        state, asked = built[0]
        print(f"── case {case_id}, first request ──")
        print(json.dumps({"state": state, "questions": asked}, indent=2))
        print(f"case {case_id}: {len(built)} requests built")
        requests += len(built)
        questions += sum(len(q) for _state, q in built)
    print(f"dry run: {requests} requests, {questions} questions, nothing sent")
    return 0


def _check_key() -> int:
    key = get_settings().design_sync.jev_api_key.get_secret_value()
    if not key:
        print("DESIGN_SYNC__JEV_API_KEY is empty.", file=sys.stderr)
        return 1

    async def call() -> int:
        client = JevClient(key)
        try:
            resp = await client.system_one(
                {"text": "Help! My payouts have been failing for 3 days."},
                {"is_urgent": {"type": "noul", "instructions": "Does this convey urgency?"}},
            )
        except JevError as exc:
            print(f"status={exc.status} request_id={exc.request_id} error={exc}")
            return 1
        finally:
            await client.aclose()
        print(f"status=200 model={resp.model} request_id={resp.request_id}")
        return 0

    return asyncio.run(call())


# ── Records + labels ─────────────────────────────────────────────


def _load_records() -> dict[Key, dict[str, Any]]:
    """Latest record per decision (later runs supersede earlier ones)."""
    out: dict[Key, dict[str, Any]] = {}
    if not shadow.SHADOW_PATH.exists():
        return out
    for line in shadow.SHADOW_PATH.read_text().splitlines():
        rec = json.loads(line)
        key = (rec["run_label"], rec["section_node_id"], rec["decision_point"], rec["subject"])
        out[key] = rec
    return out


def _load_labels(path: Path) -> dict[Key, dict[str, Any]]:
    if not path.exists():
        return {}
    data: dict[str, Any] = yaml.safe_load(path.read_text()) or {}
    out: dict[Key, dict[str, Any]] = {}
    for case_id, sections in data.items():
        for section_id, points in (sections or {}).items():
            for point, subjects in (points or {}).items():
                for subject, entry in (subjects or {}).items():
                    if point == BOUNDARY_SPLIT:  # stored as a count, scored as one/more
                        count = entry["sections"]
                        yes, no = BOUNDARY_ANSWERS[point]
                        entry["label"] = None if count is None else (yes if count > 1 else no)
                    out[(str(case_id), str(section_id), point, str(subject))] = entry
    return out


def implied_sections(labels: dict[Key, dict[str, Any]]) -> dict[str, int]:
    """Sections per design from the O5 labels (pre-registration, D5).

    Each candidate counts its own sections (1 unless it has a split label); a
    section that runs across a join was counted on both sides, so each ``same``
    pair takes one off.
    """
    out: dict[str, int] = {}
    for case_id in {key[0] for key in labels}:
        rows = [(key[2], entry) for key, entry in labels.items() if key[0] == case_id]
        pairs = [e["label"] for point, e in rows if point == BOUNDARY_PAIR]
        extra = sum(e["sections"] - 1 for point, e in rows if point == BOUNDARY_SPLIT)
        out[case_id] = len(pairs) + 1 + extra - pairs.count("same")
    return out


def _texts(node: DesignNode) -> list[str]:
    own = [node.text_content] if node.type == DesignNodeType.TEXT and node.text_content else []
    return own + [t for child in node.children if child.visible for t in _texts(child)]


def _boundary_row(plan: BoundaryPlan, top: float) -> dict[str, Any]:
    """A blank label row: where to look in ``reference_1x.png`` and what text is there."""

    def span(node: DesignNode) -> str:
        y = (node.y or 0.0) - top
        return f"y {y:.0f}-{y + (node.height or 0.0):.0f}"

    def hint(node: DesignNode) -> str:
        return " | ".join(" ".join(t.split())[:40] for t in _texts(node)[:4]) or "(no text)"

    answer = "sections" if plan.decision_point == BOUNDARY_SPLIT else "label"
    return {
        "where": " then ".join(span(n) for n in plan.nodes),
        "hint": " // ".join(hint(n) for n in plan.nodes),
        answer: None,
        "source": None,
    }


def _o4_rows(captured: CapturedCase) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Blank label rows of one design, keyed (section, point, subject).

    ``where`` is in ``reference_1x.png`` pixels. No row shows what the converter chose.
    """
    nodes = index_nodes(captured.structure)
    sections = [nodes[m.section.node_id] for m in captured.matches]
    left, top = (min(getattr(n, axis) or 0.0 for n in sections) for axis in ("x", "y"))

    def where(node: DesignNode) -> str:
        x, y = (node.x or 0.0) - left, (node.y or 0.0) - top
        return f"x {x:.0f}-{x + (node.width or 0.0):.0f}, y {y:.0f}-{y + (node.height or 0.0):.0f}"

    def slot_rows(plan: SectionPlan) -> dict[str, dict[str, Any]]:
        descriptions = candidate_descriptions(plan.match.section, nodes[plan.match.section.node_id])
        slug = plan.match.component_slug
        return {
            slot.slot_id: {
                "where": where(nodes[plan.match.section.node_id]),
                "template": f"{slug}: {SLUG_DESCRIPTIONS.get(slug, slug)}",
                "slot_type": slot.slot_type,
                "candidates": {
                    fid: descriptions[fid]
                    for fid in (plan.section_state.ids[c] for c in plan.o3_candidates)
                },
            }
            for slot in plan.o3_slots
            if len(slot.sources) == 1
        }

    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    for plan in plan_o4(captured.structure, captured.matches):
        section_id = plan.match.section.node_id
        if isinstance(plan, SectionPlan):
            for slot_id, row in slot_rows(plan).items():
                rows[section_id, "o3_slot", slot_id] = row
            continue
        for fid, qid in zip(plan.heuristics, plan.questions, strict=True):
            node = nodes[fid]
            hint = " | ".join(" ".join(t.split())[:60] for t in _texts(node)[:4]) or "(no text)"
            point = O4_TEXT if qid.startswith("o4_text_") else O4_SURFACE
            rows[section_id, point, fid] = {"where": where(node), "hint": hint}
    return {key: {**row, "label": None, "source": None} for key, row in rows.items()}


def _write_template(path: Path, tree: dict[str, Any], rows: int) -> int:
    path.write_text(yaml.safe_dump(tree, sort_keys=False, allow_unicode=True, width=120))
    print(f"wrote {rows} rows to {path}")
    return 0


def _emit_label_template(path: Path, cases: list[str], *, mode: str = "o1-o3") -> int:
    existing = _load_labels(path)
    if any(e.get("label") is not None for e in existing.values()):
        print(f"{path} has labels already; refusing to overwrite.", file=sys.stderr)
        return 1
    if mode == "o4":
        roles: dict[str, Any] = {}
        rows = 0
        for case_id in cases:
            for (section_id, point, subject), row in _o4_rows(capture_case(case_id)).items():
                section = roles.setdefault(case_id, {}).setdefault(section_id, {})
                section.setdefault(point, {})[subject] = row
                rows += 1
        return _write_template(path, roles, rows)
    if mode == "o5":
        boundaries: dict[str, Any] = {}
        rows = 0
        for case_id in cases:
            captured = capture_case(case_id)
            plans = plan_boundaries(captured.structure, captured.bands)
            for plan in plans:
                section = boundaries.setdefault(case_id, {}).setdefault(plan.nodes[0].id, {})
                section[plan.decision_point] = {
                    plan.nodes[-1].id: _boundary_row(plan, plans[0].nodes[0].y or 0.0)
                }
            rows += len(plans)
        return _write_template(path, boundaries, rows)
    records = {k: rec for k, rec in _load_records().items() if k[2] in SECTION_POINTS}
    if not records:
        print(f"no records in {shadow.SHADOW_PATH}; run the shadow pass first.", file=sys.stderr)
        return 1
    hints: dict[tuple[str, str], str] = {}
    for case_id in sorted({k[0] for k in records}):
        for match in capture_case(case_id).matches:
            section = match.section
            first_text = section.texts[0].content[:60] if section.texts else ""
            hints[(case_id, section.node_id)] = f"{section.node_name} | {first_text}"
    tree: dict[str, Any] = {}
    for (case_id, section_id, point, subject), rec in sorted(records.items()):
        if rec["skipped"]:
            continue
        entry = {
            "heuristic": rec["heuristic_answer"],
            "jev": rec["jev_answer"],
            "jev_confidence": rec["jev_confidence"],
            "hint": hints.get((case_id, section_id), ""),
            "label": None,
            "source": None,
        }
        tree.setdefault(case_id, {}).setdefault(section_id, {}).setdefault(point, {})[subject] = (
            entry
        )
    return _write_template(path, tree, sum(1 for r in records.values() if not r["skipped"]))


# ── Summary ──────────────────────────────────────────────────────


def _is_icon(value: str | None) -> bool:
    return value == BUTTON_ICON


def _correct(point: str, answer: str | None, label: str) -> bool:
    if point == "o2_button_icon":
        return _is_icon(answer) == _is_icon(label)
    return answer == label


def wilson_lower(successes: int, n: int) -> float:
    if n == 0:
        return 0.0
    p = successes / n
    denom = 1 + Z**2 / n
    centre = p + Z**2 / (2 * n)
    margin = Z * math.sqrt(p * (1 - p) / n + Z**2 / (4 * n**2))
    return (centre - margin) / denom


def _fix_break(rows: list[dict[str, Any]], t: float) -> tuple[int, int]:
    """Overrides at threshold t: fixes (model right, heuristic wrong) vs breaks."""
    fixes = breaks = 0
    for r in rows:
        if r["conf"] < t or r["ok"] == r["heur_ok"]:
            continue
        if r["ok"]:
            fixes += 1
        else:
            breaks += 1
    return fixes, breaks


def _pick_threshold(rows: list[dict[str, Any]]) -> float | None:
    for t in THRESHOLDS:
        fixes, breaks = _fix_break(rows, t)
        if breaks == 0 and fixes >= 1:
            return t
    return None


def report_rule(rows: list[dict[str, Any]], name: str, constant: str | None = None) -> str:
    """Print the threshold and leave-one-design-out tables; return the rule's verdict.

    A row needs ``case``, ``conf``, ``ok`` (model right) and ``heur_ok``. ``name``
    is the model's column header. ``constant`` is an answer the model must also beat.
    """
    print(f"\n| t | fixes | breaks | n at >= t | {name} correct at >= t | Wilson 95% lower |")
    print("|---|---|---|---|---|---|")
    verdict: str | None = None
    for t in THRESHOLDS:
        fixes, breaks = _fix_break(rows, t)
        above = [r for r in rows if r["conf"] >= t]
        ok = sum(1 for r in above if r["ok"])
        lower = wilson_lower(ok, len(above))
        print(f"| {t} | {fixes} | {breaks} | {len(above)} | {ok} | {lower:.3f} |")
        if verdict is None and breaks == 0 and fixes >= 1 and len(above) >= MIN_N and lower >= 0.80:
            verdict = f"{t}"

    print("\nLeave-one-design-out (threshold picked on the other designs):\n")
    print("| held out | t | fixes | breaks |")
    print("|---|---|---|---|")
    lodo_break = False
    for held in sorted({r["case"] for r in rows}):
        t_pick = _pick_threshold([r for r in rows if r["case"] != held])
        if t_pick is None:
            print(f"| {held} | none | - | - |")
            continue
        fixes, breaks = _fix_break([r for r in rows if r["case"] == held], t_pick)
        lodo_break = lodo_break or breaks > 0
        print(f"| {held} | {t_pick} | {fixes} | {breaks} |")

    max_n = max(sum(1 for r in rows if r["conf"] >= t) for t in THRESHOLDS)
    beats_constant = constant is None or _score_constant(constant, rows)
    return rule_result(verdict, lodo_break, max_n, beats_constant)


def _summary(labels_path: Path, required: frozenset[str] = REQUIRED_LABELS) -> int:
    labels = _load_labels(labels_path)
    records = _load_records()
    missing = [k for k, e in labels.items() if k[2] in required and e.get("label") is None]
    if not labels or missing:
        print(
            f"{len(missing)} required labels still null in {labels_path}; label them first.",
            file=sys.stderr,
        )
        return 1
    # A labelled required row whose latest record has no Jev answer would leave n silently.
    unanswered = [
        k for k in labels if k[2] in required and (records.get(k) or {}).get("jev_answer") is None
    ]
    if unanswered:
        print(
            f"{len(unanswered)} labelled rows have no Jev answer in {shadow.SHADOW_PATH} "
            f"(first: {unanswered[0]}); re-run those cases first.",
            file=sys.stderr,
        )
        return 1

    rows_by_point: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for key, entry in labels.items():
        rec = records.get(key)
        label = entry.get("label")
        if rec is None or label is None or rec["jev_answer"] is None:
            continue
        point = key[2]
        rows_by_point[point].append(
            {
                "key": key,
                "case": key[0],
                "heur": rec["heuristic_answer"],
                "jev": rec["jev_answer"],
                "conf": float(rec["jev_confidence"] or 0.0),
                "label": label,
                "heur_ok": _correct(point, rec["heuristic_answer"], str(label)),
                "ok": _correct(point, rec["jev_answer"], str(label)),
            }
        )

    labelled_points = {key[2] for key in labels}
    # A blind label file has no record of the answers, so its report needs every row.
    blind = bool(labelled_points & {*ROLE_POINTS, *BOUNDARY_ANSWERS})
    if blind:
        models = sorted({records[key]["model"] for key in labels})
        print(f"labels sha256: {hashlib.sha256(labels_path.read_bytes()).hexdigest()}")
        print(f"model: {', '.join(models)}")
    if labelled_points & set(BOUNDARY_ANSWERS):
        _print_boundary_counts(labels)
    for point in DECISION_POINTS:
        if point not in labelled_points:
            continue
        rows = rows_by_point.get(point, [])
        print(f"\n## {point} (n={len(rows)})\n")
        if not rows:
            print("no labelled rows")
            continue
        agree = sum(1 for r in rows if r["heur"] == r["jev"])
        right = [r["conf"] for r in rows if r["ok"]]
        wrong = [r["conf"] for r in rows if not r["ok"]]
        print(
            "| n | agree | disagree | heuristic acc | Jev acc | mean conf right | mean conf wrong |"
        )
        print("|---|---|---|---|---|---|---|")
        print(
            f"| {len(rows)} | {agree} | {len(rows) - agree} "
            f"| {sum(r['heur_ok'] for r in rows)}/{len(rows)} | {len(right)}/{len(rows)} "
            f"| {sum(right) / len(right) if right else float('nan'):.2f} "
            f"| {sum(wrong) / len(wrong) if wrong else float('nan'):.2f} |"
        )
        listed = rows if blind else [r for r in rows if r["heur"] != r["jev"]]
        if listed:
            print("\n| case | section | subject | heuristic | Jev | conf | label |")
            print("|---|---|---|---|---|---|---|")
            for r in listed:
                c, s, _p, subj = r["key"]
                print(
                    f"| {c} | {s} | {subj} | {r['heur']} | {r['jev']} | {r['conf']:.2f} | {r['label']} |"
                )

        constant = CONSTANT_ANSWERS.get(point)
        print(f"\nRule result: {report_rule(rows, 'Jev', constant)}.")
    return 0


def _print_boundary_counts(labels: dict[Key, dict[str, Any]]) -> None:
    print("\n| case | sections by label | target_sections |")
    print("|---|---|---|")
    targets = load_target_sections()
    for case_id, implied in sorted(implied_sections(labels).items()):
        print(f"| {case_id} | {implied} | {targets.get(case_id)} |")


def _score_constant(answer: str, rows: list[dict[str, Any]]) -> bool:
    """Print the score of "always ``answer``" on the same rows; whether Jev beats it (D6)."""
    constant = [{**r, "ok": r["label"] == answer, "conf": 1.0} for r in rows]
    right = sum(1 for r in constant if r["ok"])
    jev_right = sum(1 for r in rows if r["ok"])
    fixes, breaks = _fix_break(constant, THRESHOLDS[-1])
    print(
        f"\nConstant answer '{answer}': right {right}/{len(rows)}, fixes {fixes}, breaks {breaks}, "
        f"Wilson 95% lower {wilson_lower(right, len(rows)):.3f}."
    )
    print(f"Better than constant: {'yes' if jev_right > right else 'no'}.")
    return jev_right > right


def rule_result(
    verdict: str | None, lodo_break: bool, max_n: int, beats_constant: bool = True
) -> str:
    """The plan T12 rule, as printed on the ``Rule result`` line."""
    if verdict is not None and not lodo_break:
        if not beats_constant:
            return f"no evidence to wire in (passes at t={verdict}, no better than the constant)"
        return f"wire in at t={verdict}"
    if verdict is not None:
        return "don't wire it in (leave-one-design-out break)"
    if max_n < MIN_N:
        return f"insufficient evidence (n < {MIN_N})"
    return "don't wire it in (no threshold meets breaks=0, fixes>=1, n>=16, Wilson>=0.80)"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--cases",
        help=f"comma-separated ids from {', '.join(ALL_CASES)}; default: all, or all but 8 with --o4",
    )
    parser.add_argument("--labels", type=Path, help="default: the label file of the question set")
    question_set = parser.add_mutually_exclusive_group()
    question_set.add_argument(
        "--o4",
        dest="mode",
        action="store_const",
        const="o4",
        help="text and surface roles, and O3 on its own, instead of O1-O3",
    )
    question_set.add_argument(
        "--o5",
        dest="mode",
        action="store_const",
        const="o5",
        help="section-boundary questions instead of O1-O3",
    )
    parser.set_defaults(mode="o1-o3")
    parser.add_argument(
        "--summary", action="store_true", help="join records with labels; print tables"
    )
    parser.add_argument("--dry-run", action="store_true", help="build requests, send nothing")
    parser.add_argument("--emit-label-template", action="store_true")
    parser.add_argument(
        "--check-key", action="store_true", help="one smoke request; never prints the key"
    )
    args = parser.parse_args()
    default_cases = O4_CASES if args.mode == "o4" else ALL_CASES
    given = default_cases if args.cases is None else args.cases.split(",")
    cases = [c.strip() for c in given if c.strip()]
    unknown = [c for c in cases if c not in ALL_CASES]
    if unknown or not cases:
        problem = f"unknown case {', '.join(unknown)}" if unknown else "no case given"
        print(f"--cases: {problem}; valid ids are {', '.join(ALL_CASES)}", file=sys.stderr)
        return 1

    defaults = {"o1-o3": DEFAULT_LABELS, "o4": DEFAULT_LABELS_O4, "o5": DEFAULT_LABELS_O5}
    labels = args.labels or defaults[args.mode]

    if args.check_key:
        return _check_key()
    if args.dry_run:
        return _dry_run(cases, mode=args.mode)
    if args.emit_label_template:
        return _emit_label_template(labels, cases, mode=args.mode)
    if args.summary:
        return _summary(labels, O4_POINTS if args.mode == "o4" else REQUIRED_LABELS)
    return _run(cases, mode=args.mode)


if __name__ == "__main__":
    sys.exit(main())
