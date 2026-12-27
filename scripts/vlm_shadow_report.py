"""VLM shadow measurement on the rows where Jev and the heuristic disagree (CE-18, #436).

Crops each of the 37 committed ``o1_type`` disagreement rows out of its design
reference, asks one vision model for the section type through
``VLMSectionClassifier.request_sections`` and stores the raw answers.
``--summary`` compares them with Jev on the same rows and applies the #413 rule.
Nothing is applied to the converter.

Usage (from repo root):

    uv run python scripts/vlm_shadow_report.py --dry-run
    AI__PROVIDER=anthropic AI__API_KEY=... uv run python scripts/vlm_shadow_report.py --run
    uv run python scripts/vlm_shadow_report.py --summary

The rows, model, provider, prompt and rule are fixed in
``docs/vlm-disagreement-shadow.md``; changing any of them voids the stored answers.
It is a script, not a test: CI never calls a model.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app.core.config import get_settings  # noqa: E402
from app.design_sync.fidelity_gate import (  # noqa: E402
    DEBUG_DIR,
    REFERENCE_NAME,
    _crop,
    crop_path,
    design_box,
    root_frame,
)
from app.design_sync.tests.jev_shadow_capture import capture_case  # noqa: E402
from app.design_sync.vlm_classifier import VLMSectionClassifier, VLMSectionResponse  # noqa: E402
from app.shared.imaging import safe_image_open  # noqa: E402
from scripts.jev_shadow_report import (  # noqa: E402
    DEFAULT_LABELS,
    _correct,
    _load_labels,
    report_rule,
)

PROVIDER = "anthropic"
MODEL = "claude-opus-5-5"
# pragma: allowlist nextline secret
LABELS_SHA256 = "a0f40fcb7126ba6758a581de6d465136431f25436752461b7596c8778c62216c"
RESULTS = REPO / "data" / "debug" / "vlm_shadow_results.jsonl"
CROPS_DIR = REPO / ".tmpscratch" / "vlm-shadow"
POINT = "o1_type"
# Claude Opus 5.5 base prices, read 2026-12-25 from
# https://platform.claude.com/docs/en/about-claude/pricing
USD_PER_M_INPUT = 4.0
USD_PER_M_OUTPUT = 20.0

RowId = tuple[str, str]  # case, section_node_id


@dataclass(frozen=True)
class Crop:
    """One section's image and its 1-based place in the email."""

    png: bytes
    size: tuple[int, int]
    index: int
    total: int


# ── Rows and crops ───────────────────────────────────────────────


def _o1_rows(*, agree: bool) -> dict[RowId, dict[str, Any]]:
    """Labelled ``o1_type`` rows where the heuristic and Jev agree, or where they do not."""
    return {
        (case, node_id): entry
        for (case, node_id, point, _subject), entry in _load_labels(DEFAULT_LABELS).items()
        if point == POINT and (entry["heuristic"] == entry["jev"]) is agree
    }


def _crops(row_ids: list[RowId]) -> dict[RowId, Crop]:
    crops: dict[RowId, Crop] = {}
    for case in dict.fromkeys(case for case, _ in row_ids):
        matches = capture_case(case).matches
        places = {m.section.node_id: i for i, m in enumerate(matches)}
        root = root_frame(case)
        reference = safe_image_open(DEBUG_DIR / case / REFERENCE_NAME).convert("RGB")
        for row_id in (r for r in row_ids if r[0] == case):
            place = places.get(row_id[1])
            if place is None:
                raise RuntimeError(f"case {case}: no section {row_id[1]} in the conversion")
            box = design_box(matches[place].section, (root.x, root.y), reference.size)
            if box is None or not box[2] or not box[3]:
                raise RuntimeError(f"case {case}: section {row_id[1]} has no box in the reference")
            image = _crop(reference, box)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            crops[row_id] = Crop(buffer.getvalue(), image.size, place + 1, len(matches))
    return crops


