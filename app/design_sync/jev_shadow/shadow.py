"""Post-hoc Jev shadow passes over a finished conversion.

:func:`run_jev_shadow` reads the normalised design tree and the
``ComponentMatch`` list the converter used and asks the O1/O2/O3 questions per
section (one fan-out request each). :func:`run_o4_shadow` asks O3 on its own and
the O4 role questions (one request each per section). :func:`run_boundary_shadow`
reads the same tree and the bands the converter rendered and asks the O5
section-boundary questions (one request each). All compare every answer with the
heuristic's and append one record per decision to ``traces/jev_shadow.jsonl``.
They never change the conversion and never mutate their inputs.

Records go to their own file, not ``converter_traces.jsonl``:
``traces/regression.py`` reads every line of that file and defaults missing
keys, so shadow rows would skew its aggregates.
"""

from __future__ import annotations

import asyncio
import functools
import html
import json
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import cast

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.design_sync.component_matcher import ComponentMatch, SlotFill
from app.design_sync.figma.layout_analyzer import (
    EmailSection,
    _find_primary_page,  # pyright: ignore[reportPrivateUsage]
    _get_section_candidates,  # pyright: ignore[reportPrivateUsage]
)
from app.design_sync.jev_shadow.client import (
    JEV_MODEL,
    Answer,
    ChoiceAnswer,
    JevClient,
    JevError,
    NoulAnswer,
    SystemOneResponse,
)
from app.design_sync.jev_shadow.questions import (
    NONE_OPTION,
    o1_questions,
    o2_questions,
    o3_questions,
    o4_questions,
    o5_pair_question,
    o5_split_question,
    resolve_slots,
)
from app.design_sync.jev_shadow.state import (
    SectionState,
    build_pair_state,
    build_role_state,
    build_section_state,
    build_split_state,
    candidate_descriptions,
    child_groups,
)
from app.design_sync.protocol import DesignFileStructure, DesignNode, DesignNodeType
from app.design_sync.sibling_detector import RepeatingGroup

logger = get_logger(__name__)

SHADOW_PATH = Path(__file__).resolve().parents[3] / "traces" / "jev_shadow.jsonl"
_CONCURRENCY = 4

_O2_TYPES = frozenset({DesignNodeType.IMAGE, DesignNodeType.VECTOR, DesignNodeType.INSTANCE})
_O3_SLOT_TYPES = frozenset({"text", "image"})
_O3_ATTR_SUFFIXES = ("_url", "_alt", "_height")
_NODE_ID_RE = re.compile(r'data-node-id="([^"]+)"')
_TAG_RE = re.compile(r"<[^>]+>")
_RUN_TAG_RE = re.compile(r"</?(?:a|span)\b[^>]*>")  # inside a line: no space in their place
_WS_RE = re.compile(r"\s+")

BUTTON_ICON = "button_icon"
CONTENT_IMAGE = "content_image"
NOT_EXTRACTED = "not_extracted"
UNMAPPED = "unmapped"
MULTI_NODE = "multi_node"

O4_TEXT = "o4_text_role"
O4_SURFACE = "o4_surface_role"

BOUNDARY_SPLIT = "o5_boundary_split"
BOUNDARY_PAIR = "o5_boundary_pair"
# (answer when Jev says yes, answer when it says no)
BOUNDARY_ANSWERS = {BOUNDARY_SPLIT: ("more", "one"), BOUNDARY_PAIR: ("same", "different")}


@dataclass(frozen=True)
class ShadowRecord:
    """One heuristic-vs-Jev comparison for one decision."""

    run_label: str
    section_index: int
    section_node_id: str
    # o1_type | o1_template | o2_button_icon | o3_slot | o4_text_role | o4_surface_role
    # | o5_boundary_split | o5_boundary_pair
    decision_point: str
    # section node id (O1), candidate node id (O2), slot id (O3), the text or frame (O4),
    # the candidate (O5 split), the lower candidate (O5 pair, whose ``section_node_id`` is the upper one)
    subject: str
    heuristic_answer: str | None
    jev_answer: str | None
    jev_confidence: float | None
    probabilities: dict[str, float] | None
    agree: bool | None
    model: str
    error: str | None = None
    skipped: bool = False
    # Set on the first record of each answered request only, so a sum over
    # records gives the run's token usage without double counting.
    input_tokens: int | None = None
    latency_ms: float | None = None


