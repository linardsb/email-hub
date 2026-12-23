# CE-16: FIXED/FILL column widths and gutter columns (#434)

Loop: PIV. Followed `piv-plan-implementation`. The tasks follow `.claude/skills/converter-fix/SKILL.md`. Factory-owned steps are skipped: branch, commit, PR, issue comments. Per CLAUDE.md ("plan when it spans or risks"), the build stage copies this plan to `.agents/plans/ce-16-column-sizing-gutters.md`.

Epic: #439. Base: origin/main @ 0caa31e8. CE-6 (#424) landed as #474 (b9cccdf8). Render path: default (not tree-bridge).

## Goal
Two-tile rows separated by a FIXED empty column (a gutter) render fused today, and the gutter's width is lost. Two places drop the gutter:
- the mj path's name-keyed spacer skip, `continue` at `layout_analyzer.py:1344`;
- the auto-layout path's `c.width > 40` filter, `layout_analyzer.py:1266`.

On top of that, `sizing_horizontal` is dropped at the document bridge (`email_design_document.py:953`, `:968`), so on the production path (`converter_service.py:352`) nothing downstream can read sizing.

The fix:
1. Keep an interior FIXED empty column as an empty `ColumnGroup`.
2. Let `compute_column_width_fractions` resolve FILL/FIXED/HUG.
3. Carry the field through `DocumentColumn`.

The renderer is unchanged. A row of 2 tiles and 1 gutter becomes `column-layout-3`. A8 sizes it, and the unfilled `col_2` is blanked. In a planning spike (a monkeypatch run on cases 7, 9 and 10, observed):
- ghost widths were 245/19/248 for LEGO, at a 512 total;
- ghost widths were 267/15/270 for slate and mammut, at a 552 total;
- no seed text was left;
- section counts were unchanged: 8, 8, 12.

## Cases
- Target class: the column-path gutter rows. Case 9 slate `2833:2089` [FIXED 270, FIXED 16, FIXED 270]. Case 10 mammut `2833:1176` and `2833:1197` [FILL 260, FIXED 16, FILL 260]. Case 7 LEGO `2833:1904` and `2833:1924` [FILL 250, FIXED 20, FILL 250]. LEGO is not named in the done check, but the generality rule moves it; report it as same-class movement. All widths observed in each case's `structure.json`.
- maap's `[FILL 272, FIXED 8, FILL 272]` (`2833:1642`, brief, not re-run) is not on the column path. After the bridge it appears as three single sections sharing `peel_row_id 2833:1641:r0`, with the 8px spacer as its own section (observed). Expect it unchanged.
- Non-target cases 5, 6 and 8 should stay byte-identical (expected). The FILL arm changes no corpus fraction: 18 multi-column sections, 0 diffs (observed against `analyze_layout`). No corpus row has two FILL columns of unequal width (observed).

## Out of scope
Renderer pinning, seeds for 5 or more cells, the maap peel row, the section cache key, `DocumentSection`, the tree-bridge DSL `sizing`, the name-keyed spacer skip for non-gutters, and `_distribute_widths` rounding.

## Expected size
About 240 lines (expected): code about 70, tests about 170.
- Code: `layout_analyzer.py` 55, `email_design_document.py` 10, schemas 6.
- Not counted: the ledger, and `expected.html` for 7, 9 and 10 (generated).

## Decisions
- D1: A gutter is a column node with `layout_sizing_horizontal == "FIXED"`, a positive width, and nothing from `_extract_texts`, `_extract_images`, `_extract_buttons` or `_column_divider_lines`.
  - It is kept only strictly between the first and last content column, and only when at least 2 content columns exist.
  - The rule is on Figma structure (generality rule), not on names.
  - Edge FIXED empty columns are not gutters. Observed: no corpus row has one, and keeping one would turn a SINGLE row into a TWO.
