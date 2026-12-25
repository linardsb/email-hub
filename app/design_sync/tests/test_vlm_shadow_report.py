"""VLM shadow report script, driven through ``main()`` with a fake provider (no network, no key)."""

from __future__ import annotations

import functools
import importlib.util
import io
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from PIL import Image

from app.ai.multimodal import ImageBlock
from app.ai.protocols import CompletionResponse, Message
from app.ai.registry import get_registry
from app.core.config import get_settings
from app.core.resilience import CircuitBreaker
from app.design_sync.tests.jev_shadow_capture import capture_case

REPO = Path(__file__).resolve().parents[3]
LABELS = REPO / "data" / "debug" / "jev_shadow_labels.yaml"
Row = dict[str, Any]

_capture = functools.cache(capture_case)


def _o1_rows() -> list[Row]:
    data: dict[str, Any] = yaml.safe_load(LABELS.read_text())
    return [
        {"case": case, "node": node, **entry}
        for case, sections in data.items()
        for node, points in sections.items()
        for entry in points.get("o1_type", {}).values()
    ]


ROWS = [r for r in _o1_rows() if r["heuristic"] != r["jev"]]
AGREEING = {r["node"] for r in _o1_rows() if r["heuristic"] == r["jev"]}


class FakeLLM:
    """Records every call by node id; ``answer(call_number, node_id)`` replies or raises."""

    def __init__(self, answer: Callable[[int, str], CompletionResponse]) -> None:
        self.answer = answer
        self.asked: list[str] = []
        self.sent: dict[str, Message] = {}
        self.kwargs: list[dict[str, object]] = []

    async def complete(self, messages: list[Message], **kwargs: object) -> CompletionResponse:
        match = re.search(r"node_id=(.+), name=section", str(messages[0].content[-1]))
        assert match is not None
        self.asked.append(match[1])
        self.sent[match[1]] = messages[0]
        self.kwargs.append(kwargs)
        return self.answer(len(self.asked), match[1])


def _reply(node: str, section_type: str = "content", conf: float = 0.9) -> CompletionResponse:
    item = {"node_id": node, "section_type": section_type, "confidence": conf}
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    return CompletionResponse(json.dumps([item]), "claude-opus-5-5-20260901", usage)


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    path = REPO / "scripts" / "vlm_shadow_report.py"
    spec = importlib.util.spec_from_file_location("vlm_shadow_report", path)
    assert spec is not None and spec.loader is not None
    module: Any = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)  # dataclasses look their module up here
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "RESULTS", tmp_path / "results.jsonl")
    monkeypatch.setattr(module, "capture_case", _capture)
    module.real_tracked_changes = module._tracked_changes
    monkeypatch.setattr(module, "_tracked_changes", lambda: "")
    monkeypatch.setattr(get_settings().ai, "provider", "anthropic")
    monkeypatch.setattr("app.ai.registry._llm_breaker", CircuitBreaker(name="test"))
    return module


def _main(script: Any, monkeypatch: pytest.MonkeyPatch, flag: str, llm: FakeLLM) -> int:
    providers: dict[str, Any] = get_registry()._llm_providers
    for name in ("anthropic", "openai"):
        monkeypatch.setitem(providers, name, lambda: llm)
    monkeypatch.setattr(sys, "argv", ["vlm_shadow_report.py", flag])
    code: int = script.main()
    return code


# ── --run ────────────────────────────────────────────────────────


def test_run_resumes_after_a_failed_call(script: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    unusable = {3: ("banner", 0.9), 5: ("content", 95.0)}

    def failing(call: int, node: str) -> CompletionResponse:
        if call == 7:
            raise RuntimeError("API down")
        return _reply(node, *unusable.get(call, ("content", 0.9)))

    # Call 1 is the smoke call, so calls 3 and 5 are result lines 1 and 3.
    first = FakeLLM(failing)
    assert _main(script, monkeypatch, "--run", first) == 1
    kept = script.RESULTS.read_text()
    lines = [json.loads(line) for line in kept.splitlines()]
    assert len(first.asked) == 7
    assert first.asked[0] in AGREEING
    assert [r["section_node_id"] for r in lines] == first.asked[1:6]
    assert all((lines[i]["vlm"], lines[i]["confidence"]) == (None, 0.0) for i in (1, 3))
    assert "banner" in lines[1]["content"]
    assert (lines[0]["vlm"], lines[0]["confidence"]) == ("content", 0.9)
    assert (lines[0]["prompt_tokens"], lines[0]["completion_tokens"]) == (10, 5)
    assert all(k["model_override"] == "claude-opus-5-5" for k in first.kwargs)

    rerun = FakeLLM(lambda _call, node: _reply(node))
    assert _main(script, monkeypatch, "--run", rerun) == 0
    all_nodes = {r["node"] for r in ROWS}
    assert rerun.asked[0] in AGREEING
    assert sorted(rerun.asked[1:]) == sorted(all_nodes - set(first.asked[1:6]))
    final = script.RESULTS.read_text()
    assert final.startswith(kept)
    recorded = [json.loads(line)["section_node_id"] for line in final.splitlines()]
    assert len(recorded) == 37
    assert set(recorded) == all_nodes

    done = FakeLLM(lambda _call, node: _reply(node))
    assert _main(script, monkeypatch, "--run", done) == 0
    assert done.asked == []
    assert script.RESULTS.read_text() == final


def test_run_sends_the_section_crop_and_position(
    script: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = FakeLLM(lambda _call, node: _reply(node))
    assert _main(script, monkeypatch, "--run", llm) == 0
    _prompt, image, text = list(llm.sent["2833:1660"].content)
    assert "Frame 7/15" in str(text)

    debug = REPO / "data" / "debug"
    baseline = json.loads((debug / "fidelity_baseline.json").read_text())
    x, y, w, h = baseline["cases"]["5"]["sections"]["2833:1660"]["design_box"]
    expected = Image.open(debug / "5" / "reference_1x.png").crop((x, y, x + w, y + h))
    assert isinstance(image, ImageBlock)
    sent = Image.open(io.BytesIO(image.data))
    assert sent.size == (600, 346)
    assert sent.convert("RGB").tobytes() == expected.convert("RGB").tobytes()


def test_tracked_changes_ignores_only_the_results_file(
    script: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):  # set when run from a git hook
        monkeypatch.delenv(var, raising=False)
    repo = tmp_path / "repo"
    results, other = repo / "data/debug/vlm_shadow_results.jsonl", repo / "other.txt"
    results.parent.mkdir(parents=True)
    config = ("user.name=t", "user.email=t@example.com", "core.hooksPath=/dev/null")
    git = ["git", "-C", str(repo), "-c", "commit.gpgsign=false"]
    git += [arg for item in config for arg in ("-c", item)]
    for path in (results, other):
        path.write_text("one\n")
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "init"]):
        subprocess.run([*git, *args], check=True)  # noqa: S603
    monkeypatch.setattr(script, "REPO", repo)

    results.write_text("one\ntwo\n")
    assert script.real_tracked_changes() == ""
    other.write_text("changed\n")
    assert "other.txt" in script.real_tracked_changes()


