"""CE-22 design_sync MCP tools: convert_case, score_section, extract_design."""
# mypy: disable-error-code="attr-defined,unused-ignore"
# pyright: reportPrivateUsage=false, reportUnknownMemberType=false, reportUnknownVariableType=false

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from app.design_sync import fidelity_gate
from app.design_sync.diagnose import convert, extract
from app.design_sync.exceptions import SyncFailedError
from app.design_sync.tests.test_diagnose_convert import (
    _fake_render,  # pyright: ignore[reportPrivateUsage]
)
from app.mcp import server
from app.mcp.config import DEFAULT_OFF_TOOLS
from app.mcp.tools import design_sync
from app.mcp.tools.design_sync import register_design_sync_tools

_FIGMA_URL = "https://www.figma.com/design/ABCdef123/x"


def _tool(name: str) -> Callable[..., Awaitable[str]]:
    mcp = FastMCP("test")
    register_design_sync_tools(mcp)
    return mcp._tool_manager._tools[name].fn  # type: ignore[no-any-return]


def _in_process_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[list[str]]:
    """Run the convert CLI in-process, record argv, send output under ``tmp_path``."""
    calls: list[list[str]] = []
    monkeypatch.delenv("FIDELITY_IMAGE", raising=False)
    monkeypatch.chdir(fidelity_gate.REPO)
    monkeypatch.setattr(convert, "DEFAULT_OUT", tmp_path)
    _fake_render(monkeypatch)

    async def fake_run_cli(argv: list[str], timeout_s: float) -> tuple[int | None, str]:
        calls.append(argv)

        def run() -> tuple[int | None, str]:
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = convert.main(argv[3:])
            return rc, err.getvalue()

        return await asyncio.to_thread(run)

    monkeypatch.setattr(design_sync, "_run_cli", fake_run_cli)
    return calls


class TestRegistry:
    def test_scopes_and_descriptions(self) -> None:
        """T4: names, scope markers, descriptions of at least 30 words."""
        mcp = FastMCP("test")
        register_design_sync_tools(mcp)
        tools = mcp._tool_manager._tools
        assert DEFAULT_OFF_TOOLS <= set(tools)
        assert {"convert_case", "score_section", "extract_design"} <= set(tools)
        for name, tool in tools.items():
            expected = "write" if name == "extract_design" else "read"
            assert server._scope_marker_of(tool.fn) == expected, name
            assert len(tool.description.split()) >= 30, name


