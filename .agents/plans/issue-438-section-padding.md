# Plan: a section's padding around all its rows and columns (issue-438-section-padding)

Part of #438 / epic #439. Loop: R-PIV (`piv-investigate-issue` in the factory's plan stage, `piv-implement-issue` + `piv-validate` in the build). The factory owns branch, commit and PR steps.

## Root cause

The `_cell` override put the section's padding on the first cell that had a padding value (`_replace_first_css_prop`), or for per-side values on the first `<td>` with a style (`_upsert_first_td_css_prop`). That is `col_1` in a column row, and the heading under a label. Three helpers grew around it: `_pad_stacked_image_cells`, `_card_wrapper_inset`, and the section copies in `_cta_row_padding` / `_fills_text_block`.

## The rule

| Step | Where | What |
|---|---|---|
| S1 | `component_matcher._build_token_overrides` | one `TokenOverride("padding-<side>", "_cell", "Npx")` per side the design gives; no four-side shorthand |
| S2 | `ComponentRenderer._apply_section_padding` (called once after the override loop) | root = first visible table; its own `<td>`/`<th>` cells. Card wrapper cell or a one-cell root: every side. Several rows: top on the first row, bottom on the last, left/right on each row's outer cells. `_set_padding_sides` folds the cell's shorthand and longhands into one shorthand and replaces the given sides; a side not given keeps the cell's value; a non-px value stays and the sides go as longhands |
| S3 | `render_section` step 3c | inline-block columns shrink by the `_cell` left + right overrides (replaces `_card_wrapper_inset`), for any template with the column markup, not only `column-layout-*` |
| S4 | `render_section` | `_pad_stacked_image_cells` removed: stacked image rows are root rows, so S2 pads them |
| G1 | `_pre_heading_rows_html` | label bottom = design gap to the next row (last: the heading); `_paragraph_gap` when unknown |
| G2 | `_heading_padding` | heading top 0 under a label; bottom = design gap to the next item when the section gives a bottom (12 when unknown). Emitted as `_heading` padding overrides for `text-block` only; `_fills_text_block` takes the same bottom as `title_bottom` |
| G3 | `_cta_row_padding` | `padding:{gap − above}px 24px 24px`, above = body's 24 or the heading's bottom; S2 replaces sides and bottom |

## Deviations from the factory plan

- S3 reads the `_cell` overrides, not `match.section.padding_*`: the ghost shrink then equals the padding that was placed, and test matches that carry a section's padding without overrides (e.g. `test_column_width_budget.py`) stay consistent.
- `scripts/style_override_census.py` `_declared` now expands the `padding:` shorthand (its docstring already said shorthands are expanded). Per-side overrides otherwise read as lost when a side already had its value.
- S3 runs on structure, for every template with a fixed-width ghost table and `class="column"` divs (card grids, hero-split, sidebars, zigzags and the column rows). The shrink already does nothing where the markup is absent; the corpus output is unchanged.
- `<th>` root cells count (`article-2`, `article-reverse`, `editorial-1/3/4`); without it their padding was dropped.
- Templates with a fluid (100%) ghost table (`image-gallery`, `image-grid`, `product-grid`, `article-card`, and `preheader`) are not shrunk: article-card shares the markup and case 9 `2833:2132` would unstack against its design. Ledger `issue-438-fluid-ghost-columns-not-shrunk`.
- A fixed-width table that opens a cell taking both the section's left and right padding (`cta-pair`, `hero-text`: `width="520"`) becomes fluid, capped at the smaller of its width and the padded box (`_fit_cell_table`, called from `_apply_section_padding`). Without it, 48px sides made a `cta-pair` section 616px wide (check round 1). No corpus output changes.
- Not in the factory plan: on a root with several rows, a section bottom of 0 is not applied, so the last row keeps its own bottom (a text block's button row: 24px). Linards's decision (2 Jan 2027, "Restore main's 24px") for case 6 `2833:1445`, whose button otherwise sat on the next band on phones. Ingest fills missing sides with 0, and here the design's 0 is real: the 50px under the button is wrapper `2833:1440`'s bottom padding, which peeled rows drop (`phase-53g-band-item-spacing-defaults-vs-wrapper-padding`). The census counts that one override as lost.
- `_style_horizontal_padding_px` stays: its production reader (`_card_wrapper_inset`) is gone, but `test_outlook_ghost_arithmetic.py` uses it as the Outlook inset oracle.

## Corpus (observed, all seven cases regenerated)

Moved: text blocks c5 `1629`; c6 `1430`, `1445`; c7 `1882`; c8 `2265`, `2305`, `2322`; c9 `2117`; c10 `1141`, `1159`, `1227`; reframe `1497`. Column rows c5 `1697`, c8 `2334`, reframe `1607`. Nothing else changed byte-wise. Social-icons sections have one root row (label collapsed) and reframe `1582` one row, so they do not move.

## Evidence

- Red before the fix: 13 tests (factory run artifact `red-before-fix.txt`).
- Chromium 600px, case 5 `2833:1629`: label left 24, 16 above it, 24 to the heading; `2833:1697`: all three buttons 24px below the section's table top. Case 8 `2833:2305`/`2833:2322`: label 40 below the top, 9 from label text to heading text (frames 8 apart), body sides 48, 40 to the button, 40 below it (observed).
- Pinned gate: passes; 13 target sections rise, c8 `2265` −0.0026 and reframe `1497` −0.0028 fall inside the margin, all other sections +0.0000. Re-stamped, table in `docs/fidelity-gate.md`.
- A3 case 5 (only case with a reference here): full 0.9299 → 0.9223, min 0.7761 → 0.7977, median 0.8996 → 0.8948. Band 0 is byte-identical and moves −0.010, so the A3 drop is the taller page rescaling every band.

## Ledger

- `phase-53f-eyebrow-partial-padding-cell-theft`: rewritten (both forms were wrong) and closed.
- `phase-53g-g9-img-not-rescaled-with-column`: note added; S3 makes the symptom reachable for a non-card padded column row, not reached in the corpus.
- `ce-17-stacked-image-alignment-not-recorded`: note added (every stacked image row now has the sides).
- New: `issue-438-fluid-ghost-columns-not-shrunk`, `issue-438-heading-gap-without-section-bottom`.

## Not doing

Ingest zero-fill of missing sides; band item spacing (`phase-53g-band-item-spacing-defaults-vs-wrapper-padding`); card surfaces; the hero label path; article-card heading gaps; heading-to-body gap without a section bottom (seed 12); gate repair (`ce-19-fidelity-gate-crop-rounding`).