- D2: When the row with its gutters would have more than 4 cells, the gutters are dropped (today's behaviour).
  - Reason: `column-layout-4` is the widest seed (`component_matcher.py:278-285`). A 5th cell would lose a tile's content.
  - The constant sits next to `_layout_from_count`, which already maps 4 or more columns to MULTI.
  - Ledgered in task 6.
- D3: The FILL remainder is computed against the sum of the row's measured widths, gutters included, not `section.width`.
  - LEGO `2833:1904` is 560 wide with 20/20 padding. A remainder taken from the section width would give 270 where the design has 250.
  - Using the sum keeps `compute_column_width_fractions(groups)`'s signature, so both call sites stay in agreement.
- D4: `compute_column_width_fractions` stays the single owner of column width. FIXED px reaches `td width=N` through its fraction. That is exact when the renderer's total equals the design's, and scaled and truncated otherwise. Observed: a 15px gutter for a 16px FIXED at 552 against 556. No renderer change.
- D5: The bridge carries `sizing_horizontal` on `DocumentColumn` only. CE-16 reads only column sizing. A gutter change already changes the section cache hash through `column_count` (`section_cache.py:72`). So the ledger entry closes on `DocumentColumn`.
- D6: The name-keyed spacer skip stays for non-gutter columns. Replacing it with a structural rule would change empty divider columns (`mj-divider-Frame`, e.g. `2833:1657`), which are kept today (observed).

## Deferred Items Touching This Plan
| id | match | decision | why |
|---|---|---|---|
| ce-6-sizing-horizontal-dropped-at-document-bridge | code_refs `email_design_document.py:953/968/1271`, `layout_analyzer.py:182` | close | Task 2 carries the field, and T5 asserts it on the `to_layout_description` output (its `closes_when`). |
| phase-53g-g9-img-not-rescaled-with-column | code_refs: the `component_renderer.py` rescalers (A8 rewrites gutter rows now) | carry forward | The tile images in the gutter rows of 7, 9 and 10 are `width:100%` with no `width` attribute (observed in the converted HTML). A narrower column therefore cannot overflow; pinned icons are 24/28px. |

## Tasks

### 1. `app/design_sync/figma/layout_analyzer.py` (change, about 55 lines)
- Add `_is_gutter_column(node)` per D1.
- Add `_with_interior_gutters(children, columns)`: `columns` plus every gutter child between the first and last column, in `children` order; `columns` unchanged when fewer than 2, or when the result would exceed `_MAX_ROW_CELLS = 4` (D2; beside `_layout_from_count`).
- `_detect_mj_columns`: keep today's keep/skip rule for mj-columns, then return `_build_column_groups(_with_interior_gutters(all_mj_columns, kept_columns))`. This deletes the duplicated `ColumnGroup(...)` construction loop.
- Strategy 2: `frames` = frame children with a non-None width; `columns` = those with width > 40. When `len(columns) >= 2`, build from `_with_interior_gutters(frames, columns)`.
- `compute_column_width_fractions`: unchanged `()` guards. When every group's `sizing_horizontal` is in {FIXED, HUG, FILL} and at least one is FILL, each FILL width becomes the mean of the FILL widths; FIXED and HUG keep their measured width. Fractions are width / sum of measured widths. Otherwise geometry, as today.
- Update the `ColumnGroup.sizing_horizontal` and `EmailSection.sizing_horizontal` comments.
- Check: `uv run pytest app/design_sync/tests/test_column_grouping.py app/design_sync/tests/test_layout_analyzer.py -m "not integration"`.

### 2. `app/design_sync/email_design_document.py` (change, about 10 lines)
- Add `sizing_horizontal: str | None = None` to `DocumentColumn`; thread it through `to_json` (only when not None), `from_json`, `from_column_group`, `to_column_group`, copying `stroke_color`.
- `DocumentSection` and `section_cache._section_to_canonical` are not changed (D5).

### 3–4. `data/schemas/email-design-document-v1.json` and `-v2.json`
- Add `sizing_horizontal` (`["string","null"]`, enum FIXED/HUG/FILL/null, default null) to `$defs.column.properties`. v1 and v2 stay equal (`test_document_v2.py`).

### 5. Tests (about 170 lines)
- `test_column_grouping.py`: T1, T2, T3, T6. `test_layout_analyzer.py`: T4. `test_bridge_roundtrip.py`: `sizing_horizontal="FIXED"` on `_full_section()`'s group, plus T5. `test_converter_data_regression.py`: T7.
- Every new or changed test fails on base on its assertion.

### 6. `.agents/deferred-items.json`
- Close `ce-6-sizing-horizontal-dropped-at-document-bridge`.
- Add `ce-16-gutters-dropped-above-four-cells` (speculative, code-shape concession).
- Note on `phase-53g-g9-img-not-rescaled-with-column` with the carry-forward evidence.

### 7. `data/debug/{7,9,10}/expected.html` (generated)
- Capture all six cases with `scripts/snapshot-capture.py <case> --output <tmp>`, diff against `expected.html`, trace every changed line to a gutter row, overwrite only 7, 9 and 10.

## Tests
| # | Seam | Behaviour | Expected value |
|---|---|---|---|
| T1 | `analyze_layout` | Generic HORIZONTAL section: [FILL 280 text+image, FIXED 12 empty, FILL 280 text] | 3 groups, sizing [FILL,FIXED,FILL], empty middle, `THREE_COLUMN`, fractions 280/572, 12/572, 280/572 |
| T2 | `analyze_layout` | Same row, mj-named, middle mj-column holds only an `mj-spacer` | Same as T1 |
| T3 | `analyze_layout` | (a) leading FIXED empty column; (b) 3 tiles + 2 gutters; (c) interior FILL spacer-only mj-column | (a) 2 groups; (b) 3 groups; (c) 2 groups |
| T4 | `compute_column_width_fractions` | (a) [FILL 300, FILL 290, FIXED 10]; (b) [HUG 100, FILL 260, FILL 240]; (c) [FILL 300, None 290, FIXED 10] | (a) 295/600, 295/600, 10/600; (b) 100/600, 250/600, 250/600; (c) geometry |
| T5 | `from_legacy(...).to_layout_description()` and JSON round trip | T1's tree | sizing [FILL,FIXED,FILL] and T1's fractions |
| T6 | `convert_document` | T1's tree | 3 ghost `<td width>` cells, narrow empty middle, no seed text |
| T7 | `to_layout_description()` on the corpus | 7 (`2833:1904`, `2833:1924`), 9 (`2833:2089`), 10 (`2833:1176`, `2833:1197`) | 3 groups, empty middle, widths [250,20,250] / [270,16,270] / [260,16,260] |

## Acceptance
- AC1: T1, T2, T5, T6, T7 and the two `_full_section` roundtrip tests fail on base on their assertion; green on head.
- AC2: T3 and T4 green.
- AC3: the bridge carries sizing; ledger entry closed.
- AC4: snapshot audit per task 7; ladder unchanged (13/9/8/10/8/12).
- AC5: 600px side-by-side of cases 10, 9 (and 7) against the hand builds shows the tiles separated.
- AC6: full-corpus A3 before/after and `make fidelity-gate`; no non-target drop beyond jitter; gutter-row sections reported by node id.
- AC7: `make check-full` green on head.

## Operator decisions (Linards, 2026-12-23, after the first build)
- Q1, slate: accept. Slate's gutter row stays flat in the gate because its tile cards' stroke and radius are not rendered; ledgered as `ce-16-column-card-stroke-not-rendered`.
- Q2, MJML: fix. `content_three_col.mjml.j2` sizes each column from `section.column_width_fractions` (33.33% when empty), each width rounded down so a row never totals over 100% (mjml wraps the last column otherwise), so a gutter row keeps its widths on the MJML output path. Pinned by `test_mjml_templates.py::test_content_three_col_widths_follow_fractions_within_100` over all six corpus cases.