class TestConvertTools:
    @pytest.mark.anyio
    async def test_convert_case_rows_and_paths(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T5: rows, existing paths, crop naming, no image bytes."""
        _in_process_cli(monkeypatch, tmp_path)
        raw = await _tool("convert_case")(case="9", ctx=MagicMock())
        assert "iVBOR" not in raw
        payload: dict[str, Any] = json.loads(raw)
        rows = payload["sections"]
        assert len(rows) == 10
        assert (rows[4]["section"], rows[4]["node_id"], rows[4]["template"]) == (
            "section_4",
            "2833:2109",
            "col-icon",
        )
        assert set(payload["files"]) >= {"html", "render", "composite", "report"}
        for rel in payload["files"].values():
            assert not Path(rel).is_absolute(), rel
            assert (fidelity_gate.REPO / rel).exists(), rel
        assert payload["crops"]["2833:2109"].endswith("crops/9/2833_2109.png")
        for rel in payload["crops"].values():
            assert not Path(rel).is_absolute(), rel
            assert (fidelity_gate.REPO / rel).exists(), rel

    @pytest.mark.anyio
    async def test_score_section_one_row_and_argv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T6: one row, crop exists, argv carries --section."""
        calls = _in_process_cli(monkeypatch, tmp_path)
        payload: dict[str, Any] = json.loads(
            await _tool("score_section")(case="9", section=4, ctx=MagicMock())
        )
        assert payload["case"] == "9"
        assert payload["section"]["section"] == "section_4"
        assert (fidelity_gate.REPO / payload["crop"]).exists()
        assert (fidelity_gate.REPO / payload["report"]).exists()
        assert calls[0][:3] == [sys.executable, "-m", "app.design_sync.diagnose.convert"]
        assert calls[0][-2:] == ["--section", "4"]

    @pytest.mark.anyio
    async def test_score_section_out_of_range_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T7: CLI exit 2 becomes a refusal and leaves no sections.json."""
        _in_process_cli(monkeypatch, tmp_path)
        result = await _tool("score_section")(case="9", section=10, ctx=MagicMock())
        assert result.startswith("refused:")
        assert "no section 10, use 0 to 9" in result
        assert not list(tmp_path.rglob("sections.json"))

    @pytest.mark.anyio
    async def test_convert_case_traversal_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T8: a case name that escapes the debug directory is refused."""
        _in_process_cli(monkeypatch, tmp_path)
        result = await _tool("convert_case")(case="../9", ctx=MagicMock())
        assert result.startswith("refused:")
        assert str(fidelity_gate.REPO) not in result

    @pytest.mark.anyio
    async def test_convert_case_path_alias_leaves_fixture_untouched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A path alias of case 9 must not make the out dir climb out of DEFAULT_OUT."""
        _in_process_cli(monkeypatch, tmp_path)
        # Same geometry as .tmpscratch/convert: two levels, so "../../data/debug/9"
        # would land on tmp_path/data/debug/9 if the case name were joined into the out dir.
        monkeypatch.setattr(convert, "DEFAULT_OUT", tmp_path / "a" / "b")
        await _tool("convert_case")(case="../../data/debug/9", ctx=MagicMock())
        assert not (tmp_path / "data").exists()


class TestRunCli:
    @pytest.mark.anyio
    async def test_timeout_kills_child(self) -> None:
        """T9: a child that outlives the timeout yields (None, "")."""
        start = time.monotonic()
        result = await design_sync._run_cli(
            [sys.executable, "-c", "import time; time.sleep(5)"], 0.2
        )
        assert result == (None, "")
        assert time.monotonic() - start < 2


class TestExtractDesign:
    @pytest.mark.anyio
    async def test_missing_token_no_network(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """T10: no FIGMA_TOKEN returns a failure message without any HTTP call."""
        monkeypatch.delenv("FIGMA_TOKEN", raising=False)

        def no_network(*_a: object, **_k: object) -> None:
            raise AssertionError("network used")

        monkeypatch.setattr(extract, "_fetch_figma_json", no_network)
        result = await _tool("extract_design")(figma_url=_FIGMA_URL, node_id="1-2", ctx=MagicMock())
        assert result == "extract failed: FIGMA_TOKEN is not set"

    @pytest.mark.anyio
    async def test_bad_link_is_a_user_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A link with no file key is reported to the caller, not as an internal error."""
        monkeypatch.setenv("FIGMA_TOKEN", "tok")
        result = await _tool("extract_design")(
            figma_url="https://www.figma.com/proto/ABCdef123/x", node_id="1-2", ctx=MagicMock()
        )
        assert result.startswith("extract failed: Could not extract file key")
        assert "figma.com/design/" in result

    @pytest.mark.anyio
    async def test_calls_extract_with_key_and_node(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The tool runs diagnose.extract for the link's file key and node, and lists its files."""
        monkeypatch.setenv("FIGMA_TOKEN", "tok")
        calls: list[tuple[str, str, str | None]] = []

        async def fake_extract(file_key: str, token: str, *, node_id: str | None = None) -> Path:
            calls.append((file_key, token, node_id))
            (tmp_path / "structure.json").write_text("{}")
            return tmp_path

        monkeypatch.setattr(extract, "extract", fake_extract)
        raw = await _tool("extract_design")(figma_url=_FIGMA_URL, node_id="1-2", ctx=MagicMock())
        payload: dict[str, Any] = json.loads(raw)
        assert calls == [("ABCdef123", "tok", "1-2")]  # pragma: allowlist secret
        assert payload["files"] == ["structure.json"]
        assert not Path(payload["out_dir"]).is_absolute()

    @pytest.mark.anyio
    async def test_fetch_403_raises_sync_failed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """T11: Figma 403 raises SyncFailedError instead of exiting the process."""
        real = httpx.AsyncClient

        def forbidden(*_a: object, **kwargs: Any) -> httpx.AsyncClient:
            kwargs["transport"] = httpx.MockTransport(lambda _r: httpx.Response(403))
            return real(**kwargs)

        monkeypatch.setattr(extract.httpx, "AsyncClient", forbidden)
        with pytest.raises(SyncFailedError):
            await extract._fetch_figma_json("ABCdef123", "tok")  # pragma: allowlist secret

    def test_main_exits_1_on_sync_failed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T12: the CLI still exits 1 when the fetch raises SyncFailedError."""
        monkeypatch.setenv("FIGMA_TOKEN", "tok")

        async def boom(*_a: object, **_k: object) -> dict[str, Any]:
            raise SyncFailedError("denied")

        monkeypatch.setattr(extract, "_fetch_figma_json", boom)
        with pytest.raises(SystemExit) as exc:
            extract.main(["--figma-url", _FIGMA_URL, "--output-dir", str(tmp_path)])
        assert exc.value.code == 1