@dataclass(frozen=True)
class O3Slot:
    """An eligible slot fill and the section node(s) the heuristic sourced it from."""

    slot_id: str
    slot_type: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class SectionPlan:
    """Everything needed to ask Jev about one section and score its answers."""

    match: ComponentMatch
    section_state: SectionState
    questions: dict[str, dict[str, object]]
    o2_candidates: tuple[str, ...]  # Figma node ids
    o3_slots: tuple[O3Slot, ...]
    o3_candidates: tuple[str, ...]  # short ids


@dataclass(frozen=True)
class RolePlan:
    """The O4 questions about one section and the converter's own answers to them."""

    match: ComponentMatch
    state: dict[str, object]
    questions: dict[str, dict[str, object]]
    heuristics: dict[str, str]  # Figma node id -> answer, in the order of ``questions``


@dataclass(frozen=True)
class BoundaryPlan:
    """One O5 question about one candidate (split) or two neighbours (pair)."""

    decision_point: str
    section_index: int  # the candidate's, or the upper candidate's
    nodes: tuple[DesignNode, ...]
    heuristic_answer: str
    state: dict[str, object]
    questions: dict[str, dict[str, object]]


def _normalise_text(value: str) -> str:
    value = _RUN_TAG_RE.sub("", value)
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", value))).strip()


def o3_eligible(fill: SlotFill) -> bool:
    """Content slots only: text/image with a value, not URL/alt/height attributes."""
    return (
        fill.slot_type in _O3_SLOT_TYPES
        and bool(fill.value.strip())
        and not fill.slot_id.endswith(_O3_ATTR_SUFFIXES)
    )


def fill_sources(fill: SlotFill, section: EmailSection) -> tuple[str, ...]:
    """Section node ids a fill was built from: ``data-node-id`` first, then text match."""
    content_ids = (
        {t.node_id for t in section.texts}
        | {b.node_id for b in section.buttons}
        | {i.node_id for i in section.images}
    )
    found: list[str] = []
    for nid in [fill.attr_overrides.get("data-node-id", ""), *_NODE_ID_RE.findall(fill.value)]:
        if nid in content_ids and nid not in found:
            found.append(nid)
    if found:
        return tuple(found)
    text = _normalise_text(fill.value)
    if not text:
        return ()
    by_text = [t.node_id for t in section.texts if _normalise_text(t.content) == text]
    by_text += [b.node_id for b in section.buttons if _normalise_text(b.text) == text]
    return tuple(dict.fromkeys(by_text))


def _iter_nodes(root: DesignNode) -> list[DesignNode]:
    out: list[DesignNode] = []
    stack = [root]
    while stack:
        node = stack.pop()
        out.append(node)
        stack.extend(node.children)
    return out


def index_nodes(structure: DesignFileStructure) -> dict[str, DesignNode]:
    return {n.id: n for page in structure.pages for n in _iter_nodes(page)}


def plan_section(match: ComponentMatch, node: DesignNode, index: int, total: int) -> SectionPlan:
    """Build state and every O1/O2/O3 question for one matched section."""
    section = match.section
    sstate = build_section_state(section, node, index, total)
    reverse = {fid: short for short, fid in sstate.ids.items()}

    types = {n.id: n.type for n in _iter_nodes(node)}
    o2_candidates = tuple(
        fid for fid in sstate.ids.values() if fid in sstate.button_nodes and types[fid] in _O2_TYPES
    )

    o3_slots = tuple(
        O3Slot(f.slot_id, f.slot_type, fill_sources(f, section))
        for f in match.slot_fills
        if o3_eligible(f)
    )
    candidates = {
        reverse[fid]: description
        for fid, description in candidate_descriptions(section, node).items()
        if fid in reverse
    }
    asked = [(s.slot_id, s.slot_type) for s in o3_slots if len(s.sources) == 1]

    questions = o1_questions()
    questions.update(o2_questions([reverse[fid] for fid in o2_candidates]))
    questions.update(o3_questions(asked, candidates, match.component_slug))
    return SectionPlan(match, sstate, questions, o2_candidates, o3_slots, tuple(candidates))


