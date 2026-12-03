"""CE-5 (#423): which Figma file ``scripts/export-case-assets.py`` reads per case,
and how it takes ``FIGMA_TOKEN``. No test reaches the network."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml


@pytest.fixture
def script() -> Any:
    path = Path(__file__).resolve().parents[3] / "scripts" / "export-case-assets.py"
    spec = importlib.util.spec_from_file_location("export_case_assets", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _case_dir(tmp_path: Path, **manifest: object) -> Path:
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump({"name": "n", **manifest}))
    return tmp_path


class TestFileKey:
    def test_manifest_key_used(self, script: Any, tmp_path: Path) -> None:
        key = "FknyKhH195uM0ovPlOYFbS"
        assert script.file_key(_case_dir(tmp_path, figma_file=key)) == key
        assert script.file_key(_case_dir(tmp_path, figma_file=key, held_out=True)) == key

    def test_no_manifest_falls_back(self, script: Any, tmp_path: Path) -> None:
        assert script.file_key(tmp_path) == script.FILE_KEY

    def test_manifest_without_key_falls_back(self, script: Any, tmp_path: Path) -> None:
        assert script.file_key(_case_dir(tmp_path)) == script.FILE_KEY
        assert script.file_key(_case_dir(tmp_path, held_out=False)) == script.FILE_KEY

    @pytest.mark.parametrize("extra", [{}, {"figma_file": None}, {"figma_file": ""}])
    def test_held_out_without_key_exits(
        self, script: Any, tmp_path: Path, extra: dict[str, object]
    ) -> None:
        with pytest.raises(SystemExit, match="figma_file"):
            script.file_key(_case_dir(tmp_path, held_out=True, **extra))

    @pytest.mark.parametrize(
        "key",
        [
            "../../v1/me",
            "abc/def",
            "abc?ids=1",
            "abc\n",
            "abc ",
            " abc",
            " ",
            "https://www.figma.com/design/abc",
            "abc:1",
            12345,  # an unquoted all-digit key is a YAML int
        ],
    )
    @pytest.mark.parametrize("held_out", [True, False])
    def test_malformed_key_exits(
        self, script: Any, tmp_path: Path, key: object, held_out: bool
    ) -> None:
        case_dir = _case_dir(tmp_path, figma_file=key, held_out=held_out)
        loaded = yaml.safe_load((case_dir / "manifest.yaml").read_text())
        assert loaded["figma_file"] == key  # YAML kept the whitespace
        with pytest.raises(SystemExit, match="figma_file"):
            script.file_key(case_dir)


class TestMainToken:
    @staticmethod
    def _run(script: Any, monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, str]]) -> None:
        def fake_export(token: str, case: str) -> int:
            calls.append((token, case))
            return 0

        monkeypatch.setattr(script, "export_case", fake_export)
        monkeypatch.setattr(sys, "argv", ["export-case-assets.py", "11"])
        script.main()

    @pytest.mark.parametrize("raw", ["figd_x", " figd_x", "figd_x\n", "\t figd_x \r\n"])
    def test_token_stripped(self, script: Any, monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
        monkeypatch.setenv("FIGMA_TOKEN", raw)
        calls: list[tuple[str, str]] = []
        self._run(script, monkeypatch, calls)
        assert calls == [("figd_x", "11")]

    @pytest.mark.parametrize("raw", [None, "", " ", "\n", " \t\r\n"])
    def test_blank_token_exits(
        self, script: Any, monkeypatch: pytest.MonkeyPatch, raw: str | None
    ) -> None:
        if raw is None:
            monkeypatch.delenv("FIGMA_TOKEN", raising=False)
        else:
            monkeypatch.setenv("FIGMA_TOKEN", raw)
        calls: list[tuple[str, str]] = []
        with pytest.raises(SystemExit, match="FIGMA_TOKEN"):
            self._run(script, monkeypatch, calls)
        assert calls == []
