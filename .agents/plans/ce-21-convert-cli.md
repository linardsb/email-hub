# CE-21 single-design, single-section convert CLI (#440)

**Epic**: #439 · **Base**: main @ f63e7adf (CE-1 #419 landed) · **Builds on**: `.agents/plans/ce-1-fidelity-baseline-gate.md`, `.agents/plans/ce-27-dsl-case-runner.md`

PIV loop, following `piv-plan-implementation`, then `piv-implement` and `piv-validate`. Factory-owned steps skipped: branch, commit, PR and report file.

## Goal

One command converts, renders and scores one design under `data/debug/<case>/`, and can narrow the rows to one section. It runs on the CE-1 gate's own renderer and scorer (operator decision, 2026-12-23), so its scores are the gate's scores in the same environment. No converter HTML changes and no baseline moves, so the A3 before/after rule does not apply.

## Expected size

About 330 lines across 6 code and test files (`expected`): code 160, tests 170. Docs and the plan are not counted.

## Decisions

- D1: `score_cases` and the CLI share a new `render_case(case)` in `fidelity_gate.py`. It stays in that module because existing tests monkeypatch `fidelity_gate.render_case_sections` and `fidelity_gate.run_case_conversion`.
- D2: the matched template comes from a new defaulted `ConversionResult.section_templates`, same index as `section_node_ids`. No second `match_all`, and not `DiagnosticRunner`, which matches on its own.
- D3: `match_confidences[i]` joins on the marker index. Derived: `match_all` numbers the flat list with `enumerate` (`component_matcher.py:188`), and the marker uses the same `section_idx` (`component_renderer.py:2573`). Observed: keys equal `range(len(section_node_ids))` on all seven cases.
- D4: the tree path leaves `section_templates` empty, as it does `section_node_ids`. The CLI uses the default path only.
- D5: diagnostics are plain dicts `{stage, severity, node_id, message}`; the operator ruled out a new diagnostic type. Today's convert and quality warnings carry no node id, so they appear once at the top of the report with `node_id: null`, not repeated on every row, also with `--section`. Some name a Figma layer in the message (the dropped shadow or blur warning), and the docs say so (review round 1). Names are not parsed out of messages. A section the gate skipped gets `score: null` and one `stage: "score"` record on its row, with its node id and the gate's reason.
- D6: rows go to a file. structlog prints to stdout (`app/core/logging.py:79`), so stdout cannot be promised as clean JSON.
- D7: `out.html` is `result.html` unmodified, the converter's real output. Its image srcs are API paths, so images do not load when it is opened from disk; `render.png` shows them. The rewritten copy would hold container paths that are wrong on the host.
- D8: `composite.png` is the whole design beside the whole render, as the ticket says. The gate's `dump_crops` also writes one pair per scored section under `crops/`, which is the readable view for a single section.
- D9: `--section` filters rows after a full convert and render. The images always cover the whole design.
- D10: the report names its environment through `current_environment()`, so a score from an unpinned browser is recognisable. `make convert-case` runs the CLI in the pinned image, because otherwise there is no practical way to get numbers comparable with the baseline.

## Deferred items touching this plan

| id | match | decision | why |
|---|---|---|---|
| ce-9-tree-path-corpus-compile-fallback | converter_service.py | carry forward | tree path only (D4) |
| ce-2-tree-path-drops-footer-text | converter_service.py | carry forward | tree path only |
| ce-3-file-wide-tokens-body-font | diagnose/extract.py | carry forward | affects converter input; gate and CLI see the same tokens |
| phase-53-a2-advisory-section-gate | converter_service.py | avoid | section counts are not touched |
| ce-6-sizing-horizontal-dropped-at-document-bridge | converter_service.py | carry forward | converter output, unrelated |

The entry on `diagnose/report.py` (`line_height_relative` lost on reload) also stays carried forward: the loader is not changed.

## Tasks

