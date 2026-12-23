# CE-22: design_sync MCP tools for an agent fix loop (#441)

PIV loop: this plan follows `piv-plan-implementation`. The build follows `piv-implement`, then `piv-validate`. Factory-owned steps (branch, commit, PR, report files) are skipped.

Base: main @ 1ff9dcde. CE-21 (#550) and the stdio fix (#554, closes #553) have both landed, so stdio tool calls work at `MCP__STDIO_SCOPE=read` (`app/mcp/tests/test_stdio.py`).

Option chosen: **subprocess-cli** (over "smallest", which scores stale code after an edit, and "complete", which is a converter change of its own).

## Goal

An agent connected to the hub MCP server runs convert, look, change and re-score on one design section. `convert_case` and `score_section` run the CE-21 command in a child process and return paths plus the JSON rows. `extract_design` wraps `diagnose.extract` and is hidden unless an operator names it exactly in `MCP__TOOL_ALLOWLIST`. The `converter-fix` skill gains the loop.

## Decisions

| # | Decision |
|---|---|
| D1 | The convert tools spawn `python -m app.design_sync.diagnose.convert`; no in-process `convert_case`. The server imports converter code and templates once, so an in-process call after an edit scores the old code. The child also keeps CE-21's `asyncio.run` and Chromium out of the server's event loop. |
| D2 | Default-off lives in `app/mcp/config.py` as `DEFAULT_OFF_TOOLS = frozenset({"extract_design"})`. `is_tool_allowed` returns True for such a name only when the allowlist holds that exact string. Empty, `*` and `extract_*` do not expose it. For all tools plus this one: `MCP__TOOL_ALLOWLIST=["*","extract_design"]`. Conditional registration on `FIGMA_TOKEN` rejected: a token is not consent to Figma calls, and a test could not assert it. |
| D3 | Scopes: `convert_case`, `score_section` are `read` (scratch files under `.tmpscratch/` only, like `email_visual_check`). `extract_design` is `write` (Figma quota, writes `data/debug/`). |
| D4 | Return `json.dumps(payload, indent=1)`, not `format_simple_result` (markdown) and not `_apply_token_budget` (truncated JSON is unreadable). Size bound: 15 sections max (observed, cases 5 and 10, planning run) x ~300 chars + 7 diagnostics x ~200 = ~6.5k chars, under the 16k budget (derived; assumes those diagnostic counts). Never add these tools to `MCPResponseCache.CACHEABLE_TOOLS` (`app/mcp/optimization.py:56`). |
| D5 | Low-slot-fill and dropped-effect warnings stay out of the rows; the `convert_case` description says so (discovery option 2). Follow-up for discoveries. |
| D6 | `score_section` is the quick look at one section. The keep rule needs every section, so the skill takes the keep decision from `convert_case` rows. "Drop" means beyond the gate's `margin` in `data/debug/fidelity_baseline.json` (`fidelity_gate.compare`, `docs/fidelity-gate.md`). Scores compare only with runs in the same `environment`, never with the baseline, and do not replace the full-corpus A3 in skill step 5. |
| D7 | `extract_design` writes where the CLI does (`data/debug/<file_key[:12]>/`). `convert_case` refuses that directory until `manifest.yaml` and `reference_1x.png` are added. |

## Deferred items touching this plan

| id | match | decision | why |
|---|---|---|---|
| ce-3-file-wide-tokens-body-font | `app/design_sync/diagnose/extract.py` code_ref | carry forward | token loading in `extract()` is not changed |

No other file in Tasks matched.

## Tasks

| # | File | Change |
|---|---|---|
| 1 | `app/mcp/tests/test_allowlist.py`, `app/mcp/tests/test_design_sync_tools.py` (new) | T1-T12 first, watched failing |
| 2 | `app/mcp/config.py` | `DEFAULT_OFF_TOOLS`; `is_tool_allowed` returns `tool_name in allowlist` for those names, else current behaviour |
| 3 | `app/core/config/misc.py:51-52` | comment: empty exposes every tool except `DEFAULT_OFF_TOOLS`, which need their exact name |
| 4 | `app/design_sync/fidelity_gate.py` | `crop_path(crops_dir, case, node_id)`, the one owner of crop naming; `_dump_crop_pair` takes the target path |
| 5 | `app/design_sync/diagnose/convert.py` | frozen `CaseFiles(out)` with `html`, `render`, `composite`, `report`, `crops`, `crop(case, node_id)`, `default(case)`; `convert_case` writes through it. Signature, return value and CLI unchanged |
| 6 | `app/design_sync/diagnose/extract.py` | `_fetch_figma_json` raises `SyncFailedError` on 403/404; public `credentials_from_url(figma_url)`; `main` catches `SyncFailedError`, logs, exits 1. `_get_connection_creds` untouched |
| 7 | `app/mcp/tools/design_sync.py` (new) | `register_design_sync_tools`: `_run_cli` (child process, `cwd=REPO`, stdout DEVNULL, stderr PIPE, `mcp.tool_timeout_s`, kill on timeout), `_convert`, `convert_case`, `score_section`, `extract_design`. Exit 0 -> `sections.json`; 2 -> `refused: <reason>`; timeout -> `timed out after Ns`; else logged generic failure. Paths relative to `REPO` |
| 8 | `app/mcp/server.py` | register after `register_rendering_tools` |
| 9 | `app/mcp/tests/test_tools.py` | `convert_case`, `score_section` in the expected set |
| 10 | `.claude/skills/converter-fix/SKILL.md` | step 2 sub-step "Iterate on one section through the hub MCP tools (optional)" |
| 11 | `docs/fidelity-gate.md`, `docs/ARCHITECTURE.md:140` | "From an MCP client (CE-22)" paragraph; default-off and JSON-return sentence |

## Tests

| # | Seam | Behaviour | Expected |
|---|---|---|---|
| T1 | `create_mcp_server`, allowlist `[]` | default-off | `extract_design` absent; `convert_case`, `score_section` present |
| T2 | allowlist `["extract_design"]` | exact opt-in | tools == {`extract_design`} |
| T3 | allowlist `["*"]`, then `["extract_*"]` | patterns never match it | `extract_design` absent both; `convert_case` present with `*` |
| T4 | bare `FastMCP` + `register_design_sync_tools` | registry | `DEFAULT_OFF_TOOLS` ⊆ names; `extract_design` scope `write`, others `read`; descriptions >= 30 words |
| T5 | `convert_case("9")` | rows, paths, no bytes | 10 rows; row 4 `section_4` / `2833:2109` / `col-icon`; every path exists; `crops["2833:2109"]` ends `crops/9/2833_2109.png`; no `iVBOR`; valid JSON |
| T6 | `score_section("9", 4)` | one row and argv | `section_4`, crop exists; argv ends `["--section", "4"]`, starts `sys.executable, "-m", "app.design_sync.diagnose.convert"` |
| T7 | `score_section("9", 10)` | CLI refusal | contains `no section 10, use 0 to 9`; no `sections.json` |
| T8 | `convert_case("../9")` | traversal refused | starts `refused:` |
| T9 | `_run_cli([... "time.sleep(5)"], 0.2)` | timeout kills child | `(None, "")` |
| T10 | `extract_design`, `FIGMA_TOKEN` unset | no network | `extract failed: FIGMA_TOKEN is not set` |
| T11 | `_fetch_figma_json` vs 403 `MockTransport` | raises, not exit | `SyncFailedError` |
| T12 | `extract.main([...--figma-url...])`, fetch raises `SyncFailedError` | CLI unchanged | `SystemExit(1)` |

## Acceptance

1. Tools listed: T1-T4, plus a manual stdio `tools/list` (observed).
2. Runnable against one case from an MCP client (observed): stdio `convert_case` and `score_section` on case 9 match the CLI in the same environment; a throwaway template edit moves the re-score with no restart; edit reverted.
3. Allowlist test proves `extract_design` off by default (T1, T3).
4. Skill text in place (Task 10).
5. `make check-full` green through `piv-validate`.

No converter output changes, so no A3 before/after.

## Expected size

About 300 lines across 11 files (expected): code ~170, tests ~130. Skill and docs not counted.
