"""Unit tests for the duplicate judge used by memory compaction."""

import pytest

from app.ai.protocols import CompletionResponse, Message
from app.core.config import get_settings
from app.memory.compaction import judge_functional_equivalence

# The longest content `MemoryCreate` accepts.
MAX_CONTENT_LENGTH = 4000


class StubProvider:
    """LLM provider that accepts only the arguments the real adapters read.

    The adapters ignore a `model=` argument, so here it is a `TypeError`.
    """

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.models: list[str] = []
        self.messages: list[Message] = []

    async def complete(
        self, messages: list[Message], *, temperature: float, model_override: str
    ) -> CompletionResponse:
        self.models.append(model_override)
        self.messages.extend(messages)
        return CompletionResponse(content=self.answer, model=model_override)


class StubRegistry:
    def __init__(self, provider: StubProvider) -> None:
        self.provider = provider

    def get_llm(self, name: str) -> StubProvider:
        assert name == get_settings().ai.provider
        return self.provider


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "expected"),
    [("YES", True), (" yes.\n", True), ("NO", False)],
)
async def test_judge_asks_the_lightweight_model(
    answer: str, expected: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai = get_settings().ai
    monkeypatch.setattr(ai, "model", "default-model")
    monkeypatch.setattr(ai, "model_lightweight", "lightweight-model")
    provider = StubProvider(answer)

    def stub_registry() -> StubRegistry:
        return StubRegistry(provider)

    monkeypatch.setattr("app.memory.compaction.get_registry", stub_registry)

    assert await judge_functional_equivalence("memory A", "memory B") is expected
    assert provider.models == ["lightweight-model"]


@pytest.mark.asyncio
async def test_judge_compares_the_full_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """Merging deletes a memory, so a difference at the very end must reach the model."""
    provider = StubProvider("NO")

    def stub_registry() -> StubRegistry:
        return StubRegistry(provider)

    monkeypatch.setattr("app.memory.compaction.get_registry", stub_registry)
    memory_a = "Outlook: use VML".rjust(MAX_CONTENT_LENGTH, "x")
    memory_b = "Gmail: never use VML".rjust(MAX_CONTENT_LENGTH, "x")

    await judge_functional_equivalence(memory_a, memory_b)

    [message] = provider.messages
    assert memory_a in message.content
    assert memory_b in message.content