@pytest.mark.parametrize("broken", ["provider", "labels", "tracked"])
def test_run_refuses_before_any_call(
    script: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, broken: str
) -> None:
    if broken == "provider":
        monkeypatch.setattr(get_settings().ai, "provider", "openai")
    elif broken == "labels":
        changed = tmp_path / "labels.yaml"
        changed.write_text(LABELS.read_text() + "# changed\n")
        monkeypatch.setattr(script, "DEFAULT_LABELS", changed)
    else:
        monkeypatch.setattr(script, "_tracked_changes", lambda: " M app/main.py")

    llm = FakeLLM(lambda _call, node: _reply(node))
    assert _main(script, monkeypatch, "--run", llm) == 1
    assert llm.asked == []
    assert not script.RESULTS.exists()


@pytest.mark.parametrize(
    ("content", "model"),
    [("I cannot classify this image.", "claude-opus-5-5"), (None, "claude-other")],
    ids=["unusable-answer", "other-model"],
)
def test_run_stops_after_a_bad_smoke_call(
    script: Any, monkeypatch: pytest.MonkeyPatch, content: str | None, model: str
) -> None:
    llm = FakeLLM(lambda _call, node: CompletionResponse(content or _reply(node).content, model))
    assert _main(script, monkeypatch, "--run", llm) == 1
    assert len(llm.asked) == 1
    assert not script.RESULTS.exists() or script.RESULTS.read_text() == ""


# ── --summary ────────────────────────────────────────────────────


_REST: Row = {
    "content": "[]",
    "model": "claude-opus-5-5",
    "prompt_tokens": 10,
    "completion_tokens": 5,
    "latency_s": 1.0,
    "crop": [600, 300],
    "commit": "d853267d",
}


def _summary(script: Any, monkeypatch: pytest.MonkeyPatch, answers: dict[str, str | None]) -> int:
    """Write one result per node in ``answers`` and run ``--summary`` on them."""
    lines = [
        dict(
            case=r["case"],
            section_node_id=r["node"],
            vlm=answers[r["node"]],
            confidence=0.0 if answers[r["node"]] is None else 0.95,
            **_REST,
        )
        for r in ROWS
        if r["node"] in answers
    ]
    script.RESULTS.write_text("".join(json.dumps(line) + "\n" for line in lines))
    llm = FakeLLM(lambda _call, node: _reply(node))
    code = _main(script, monkeypatch, "--summary", llm)
    assert llm.asked == []
    return code


def test_summary_vlm_always_right(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _summary(script, monkeypatch, {r["node"]: r["label"] for r in ROWS}) == 0
    out = capsys.readouterr().out
    assert "Rule result: wire in" in out
    assert "Versus Jev: better" in out
    assert all(count in out for count in ("24/24", "20/24", "13/13"))


def test_summary_vlm_equal_to_jev(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _summary(script, monkeypatch, {r["node"]: r["jev"] for r in ROWS}) == 0
    out = capsys.readouterr().out
    assert "Rule result: wire in" not in out
    assert 'Versus Jev: no better (ticket\'s "wrong if" is met)' in out
    assert out.count("20/24") >= 2  # VLM and Jev
    assert "0/13" in out


def test_summary_needs_every_row(
    script: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    answers = {r["node"]: r["label"] for r in ROWS[1:]}
    assert _summary(script, monkeypatch, answers) == 1
    assert re.search(r"\b1\b", capsys.readouterr().err.replace(str(tmp_path), ""))


def test_summary_counts_null_as_wrong(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers: dict[str, str | None] = {r["node"]: r["label"] for r in ROWS}
    answers[next(r["node"] for r in ROWS if r["heuristic"] != r["label"])] = None
    assert _summary(script, monkeypatch, answers) == 0
    out = capsys.readouterr().out
    assert "23/24" in out
    assert "13/13" in out