| # | File | Change | Check |
|---|---|---|---|
| 1 | `app/design_sync/tests/test_diagnose_convert.py` (new) | T1 to T8 first, seen failing. T10 carries `@pytest.mark.fidelity_gate` and the same `skipif` as `test_fidelity_runner.py` | `uv run pytest app/design_sync/tests/test_diagnose_convert.py -v`: T1 to T8 pass, T10 skipped |
| 2 | `app/design_sync/converter_service.py` | `section_templates: tuple[str, ...] = ()` as the last field of `ConversionResult`; set in `_assemble_phase` beside `section_node_ids`; copied in `_apply_verification`. No change to HTML, counts or warnings | T1, T9 |
| 3 | `app/design_sync/tests/test_verification_pipeline.py` | `_make_result` gets non-empty `section_templates`; `test_verification_preserves_other_fields` asserts it is unchanged | the file passes |
| 4 | `app/design_sync/fidelity_gate.py` | `render_case(case) -> RenderedCase` moved out of the `score_cases` loop; `side_by_side(design, render) -> Image` moved out of `_dump_crop_pair`, canvas as tall as the taller image | `test_fidelity_gate.py` and `test_fidelity_runner.py` pass with no edit |
| 5 | `app/design_sync/diagnose/convert.py` (new) | below | task 1 check, `make types` |
| 6 | `Makefile` | T10's file added to `fidelity-gate`; new `convert-case` target (`CASE` required, `SECTION` optional) in the pinned image | `make fidelity-gate`; `make convert-case CASE=9 SECTION=0` |
| 7 | `docs/fidelity-gate.md`, `.claude/docs/commands.md` | "Converting one case (CE-21)"; one table row | read back |

### Task 5: `diagnose/convert.py`