def _o2_heuristic(node_id: str, section: EmailSection) -> str:
    # images first: a node in ``section.images`` ships as a content image. A
    # button's icon is excluded from ``section.images`` (CE-10) and named by
    # ``icon_node_id`` (the measured leaf), so it answers ``button_icon``.
    if node_id in {i.node_id for i in section.images}:
        return CONTENT_IMAGE
    if node_id in {b.icon_node_id for b in section.buttons if b.icon_node_id}:
        return BUTTON_ICON
    return NOT_EXTRACTED


def _noul_answer(
    answer: Answer | None, yes: str, no: str
) -> tuple[str | None, float | None, dict[str, float] | None]:
    """(answer, confidence, probabilities) of a yes/no question; all None if unanswered."""
    if not isinstance(answer, NoulAnswer):
        return None, None, None
    p = answer.noul
    return yes if p >= 0.5 else no, max(p, 1 - p), {"yes": p, "no": 1 - p}


def _records_for(
    plan: SectionPlan,
    run_label: str,
    response: SystemOneResponse | None,
    error: str | None,
) -> list[ShadowRecord]:
    match = plan.match
    section = match.section
    ids = plan.section_state.ids
    reverse = {fid: short for short, fid in ids.items()}
    answers = response.answers if response else {}
    model = response.model if response else JEV_MODEL
    record = functools.partial(
        ShadowRecord,
        run_label=run_label,
        section_index=match.section_idx,
        section_node_id=section.node_id,
        model=model,
        error=error,
    )
    records: list[ShadowRecord] = []

    for qid, point, heuristic in (
        ("o1_type", "o1_type", section.section_type.value),
        ("o1_template", "o1_template", match.component_slug),
    ):
        ans = answers.get(qid)
        choice = ans if isinstance(ans, ChoiceAnswer) else None
        records.append(
            record(
                decision_point=point,
                subject=section.node_id,
                heuristic_answer=heuristic,
                jev_answer=choice.choice if choice else None,
                jev_confidence=choice.confidence if choice else None,
                probabilities=dict(choice.probabilities) if choice else None,
                agree=(choice.choice == heuristic) if choice else None,
            )
        )

    for fid in plan.o2_candidates:
        heuristic = _o2_heuristic(fid, section)
        jev, confidence, probabilities = _noul_answer(
            answers.get(f"o2_{reverse[fid]}"), BUTTON_ICON, CONTENT_IMAGE
        )
        records.append(
            record(
                decision_point="o2_button_icon",
                subject=fid,
                heuristic_answer=heuristic,
                jev_answer=jev,
                jev_confidence=confidence,
                probabilities=probabilities,
                agree=None if jev is None else (jev == BUTTON_ICON) == (heuristic == BUTTON_ICON),
            )
        )

    return records + _o3_records(plan, run_label, response, error)


def _o3_records(
    plan: SectionPlan,
    run_label: str,
    response: SystemOneResponse | None,
    error: str | None,
) -> list[ShadowRecord]:
    """One record per eligible slot: the empty Noul first, then one node per slot."""
    ids = plan.section_state.ids
    answers = response.answers if response else {}
    record = functools.partial(
        ShadowRecord,
        run_label=run_label,
        section_index=plan.match.section_idx,
        section_node_id=plan.match.section.node_id,
        decision_point="o3_slot",
        model=response.model if response else JEV_MODEL,
        error=error,
    )

    empty: dict[str, float] = {}
    slot_probs: dict[str, dict[str, float]] = {}
    for slot in plan.o3_slots:
        noul = answers.get(f"o3_{slot.slot_id}_empty")
        choice = answers.get(f"o3_{slot.slot_id}")
        if not isinstance(noul, NoulAnswer):
            continue
        if isinstance(choice, ChoiceAnswer):
            slot_probs[slot.slot_id] = dict(choice.probabilities)
        elif len(plan.o3_candidates) == 1:  # no Choice was asked: one node to choose from
            slot_probs[slot.slot_id] = {plan.o3_candidates[0]: 1.0}
        else:
            continue
        empty[slot.slot_id] = noul.noul
    resolved = resolve_slots({s: p for s, p in slot_probs.items() if empty[s] < 0.5})

    records: list[ShadowRecord] = []
    for slot in plan.o3_slots:
        if len(slot.sources) != 1:
            records.append(
                record(
                    subject=slot.slot_id,
                    heuristic_answer=UNMAPPED if not slot.sources else MULTI_NODE,
                    jev_answer=None,
                    jev_confidence=None,
                    probabilities=None,
                    agree=None,
                    skipped=True,
                )
            )
            continue
        heuristic = slot.sources[0]
        probs = slot_probs.get(slot.slot_id)
        jev_answer: str | None = None
        confidence: float | None = None
        probabilities: dict[str, float] | None = None
        if probs is not None:
            p_empty = empty[slot.slot_id]
            # Confidence is the resolved option's, not Jev's raw top pick: a slot
            # displaced by the uniqueness rule must not carry the confidence of
            # the node it lost.
            option = resolved.get(slot.slot_id)
            jev_answer = ids[option] if option else NONE_OPTION
            confidence = (1 - p_empty) * probs[option] if option else p_empty
            # Two answers side by side: the Choice sums to 1, P(empty) is the Noul's.
            probabilities = {ids[k]: v for k, v in probs.items()} | {NONE_OPTION: p_empty}
        records.append(
            record(
                subject=slot.slot_id,
                heuristic_answer=heuristic,
                jev_answer=jev_answer,
                jev_confidence=confidence,
                probabilities=probabilities,
                agree=None if jev_answer is None else jev_answer == heuristic,
            )
        )
    return records