def _dry_run() -> int:
    crops = _crops(list(_o1_rows(agree=False)))
    for (case, node_id), crop in crops.items():
        path = crop_path(CROPS_DIR, case, node_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(crop.png)
        print(f"{case} {node_id} {crop.size[0]}x{crop.size[1]} section {crop.index}/{crop.total}")
    print(f"dry run: {len(crops)} crops written to {CROPS_DIR.relative_to(REPO)}, nothing sent")
    return 0


# ── Run ──────────────────────────────────────────────────────────


def _git(*args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip


def _tracked_changes() -> str:
    """Modified tracked files, except the results file this script appends to."""
    results = "data/debug/vlm_shadow_results.jsonl"
    return _git("status", "--porcelain", "-uno", "--", ".", f":(exclude){results}")


def _load_results() -> dict[RowId, dict[str, Any]]:
    if not RESULTS.exists():
        return {}
    records = [json.loads(line) for line in RESULTS.read_text().splitlines()]
    return {(r["case"], r["section_node_id"]): r for r in records}


async def _ask(node_id: str, crop: Crop) -> tuple[VLMSectionResponse, float]:
    metadata = {"node_id": node_id, "name": "section", "index": crop.index, "total": crop.total}
    start = time.perf_counter()
    response = await VLMSectionClassifier().request_sections(
        {node_id: crop.png}, [metadata], model=MODEL
    )
    latency = time.perf_counter() - start
    if not response.model.startswith(MODEL):
        raise RuntimeError(f"answered by {response.model}, not {MODEL}")
    return response, latency


def _answer(response: VLMSectionResponse, node_id: str) -> tuple[str | None, float]:
    """The type and confidence; (None, 0.0) when the answer is unusable.

    The classifier turns a type outside its vocabulary into ``unknown``, so
    ``unknown`` is unusable here too.
    """
    found = response.classifications.get(node_id)
    if found is None or found.section_type == "unknown" or not 0 <= found.confidence <= 1:
        return None, 0.0
    return found.section_type, found.confidence


async def _ask_all(smoke: RowId, pending: list[RowId], crops: dict[RowId, Crop]) -> int:
    commit = _git("rev-parse", "HEAD")
    row_id = smoke
    try:
        response, _ = await _ask(smoke[1], crops[smoke])
        if _answer(response, smoke[1])[0] is None:
            print(f"smoke call: unusable answer: {response.content[:200]!r}", file=sys.stderr)
            return 1
        for row_id in pending:
            case, node_id = row_id
            response, latency = await _ask(node_id, crops[row_id])
            vlm, confidence = _answer(response, node_id)
            usage = response.usage or {}
            record = {
                "case": case,
                "section_node_id": node_id,
                "vlm": vlm,
                "confidence": confidence,
                "content": response.content,
                "model": response.model,
                "prompt_tokens": usage["prompt_tokens"],
                "completion_tokens": usage["completion_tokens"],
                "latency_s": round(latency, 3),
                "crop": list(crops[row_id].size),
                "commit": commit,
            }
            with RESULTS.open("a") as handle:
                handle.write(json.dumps(record) + "\n")
            print(f"{case} {node_id}: {vlm} ({confidence:.2f}) in {latency:.1f}s")
    except Exception as exc:
        print(f"stopped at {row_id[0]} {row_id[1]}: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("answers so far are kept; run again to continue.", file=sys.stderr)
        return 1
    return 0


def _run() -> int:
    provider = get_settings().ai.provider
    if provider != PROVIDER:
        print(f"AI__PROVIDER is {provider!r}; this run needs {PROVIDER!r}.", file=sys.stderr)
        return 1
    if changes := _tracked_changes():
        print(f"tracked files are modified; commit or restore them:\n{changes}", file=sys.stderr)
        return 1
    done = _load_results()
    pending = [row_id for row_id in _o1_rows(agree=False) if row_id not in done]
    if pending:
        smoke = next(iter(_o1_rows(agree=True)))
        # Crops first: the conversion is synchronous and must not run inside the event loop.
        crops = _crops([smoke, *pending])
        if asyncio.run(_ask_all(smoke, pending, crops)):
            return 1
    print(f"every row has an answer in {RESULTS}")
    return 0


# ── Summary ──────────────────────────────────────────────────────


def _summary() -> int:
    labels = _o1_rows(agree=False)
    results = _load_results()
    missing = [row_id for row_id in labels if row_id not in results]
    if missing:
        print(
            f"{len(missing)} of {len(labels)} rows have no result in {RESULTS} "
            f"(first: {missing[0]}); finish --run first.",
            file=sys.stderr,
        )
        return 1

    rows: list[dict[str, Any]] = []
    print("\n| case | section | heuristic | Jev | VLM | conf | label |")
    print("|---|---|---|---|---|---|---|")
    for (case, node_id), entry in labels.items():
        result = results[(case, node_id)]
        label, vlm = entry["label"], result["vlm"]
        rows.append(
            {
                "case": case,
                "conf": result["confidence"],
                "ok": _correct(POINT, vlm, label),
                "jev_ok": _correct(POINT, entry["jev"], label),
                "heur_ok": _correct(POINT, entry["heuristic"], label),
            }
        )
        print(
            f"| {case} | {node_id} | {entry['heuristic']} | {entry['jev']} "
            f"| {vlm or 'unusable'} | {result['confidence']:.2f} | {label} |"
        )

    wrong = [r for r in rows if not r["heur_ok"]]
    right = [r for r in rows if r["heur_ok"]]

    def score(key: str, group: list[dict[str, Any]]) -> str:
        return f"{sum(r[key] for r in group)}/{len(group)}"

    print("\n| rows | heuristic | Jev | VLM |")
    print("|---|---|---|---|")
    for name, group in (("heuristic wrong", wrong), ("heuristic right", right), ("all", rows)):
        print(
            f"| {name} | {score('heur_ok', group)} | {score('jev_ok', group)} "
            f"| {score('ok', group)} |"
        )

    print(f"\nRule result: {report_rule(rows, 'VLM')}.")
    better = sum(r["ok"] for r in wrong) > sum(r["jev_ok"] for r in wrong)
    print(f"Versus Jev: {'better' if better else 'no better (ticket\'s "wrong if" is met)'}")

    asked = [results[row_id] for row_id in labels]
    tokens_in = sum(r["prompt_tokens"] for r in asked)
    tokens_out = sum(r["completion_tokens"] for r in asked)
    usd = (tokens_in * USD_PER_M_INPUT + tokens_out * USD_PER_M_OUTPUT) / 1_000_000
    latency = [r["latency_s"] for r in asked]
    print(f"\nAnswered at commit: {', '.join(sorted({r['commit'] for r in asked}))}")
    print("\n| | total | mean per section |")
    print("|---|---|---|")
    print(f"| input tokens | {tokens_in} | {tokens_in / len(asked):.0f} |")
    print(f"| output tokens | {tokens_out} | {tokens_out / len(asked):.0f} |")
    print(f"| USD | {usd:.4f} | {usd / len(asked):.4f} |")
    print(
        f"\nLatency per section: mean {statistics.mean(latency):.1f}s, "
        f"median {statistics.median(latency):.1f}s, max {max(latency):.1f}s"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="write the crops, send nothing")
    mode.add_argument("--run", action="store_true", help="ask the model; costs money")
    mode.add_argument("--summary", action="store_true", help="print the tables and verdicts")
    args = parser.parse_args()

    if hashlib.sha256(DEFAULT_LABELS.read_bytes()).hexdigest() != LABELS_SHA256:
        print(f"{DEFAULT_LABELS} is not the pre-registered labels file.", file=sys.stderr)
        return 1
    if args.dry_run:
        return _dry_run()
    return _run() if args.run else _summary()


if __name__ == "__main__":
    sys.exit(main())
