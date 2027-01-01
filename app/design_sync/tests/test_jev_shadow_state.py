"""Jev shadow state serializer on real fixtures (plan T5).

Fixture ids, all in the normalised tree of the tracked ``data/debug`` cases:

- R1 Starbucks case 6, section ``2833:1475`` (heuristic ``social`` / ``social-icons``):
  holds a node named ``mj-social`` and the legal ``Ref: 26-6-NWSL-3-0-0-EM-SR-NA-…`` text.
- R2 slate case 9, section ``2833:2117``: IMAGE ``2833:2126`` "afterIcon" (24x24)
  inside the ``mj-button`` FRAME ``2833:2123``.
- R3 maap case 5, sections ``2833:1643`` and ``2833:1650`` (heuristic ``hero`` /
  ``hero-block``): ``Sub-Headline`` text plus the product image.

A missing id is fixture drift and fails loudly; the fixtures are tracked.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

import pytest

from app.design_sync.jev_shadow import state as state_mod
from app.design_sync.jev_shadow.shadow import RolePlan, index_nodes, plan_boundaries, plan_o4
from app.design_sync.jev_shadow.state import SectionState, build_section_state
from app.design_sync.protocol import DesignNode, DesignNodeType, StyleRun
from app.design_sync.tests.jev_shadow_capture import CapturedCase, capture_case

_CASES = ("5", "6", "7", "8", "9", "10")
_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
_PX_RE = re.compile(r"\d+(\.\d+)?\s*px")


@pytest.fixture(scope="module")
def cases() -> dict[str, CapturedCase]:
    return {c: capture_case(c) for c in (*_CASES, "reframe")}


def _state_for(case: CapturedCase, section_node_id: str) -> SectionState:
    nodes = index_nodes(case.structure)
    for i, match in enumerate(case.matches):
        if match.section.node_id == section_node_id:
            return build_section_state(match.section, nodes[section_node_id], i, len(case.matches))
    raise AssertionError(f"section {section_node_id} not in case {case.case_id} matches")


def _node(st: SectionState, figma_id: str) -> dict[str, Any]:
    short = st.short_id(figma_id)
    assert short is not None, f"node {figma_id} missing from state"
    nodes: list[dict[str, Any]] = st.state["nodes"]  # type: ignore[assignment]
    return next(n for n in nodes if n["id"] == short)


def _nodes(st: SectionState) -> list[dict[str, Any]]:
    return st.state["nodes"]  # type: ignore[return-value]


def test_r1_social_section_keeps_social_name_and_legal_text(
    cases: dict[str, CapturedCase],
) -> None:
    st = _state_for(cases["6"], "2833:1475")
    assert any(n["name"] == "mj-social" for n in _nodes(st))
    texts = [n.get("text", "") for n in _nodes(st)]
    assert any(t.startswith("Ref: 26-6-NWSL-3-0-0-EM-SR-NA-") for t in texts)


def test_r2_slate_after_icon_is_inside_button_and_icon_sized(
    cases: dict[str, CapturedCase],
) -> None:
    st = _state_for(cases["9"], "2833:2117")
    icon = _node(st, "2833:2126")
    assert icon["inside_button"] is True
    assert icon["size"] == "icon-sized"
    assert icon["type"] == "image"
    # ``mj-button`` sits inside the button-shaped ``mj-button-Frame`` wrapper;
    # the body text next to it (``mj-text`` 2833:2121) does not.
    assert _node(st, "2833:2123")["inside_button"] is True
    assert _node(st, "2833:2121")["inside_button"] is False


@pytest.mark.parametrize("section_id", ["2833:1643", "2833:1650"])
def test_r3_maap_hero_carries_subheadline_and_bucketed_image(
    cases: dict[str, CapturedCase], section_id: str
) -> None:
    st = _state_for(cases["5"], section_id)
    sub = [n for n in _nodes(st) if n["type"] == "text" and n["name"] == "Sub-Headline"]
    assert sub, "Sub-Headline text missing"
    assert any(n["text"].startswith("MAAP x KASK Protone Icon") for n in sub)
    assert all(n["size"] != "unknown" and n["role"] for n in sub)
    images = [n for n in _nodes(st) if n["type"] in ("image", "vector", "instance")]
    assert images
    assert all(n["size"] in {"icon-sized", "small", "half-width", "full-width"} for n in images)


def _expected_counts(case: CapturedCase, index: int, node: DesignNode) -> dict[str, int]:
    section = case.matches[index].section
    return {
        "texts": len(section.texts),
        "headings": len([t for t in section.texts if t.is_heading]),
        "images": len(section.images),
        "icon_sized_images": len(
            [
                i
                for i in section.images
                if i.width is not None and i.height is not None and max(i.width, i.height) <= 64
            ]
        ),
        "buttons": len(section.buttons),
        "direct_children": len([c for c in node.children if c.visible]),
    }


@pytest.mark.parametrize("case_id", _CASES)
def test_no_hex_no_px_and_counts_match(cases: dict[str, CapturedCase], case_id: str) -> None:
    case = cases[case_id]
    nodes = index_nodes(case.structure)
    for i, match in enumerate(case.matches):
        node = nodes[match.section.node_id]
        st = build_section_state(match.section, node, i, len(case.matches))
        dumped = json.dumps(st.state)
        assert _HEX_RE.search(dumped) is None, f"hex in section {i}"
        assert _PX_RE.search(dumped) is None, f"px in section {i}"
        counts: dict[str, int] = st.state["counts"]  # type: ignore[assignment]
        expected = _expected_counts(case, i, node)
        assert {k: counts[k] for k in expected} == expected
        assert counts["nodes_inside_buttons"] == sum(1 for n in _nodes(st) if n["inside_button"])
        assert set(st.ids) == {n["id"] for n in _nodes(st)}


def test_truncation_keeps_shallowest_nodes(
    cases: dict[str, CapturedCase], monkeypatch: pytest.MonkeyPatch
) -> None:
    case = cases["10"]
    nodes = index_nodes(case.structure)
    sizes = [
        (len(state_mod._walk(nodes[m.section.node_id])), i) for i, m in enumerate(case.matches)
    ]
    full_size, idx = max(sizes)
    assert full_size > 20
    match = case.matches[idx]
    monkeypatch.setattr(state_mod, "MAX_STATE_NODES", 20)
    st = build_section_state(match.section, nodes[match.section.node_id], idx, len(case.matches))
    kept = _nodes(st)
    assert st.state["truncated"] is True
    assert len(kept) == 20
    dropped_min_depth = min(
        d
        for n, d, _ in state_mod._walk(nodes[match.section.node_id])
        if n.id not in st.ids.values()
    )
    assert max(n["depth"] for n in kept) <= dropped_min_depth


# ── Text and surface roles (O4) ──────────────────────────────────

_ROLE_ITEM_KEYS = {
    "text": "id type text size weight uppercase words on",
    "filled frame": "id type width height rounded background covered_by_image holds on",
}
_O4_CASES = ("5", "6", "7", "9", "10", "reframe")


def _role_plans(case: CapturedCase) -> dict[str, RolePlan]:
    plans = plan_o4(case.structure, case.matches)
    return {p.match.section.node_id: p for p in plans if isinstance(p, RolePlan)}


def _asked_items(plan: RolePlan) -> dict[str, dict[str, Any]]:
    """The state item behind each question, by Figma node id."""
    items: list[dict[str, Any]] = plan.state["items"]  # type: ignore[assignment]
    by_id = {item["id"]: item for item in items}
    asked = zip(plan.heuristics, plan.questions, strict=True)
    return {fid: by_id[qid.rsplit("_", 1)[1]] for fid, qid in asked}


@pytest.mark.parametrize("case_id", _O4_CASES)
def test_role_states_carry_text_and_no_ids_names_values_or_decisions(
    cases: dict[str, CapturedCase], case_id: str
) -> None:
    case = cases[case_id]
    node_ids = set(index_nodes(case.structure))
    for plan in plan_o4(case.structure, case.matches):
        sent: list[object] = [plan.questions]  # O3 asks on a state that does hold layer names
        if isinstance(plan, RolePlan):
            state: dict[str, Any] = plan.state
            sent.append(state)
            # The whole key list, so a converter decision (is_heading, role, …) cannot slip in.
            assert set(state) == {"note", "section", "items"}
            assert set(state["section"]) == {"position", "width", "height"}
            for item in state["items"]:
                assert " ".join(item) == _ROLE_ITEM_KEYS[item["type"]]
            asked = _asked_items(plan)
            for text in plan.match.section.texts:
                item = asked[text.node_id]
                assert item["text"][:20] == " ".join(text.content.split())[:20]
                instructions = plan.questions[f"o4_text_{item['id']}"]["instructions"]
                assert f'"{item["text"]}"' in str(instructions)
        dumped = json.dumps(sent, ensure_ascii=False)
        assert not [i for i in node_ids if i in dumped]
        assert "mj-" not in dumped
        assert _HEX_RE.search(dumped) is None
        assert _PX_RE.search(dumped) is None


@pytest.mark.parametrize(
    ("case_id", "section_id", "node_id", "expected"),
    [
        # Base style 12 regular; its runs draw every character at 20 and the first 12 bold.
        ("9", "2833:2089", "2833:2096", {"size": "medium", "weight": "partly bold"}),
        # A divider: its only leaf is a VECTOR without area.
        ("9", "2833:2127", "2833:2127", {"holds": "0 texts, 0 images, 1 line"}),
        # A fill nobody sees: one picture of the frame's own size lies on it.
        ("5", "2833:1624", "2833:1624", {"width": "edge to edge", "covered_by_image": True}),
        # A 560-wide white card on the green of a 600-wide email.
        (
            "7",
            "2833:1946",
            "2833:1946",
            {"width": "wide but inset", "background": "different", "covered_by_image": False},
        ),
        # The count is the whole text's, not the excerpt's.
        ("reframe", "2833:1603", "2833:1606", {"words": 223}),
    ],
    ids=["style-runs", "rule-line", "covered", "inset-card", "long-legal"],
)
def test_role_state_describes_what_is_drawn(
    cases: dict[str, CapturedCase],
    case_id: str,
    section_id: str,
    node_id: str,
    expected: dict[str, object],
) -> None:
    item = _asked_items(_role_plans(cases[case_id])[section_id])[node_id]
    assert {k: item[k] for k in expected} == expected
    if "words" in expected:
        assert item["text"].endswith("…")


@pytest.mark.parametrize(
    ("node_weight", "bold", "run_weight", "want"),
    [
        (400, False, 600, "bold"),
        (700, False, 400, "regular"),
        (400, True, None, "bold"),
        (700, False, None, "regular"),
    ],
    ids=["run-600", "run-400", "no-weight-bold", "no-weight-not-bold"],
)
def test_text_weight_follows_the_run(
    node_weight: int, bold: bool, run_weight: int | None, want: str
) -> None:
    """A run's numeric weight decides; without one its ``bold`` does."""
    run = StyleRun(0, 5, bold=bold, font_weight=run_weight)
    node = DesignNode(
        id="t-1",
        name="Text",
        type=DesignNodeType.TEXT,
        text_content="Hello",
        font_size=16.0,
        font_weight=node_weight,
        style_runs=(run,),
    )
    assert state_mod._text_style(node)[1] == want