def _append(records: list[ShadowRecord]) -> None:
    if not records:
        return
    SHADOW_PATH.parent.mkdir(parents=True, exist_ok=True)
    # One write per run: a failure cannot stop between records and leave half a run.
    payload = "".join(json.dumps(asdict(record), sort_keys=True) + "\n" for record in records)
    with SHADOW_PATH.open("a", encoding="utf-8") as fh:
        fh.write(payload)


@dataclass(frozen=True)
class _Request:
    """One Jev request and how to turn its response (or error) into records."""

    state: dict[str, object]
    questions: dict[str, dict[str, object]]
    records: Callable[[SystemOneResponse | None, str | None], list[ShadowRecord]]


@dataclass(frozen=True)
class _Item:
    section_index: int
    build: Callable[[], _Request | None]  # None: the section's node is not in the tree


async def _run_requests(
    items: Iterable[_Item], *, run_label: str, client: JevClient | None
) -> list[ShadowRecord]:
    """Send one request per item; a failed one is logged and does not stop the others.

    ``items`` is read only when the pass is enabled.
    """
    settings = get_settings().design_sync
    if not settings.jev_shadow_enabled:
        return []
    api_key = settings.jev_api_key.get_secret_value()
    if not api_key:
        logger.warning("design_sync.jev_shadow_api_key_missing", run_label=run_label)
        return []

    todo = list(items)
    jev = client or JevClient(api_key)
    semaphore = asyncio.Semaphore(_CONCURRENCY)

    async def one(item: _Item) -> list[ShadowRecord]:
        request = item.build()
        if request is None:
            logger.warning(
                "design_sync.jev_shadow_node_skipped",
                run_label=run_label,
                section_index=item.section_index,
            )
            return []
        async with semaphore:
            started = time.perf_counter()
            try:
                response = await jev.system_one(request.state, request.questions)
            except (JevError, httpx.HTTPError, TimeoutError) as exc:
                status = exc.status if isinstance(exc, JevError) else None
                logger.warning(
                    "design_sync.jev_shadow_request_failed",
                    run_label=run_label,
                    section_index=item.section_index,
                    status=status,
                    error_type=type(exc).__name__,
                )
                return request.records(None, f"{type(exc).__name__}: {exc}")
            latency_ms = (time.perf_counter() - started) * 1000
        first, *rest = request.records(response, None)
        first = replace(first, input_tokens=response.usage.input_tokens, latency_ms=latency_ms)
        records = [first, *rest]
        logger.info(
            "design_sync.jev_shadow_section_completed",
            run_label=run_label,
            section_index=item.section_index,
            questions=len(request.questions),
            disagreements=sum(1 for r in records if r.agree is False),
        )
        return records

    async def guarded(item: _Item) -> list[ShadowRecord]:
        try:
            return await one(item)
        except Exception as exc:  # shadow pass must not stop other sections
            logger.warning(
                "design_sync.jev_shadow_section_failed",
                run_label=run_label,
                section_index=item.section_index,
                error_type=type(exc).__name__,
                exc_info=True,
            )
            return []

    try:
        per_item = await asyncio.gather(*(guarded(item) for item in todo))
    finally:
        if client is None:
            await jev.aclose()

    records = [r for item_records in per_item for r in item_records]
    try:
        _append(records)
    except OSError as exc:
        logger.warning(
            "design_sync.jev_shadow_write_failed",
            run_label=run_label,
            records=len(records),
            error_type=type(exc).__name__,
        )
    logger.info(
        "design_sync.jev_shadow_run_completed",
        run_label=run_label,
        sections=len(todo),
        records=len(records),
        errors=sum(1 for r in records if r.error),
        input_tokens=sum(r.input_tokens for r in records if r.input_tokens is not None),
    )
    return records


