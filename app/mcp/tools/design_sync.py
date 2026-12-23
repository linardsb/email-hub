"""Design sync tools: convert, look, change and re-score one design section (CE-22, #441).

``convert_case`` and ``score_section`` run the CE-21 command
(``python -m app.design_sync.diagnose.convert``) in a child process, so every call
converts the code on disk at that moment: the server's own imports of the converter
and its templates would score the code as it was when the server started.
Docs: ``docs/fidelity-gate.md`` (Converting one case).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp.server.fastmcp import FastMCP

from app.core.config import get_settings
from app.core.logging import get_logger
from app.mcp import MCPContext
from app.mcp.auth import require_scope

if TYPE_CHECKING:
    from app.design_sync.diagnose.convert import CaseFiles, CaseReport

logger = get_logger(__name__)

_REFUSAL_PREFIX = "convert: "  # the CLI's stderr line when it exits 2


async def _run_cli(argv: list[str], timeout_s: float) -> tuple[int | None, str]:
    """Run ``argv`` from the repo root: ``(exit code, stderr)``, or ``(None, "")`` on timeout.

    The child is killed on timeout or cancellation; a Chromium it launched exits when its
    pipe to the child closes.
    """
    from app.design_sync import fidelity_gate

    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=fidelity_gate.REPO,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout_s)
    except TimeoutError:
        return None, ""
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return proc.returncode, stderr.decode(errors="replace")


async def _convert(case: str, section: int | None) -> tuple[CaseReport, CaseFiles] | str:
    """Run the convert command; the report and its files, or a message for the caller."""
    from app.design_sync import fidelity_gate
    from app.design_sync.diagnose.convert import CaseFiles, CaseReport

    # The command validates the case and writes to its default directory, named from the
    # validated case. The case path is relative, so refusals carry no server path, and
    # starts with "./", so it is never read as an option.
    files = CaseFiles.default(case)
    argv = [
        sys.executable,
        "-m",
        "app.design_sync.diagnose.convert",
        f"./{_rel(fidelity_gate.DEBUG_DIR / case)}",
    ]
    if section is not None:
        argv += ["--section", str(section)]
    timeout_s = get_settings().mcp.tool_timeout_s
    code, stderr = await _run_cli(argv, timeout_s)
    if code == 0:
        return CaseReport.model_validate_json(files.report.read_text(encoding="utf-8")), files
    if code is None:
        return f"timed out after {timeout_s}s"
    lines = stderr.strip().splitlines()
    refusals = [
        line.removeprefix(_REFUSAL_PREFIX) for line in lines if line.startswith(_REFUSAL_PREFIX)
    ]
    if code == 2 and refusals:
        return f"refused: {refusals[-1]}"
    logger.error(
        "mcp.tool_error", command="diagnose.convert", case=case, returncode=code, stderr=lines[-20:]
    )
    return "Conversion failed due to an internal error."


def _rel(path: Path) -> str:
    """``path`` relative to the repo root, so payloads carry no private absolute paths."""
    from app.design_sync import fidelity_gate

    return os.path.relpath(path, fidelity_gate.REPO)


def register_design_sync_tools(mcp: FastMCP) -> None:
    """Register design sync tools."""

    @mcp.tool()
    @require_scope("read")
    async def convert_case(case: str, ctx: MCPContext, section: int | None = None) -> str:
        """Convert, render and score one design case under data/debug/<case> (for example "9") \
with the fidelity gate's own convert, render and score steps, and write out.html, render.png, \
composite.png, sections.json and one design/render crop pair per scored section.

Each call reads the converter code on disk, so after editing app/design_sync/ call it again \
without restarting the server. Scores are fidelity gate scores (0 to 1, higher is closer to the \
design) and compare only with runs whose `environment` is the same. Returns JSON: the \
sections.json content (`sections` rows with section, node_id, template, confidence, score, \
diagnostics), `files` paths and `crops` paths keyed by node id, relative to the repo root. \
No image bytes: open the PNG paths to look. `section` (0-based marker number) keeps one row.

Rows and diagnostics omit the low-slot-fill warning (logged only as \
design_sync.low_slot_fill_rate), and the dropped shadow/blur warning carries no node id."""
        try:
            converted = await _convert(case, section)
            if isinstance(converted, str):
                return converted
            report, files = converted
            payload: dict[str, Any] = report.model_dump(mode="json")
            payload["files"] = {
                "html": _rel(files.html),
                "render": _rel(files.render),
                "composite": _rel(files.composite),
                "report": _rel(files.report),
            }
            payload["crops"] = {
                row.node_id: _rel(files.crop(report.case, row.node_id))
                for row in report.sections
                if row.score is not None
            }
            return json.dumps(payload, indent=1)
        except Exception:
            logger.exception("mcp.tool_error", tool="convert_case")
            return "Conversion failed due to an internal error."

    @mcp.tool()
    @require_scope("read")
    async def score_section(case: str, section: int, ctx: MCPContext) -> str:
        """Re-score one section of a design case under data/debug/<case>: converts, renders \
and scores the whole case from the code on disk with the fidelity gate's own steps, and \
returns JSON with that section's row (section, node_id, template, confidence, score, \
diagnostics), the path of its design/render crop pair (null when the gate skipped the \
section), the sections.json path and the `environment`. `section` is the 0-based number in \
the marker section_<n>.

Use it for a quick look at the target section after a change. Before keeping a change, call \
convert_case and check that no other section dropped. Scores compare only with runs in the \
same `environment`."""
        try:
            converted = await _convert(case, section)
            if isinstance(converted, str):
                return converted
            report, files = converted
            # By name: another call on this case may have rewritten sections.json since.
            row = {r.section: r for r in report.sections}[f"section_{section}"]
            crop = files.crop(report.case, row.node_id) if row.score is not None else None
            payload = {
                "case": report.case,
                "environment": report.environment.model_dump(mode="json"),
                "section": row.model_dump(mode="json"),
                "crop": _rel(crop) if crop is not None else None,
                "report": _rel(files.report),
            }
            return json.dumps(payload, indent=1)
        except Exception:
            logger.exception("mcp.tool_error", tool="score_section")
            return "Section scoring failed due to an internal error."

    @mcp.tool()
    @require_scope("write")
    async def extract_design(figma_url: str, node_id: str, ctx: MCPContext) -> str:
        """Fetch one Figma frame and write its raw JSON, structure.json, tokens.json, a \
design.png export and a diagnostic report.json into data/debug/<file_key[:12]>/, the same \
as `python -m app.design_sync.diagnose.extract --figma-url ... --node-id ...`.

Off unless MCP__TOOL_ALLOWLIST names extract_design exactly. Needs FIGMA_TOKEN in the server's \
environment. Spends Figma API calls: a node fetch, an image export and, when that directory has \
no cached tokens.json, a full-file fetch. The output becomes a case that convert_case accepts \
only after the "Adding a case" steps in docs/fidelity-gate.md (manifest.yaml, reference_1x.png). \
Returns JSON with the output directory and the file names in it."""
        from app.design_sync.diagnose.extract import credentials_from_url, extract
        from app.design_sync.exceptions import SyncFailedError

        try:
            file_key, token = credentials_from_url(figma_url)
            out = await extract(file_key, token, node_id=node_id)
            payload = {"out_dir": _rel(out), "files": sorted(p.name for p in out.iterdir())}
            return json.dumps(payload, indent=1)
        except SyncFailedError as exc:
            return f"extract failed: {exc}"
        except Exception:
            logger.exception("mcp.tool_error", tool="extract_design")
            return "Extract failed due to an internal error."