def test_o3_option_sizes_are_the_drawn_ones(cases: dict[str, CapturedCase]) -> None:
    case = cases["9"]
    section = next(m.section for m in case.matches if m.section.node_id == "2833:2089")
    node = index_nodes(case.structure)["2833:2089"]
    # The base style says "small"; the style runs draw it at 20.
    assert state_mod.candidate_descriptions(section, node)["2833:2096"].endswith("(medium)")


def test_role_state_shows_button_labels_without_asking_them(
    cases: dict[str, CapturedCase],
) -> None:
    shown: list[str] = []
    for plan in (p for c in _O4_CASES for p in _role_plans(cases[c]).values()):
        asked = [item["id"] for item in _asked_items(plan).values()]
        items: list[dict[str, Any]] = plan.state["items"]  # type: ignore[assignment]
        labels = [i["text"] for i in items if i["id"] not in asked]
        assert labels == [b.text for b in plan.match.section.buttons]
        shown += labels
    assert shown


@pytest.mark.parametrize("case_id", _O4_CASES)
def test_role_state_does_not_depend_on_the_converters_answers(
    cases: dict[str, CapturedCase], case_id: str
) -> None:
    case = cases[case_id]
    changed = [
        replace(
            m,
            section=replace(
                m.section,
                texts=[replace(t, is_heading=not t.is_heading) for t in m.section.texts],
                inner_bg=None if m.section.inner_bg else "#FFFFFF",
                buttons=[],
            ),
        )
        for m in case.matches
    ]
    before, after = _role_plans(case), _role_plans(replace(case, matches=changed))
    assert [p.heuristics for p in before.values()] != [p.heuristics for p in after.values()]
    for section_id, plan in before.items():
        assert after[section_id].state == plan.state
        assert after[section_id].questions == plan.questions