async def run_jev_shadow(
    structure: DesignFileStructure,
    matches: list[ComponentMatch],
    *,
    run_label: str,
    client: JevClient | None = None,
) -> list[ShadowRecord]:
    """Ask Jev about every matched section; log, never raise, never mutate."""

    def items() -> Iterable[_Item]:
        nodes = index_nodes(structure)

        def build(i: int, match: ComponentMatch) -> _Request | None:
            node = nodes.get(match.section.node_id)
            if node is None:
                return None
            plan = plan_section(match, node, i, len(matches))
            return _Request(
                plan.section_state.state,
                plan.questions,
                functools.partial(_records_for, plan, run_label),
            )

        for i, match in enumerate(matches):
            yield _Item(match.section_idx, functools.partial(build, i, match))

    return await _run_requests(items(), run_label=run_label, client=client)


# ── Text and surface roles (O4), with O3 on its own ──────────────


def plan_roles(
    match: ComponentMatch, node: DesignNode, index: int, total: int, email_width: float
) -> RolePlan:
    """Every O4 question for one section, with the answers its shipped match implies.

    A text of ``section.texts`` is a heading or body, as ``is_heading`` says. A
    filled frame is a button the converter extracted, or the section's own frame
    (a card when ``inner_bg`` is set, else a band). The fill of any other frame is
    never read: ``none``. The state also shows the texts the converter moved into
    a button; they are not asked.
    """
    section = match.section
    texts = {t.node_id: "heading" if t.is_heading else "body" for t in section.texts}
    buttons = {b.node_id for b in section.buttons}
    role_state = build_role_state(node, section.container_bg, index, total, email_width)

    heuristics: dict[str, str] = {}
    asked: list[dict[str, object]] = []
    for item in cast("list[dict[str, object]]", role_state.state["items"]):
        fid = role_state.ids[str(item["id"])]
        if item["type"] == "text":
            if fid not in texts:
                continue
            heuristics[fid] = texts[fid]
        elif fid in buttons:
            heuristics[fid] = "button_fill"
        elif fid == section.node_id:
            heuristics[fid] = "card_surface" if section.inner_bg else "section_band"
        else:
            heuristics[fid] = "none"
        asked.append(item)
    return RolePlan(match, role_state.state, o4_questions(asked), heuristics)


def _role_records(
    plan: RolePlan, run_label: str, response: SystemOneResponse | None, error: str | None
) -> list[ShadowRecord]:
    section = plan.match.section
    records: list[ShadowRecord] = []
    for qid, (fid, heuristic) in zip(plan.questions, plan.heuristics.items(), strict=True):
        answer = response.answers.get(qid) if response else None
        choice = answer if isinstance(answer, ChoiceAnswer) else None
        records.append(
            ShadowRecord(
                run_label=run_label,
                section_index=plan.match.section_idx,
                section_node_id=section.node_id,
                decision_point=O4_TEXT if qid.startswith("o4_text_") else O4_SURFACE,
                subject=fid,
                heuristic_answer=heuristic,
                jev_answer=choice.choice if choice else None,
                jev_confidence=choice.confidence if choice else None,
                probabilities=dict(choice.probabilities) if choice else None,
                agree=(choice.choice == heuristic) if choice else None,
                model=response.model if response else JEV_MODEL,
                error=error,
            )
        )
    return records