- `SectionResult`: `section` (marker, `section_3`), `node_id`, `template`, `confidence`, `score: float | None`, `diagnostics`.
- `CaseReport`: `case`, `environment` (the gate's `Environment`), `sections`, `diagnostics`.
- `convert_case(case_dir, *, section=None, out=None) -> CaseReport`:
  1. Resolve `case_dir`; `GateError` unless its parent is the resolved `fidelity_gate.DEBUG_DIR`, or when `manifest.yaml` or `reference_1x.png` is absent. Both before any render.
  2. `fidelity_gate.render_case(case)`.
  3. `GateError` when `section` is not in `range(len(section_node_ids))`; the message gives the valid range.
  4. `fidelity_gate.score_rendered_case(case, rendered, dump_crops=out / "crops")`.
  5. One row per index of `section_node_ids`; score from `scored.sections`, otherwise null with the reason from `scored.skipped`.
  6. Top-level diagnostics: each `result.warnings` string (severity `warning`), then each `result.quality_warnings` item with its own severity; stage `convert`, `node_id` null.
  7. Filter rows with `section is not None`, write the files, return the report.
- Files in `out` (default `.tmpscratch/convert/<case>/`): `out.html`, `render.png`, `composite.png`, `sections.json`, `crops/<case>/<node>.png`.
- `main(argv) -> int`: positional `case_dir`, `--section N`, `--out DIR`. One line per row and 0 on success; `convert: <message>` on stderr and 2 on `GateError`.
- Watch:
  - Call `fidelity_gate.<name>` through the module, so the tests' monkeypatches apply.
  - Do not export this module from `diagnose/__init__.py`: `fidelity_gate` imports `diagnose.report`, which runs that file, so an export makes an import cycle.
  - `--section 0` is valid: test against `None`, never truthiness.

## Tests

**Seams**: `convert_case`, `main`, `DesignConverterService._apply_verification` (existing test).
**Set-up**: real case data. Monkeypatch `fidelity_gate.render_case_sections` (per test, never in T10) with a fake that returns `RenderedCase(png, boxes, result)`, where `png` is the committed `reference_1x.png` and each box is that node's `design_box` from `load_baseline()`. Out directory is `tmp_path`.

| # | Seam | Behaviour | Expected value | Source |
|---|---|---|---|---|
| T1 | `convert_case`, case 9 | row shape, order and template join; file equals return value; environment recorded | 10 rows; row 4 is `{"section": "section_4", "node_id": "2833:2109", "template": "col-icon", "confidence": 0.04, "score": 1.0, "diagnostics": []}`; row 7 template `article-card`, confidence 0.07; `environment.image` is `unpinned` with `FIDELITY_IMAGE` unset; `sections.json` parses to the same report | slugs observed on the base; confidences injected as index / 100, so matcher tuning does not fail this test (review round 1); score 1.0 because the reference stands in as the render |
| T2 | `main`, `--section 0` | filter keeps the first section only | returns 0; `sections.json` has one row, `section_0`, `2833:2074` | ticket |
| T3 | `main`, `--section 10` and `--section -1` on case 9 | out of range refused | returns 2 | D9 |
| T4 | `convert_case`, box for `section_0` removed | skipped section keeps its row | score null; diagnostics `[{"stage": "score", "severity": "warning", "node_id": "2833:2074", "message": "section_0: no render box"}]` | D5, gate's reason text |
| T5 | `convert_case`, case 9 | existing warnings passed through | one injected plain warning and two injected quality warnings, `error` and `warning`, come out as three records: stage `convert`, node_id null, own severity | injected, so converter fixes do not fail this test (review round 1) |
| T6 | `main`, a directory outside `DEBUG_DIR` named `5`; a case directory without `reference_1x.png`; one without `manifest.yaml` | refused before rendering | returns 2; the fake renderer raises if called | D1, issue scope |
| T7 | `convert_case`, case 9, fake render a solid 640px-wide image 100px taller than the reference | files hold what they claim | `out.html` equals the conversion's `html`; `render.png` equals the fake bytes; `composite.png` is 1288px wide (derived: 640 + 8 + 640) and as tall as the render; its left part equals the reference, its right part the render | D7, D8 |
| T8 | `convert_case`, case 9 | per-section pair written | `crops/9/2833_2109.png` exists | D8 |
| T9 | `_apply_verification` | templates survive the copy | equal to the input | D2 |
| T10 | `main`, each of `gated_cases()`, pinned image only | CLI equals gate | exit 0; `{node_id: score}` of scored rows equals `score_cases([case]).cases[case].sections` scores exactly; null-score rows equal its `skipped` keys | operator's done check |

## Acceptance

- AC1: CLI scores equal the gate's for every case with a `reference_1x.png`, in the pinned image (`make fidelity-gate`, T10)
- AC2: each row has score, section, node id, template, confidence, diagnostics (T1, T4, T9)
- AC3: `--section N` narrows the rows, 0 included, and refuses an unknown N (T2, T3)
- AC4: convert and quality warnings pass through as records, apart from score-stage ones (T4, T5)
- AC5: `out.html`, `render.png`, `composite.png`, `sections.json` and crop pairs are written (T7, T8)
- AC6: no change under `data/debug/`
- AC7: `make check-full` is green, then `git diff` again; restore the `skill-versions.yaml` dates it rewrites

## Not doing

- The A3 scorer (`fidelity_case_scorer.py`, `scripts/score-fidelity-cases.py`), its `CASES` map and reference glob stay as they are (operator decision).
- No render-time colour-delta diagnostics and no new diagnostic type (operator decision).
- No node id added to `QualityWarning` or the plain-string convert warnings.
- No rows for layout sections without a marker; the gate lists them as `unmarked`.
- No comparison with the committed baseline, no pass or fail verdict: that is `scripts/fidelity-gate.py check`.
- No case directories outside `data/debug/`, no Figma extraction, no asset export, no reference creation.
- No MCP tools (CE-22, #441), no Figma MCP notes (CE-24, #443), no CE-5 (#423) held-out data.