# ── Section candidates (O5) ──────────────────────────────────────


@pytest.mark.parametrize("case_id", ["5", "6", "9"])
def test_boundary_states_carry_text_and_no_ids_names_or_values(
    cases: dict[str, CapturedCase], case_id: str
) -> None:
    case = cases[case_id]
    ids = set(index_nodes(case.structure))
    for plan in plan_boundaries(case.structure, case.bands):
        dumped = json.dumps(plan.state, ensure_ascii=False)
        assert not [i for i in ids if i in dumped]
        assert "mj-" not in dumped
        assert _HEX_RE.search(dumped) is None
        assert _PX_RE.search(dumped) is None
        for node in plan.nodes:
            for n, _depth, _inside in state_mod._walk(node):
                if n.text_content:
                    excerpt = json.dumps(n.text_content[:20], ensure_ascii=False).strip('"')
                    assert excerpt in dumped


def _groups(case: CapturedCase, candidate_id: str) -> list[dict[str, Any]]:
    node = index_nodes(case.structure)[candidate_id]
    part: dict[str, list[dict[str, Any]]] = state_mod.build_split_state(node, 0, 1)["part"]  # type: ignore[assignment]
    return part["groups"]


@pytest.mark.parametrize(
    ("case_id", "candidate_id", "arrangement"),
    [
        ("6", "2833:1453", "beside previous"),  # four icon columns in one row
        ("6", "2833:1440", "beside previous"),  # two cards whose tops are 6 apart
        ("10", "2833:1141", "below previous"),
        ("7", "2833:1941", "below previous"),  # stacked cards that overlap by float rounding
    ],
)
def test_boundary_state_arrangement(
    cases: dict[str, CapturedCase], case_id: str, candidate_id: str, arrangement: str
) -> None:
    first, *rest = _groups(cases[case_id], candidate_id)
    assert "arrangement" not in first
    assert rest and {g["arrangement"] for g in rest} == {arrangement}


def test_boundary_state_background_uses_the_surface_a_group_sits_on(
    cases: dict[str, CapturedCase],
) -> None:
    # Heading, card, gap, card, … on lime: white cards differ from the unfilled gaps between them.
    cards = _groups(cases["7"], "2833:1941")
    assert {g["background"] for g in cards[1:]} == {"different"}
    assert {g["background"] for g in _groups(cases["10"], "2833:1141")[1:]} == {"same"}