def plan_o4(
    structure: DesignFileStructure, matches: list[ComponentMatch]
) -> list[SectionPlan | RolePlan]:
    """Every ``--o4`` request of one design: per section O3 alone, then the roles.

    O3 keeps the section state it always had; its plan carries no O1 or O2 question.
    """
    nodes = index_nodes(structure)
    candidates = _get_section_candidates(_find_primary_page(structure.pages))
    email_width = max(c.width for c in candidates if c.width is not None)
    plans: list[SectionPlan | RolePlan] = []
    for i, match in enumerate(matches):
        node = nodes[match.section.node_id]
        slots = plan_section(match, node, i, len(matches))
        o3 = {qid: q for qid, q in slots.questions.items() if qid.startswith("o3_")}
        if o3:
            plans.append(replace(slots, questions=o3))
        roles = plan_roles(match, node, i, len(matches), email_width)
        if roles.questions:
            plans.append(roles)
    return plans


async def run_o4_shadow(
    structure: DesignFileStructure,
    matches: list[ComponentMatch],
    *,
    run_label: str,
    client: JevClient | None = None,
) -> list[ShadowRecord]:
    """Ask Jev the slot and role questions of one design; never mutate."""

    def items() -> Iterable[_Item]:
        for plan in plan_o4(structure, matches):
            if isinstance(plan, RolePlan):
                state = plan.state
                records = functools.partial(_role_records, plan, run_label)
            else:
                state = plan.section_state.state
                records = functools.partial(_o3_records, plan, run_label)
            yield _Item(
                plan.match.section_idx,
                functools.partial(_Request, state, plan.questions, records),
            )

    return await _run_requests(items(), run_label=run_label, client=client)


# ── Section boundaries (O5) ──────────────────────────────────────


def plan_boundaries(
    structure: DesignFileStructure, bands: list[EmailSection | RepeatingGroup]
) -> list[BoundaryPlan]:
    """Every O5 question for one design, in document order.

    The heuristic's answers are read off ``bands``, the converter's own
    ``group_by_wrapper`` result: a candidate is split when it holds more than
    one band, and two neighbours are one section when they share a band.
    """
    candidates = _get_section_candidates(_find_primary_page(structure.pages))
    total = len(candidates)
    band_of = {
        section.node_id: b
        for b, band in enumerate(bands)
        for section in (band.sections if isinstance(band, RepeatingGroup) else [band])
    }
    held = [{band_of[n.id] for n in _iter_nodes(c) if n.id in band_of} for c in candidates]

    plans: list[BoundaryPlan] = []
    for i, candidate in enumerate(candidates):
        if len(child_groups(candidate)) >= 2:
            plans.append(
                BoundaryPlan(
                    BOUNDARY_SPLIT,
                    i,
                    (candidate,),
                    "more" if len(held[i]) > 1 else "one",
                    build_split_state(candidate, i, total),
                    o5_split_question(),
                )
            )
        if i + 1 < total:
            lower = candidates[i + 1]
            plans.append(
                BoundaryPlan(
                    BOUNDARY_PAIR,
                    i,
                    (candidate, lower),
                    "same" if held[i] & held[i + 1] else "different",
                    build_pair_state(candidate, lower, i, total),
                    o5_pair_question(),
                )
            )
    return plans


def _boundary_records(
    plan: BoundaryPlan, run_label: str, response: SystemOneResponse | None, error: str | None
) -> list[ShadowRecord]:
    answer = response.answers.get(plan.decision_point) if response else None
    jev, confidence, probabilities = _noul_answer(answer, *BOUNDARY_ANSWERS[plan.decision_point])
    return [
        ShadowRecord(
            run_label=run_label,
            section_index=plan.section_index,
            section_node_id=plan.nodes[0].id,
            decision_point=plan.decision_point,
            subject=plan.nodes[-1].id,
            heuristic_answer=plan.heuristic_answer,
            jev_answer=jev,
            jev_confidence=confidence,
            probabilities=probabilities,
            agree=None if jev is None else jev == plan.heuristic_answer,
            model=response.model if response else JEV_MODEL,
            error=error,
        )
    ]


async def run_boundary_shadow(
    structure: DesignFileStructure,
    bands: list[EmailSection | RepeatingGroup],
    *,
    run_label: str,
    client: JevClient | None = None,
) -> list[ShadowRecord]:
    """Ask Jev every O5 question of one design, one request each; never mutate."""

    def items() -> Iterable[_Item]:
        for plan in plan_boundaries(structure, bands):
            records = functools.partial(_boundary_records, plan, run_label)
            yield _Item(
                plan.section_index,
                functools.partial(_Request, plan.state, plan.questions, records),
            )

    return await _run_requests(items(), run_label=run_label, client=client)
