# CE-19: O1 spike, DSL tree compiled to MJML (#437)

**Epic**: #439 · **Base**: `main` @ `8b0b92ec` · **Spec**: `docs/architecture/dsl-compiler.md` (S1-S5, FR1-FR6, N1-N5) · **Loop**: PIV

## Goal

Answer one question: does compiling email HTML from the Figma node tree beat today's template filling on the
per-section fidelity gate? Section boundaries stay the analyser's. Below each boundary a tree builder reads `DesignNode`
and writes typed nodes; a pure compiler turns them into MJML; the existing sidecar compiles that. All of it sits behind
a default-off flag. The deliverable is `docs/o1-spike.md` with the verdict for #438.

## Findings that shape the plan (observed at planning, 2026-12-28)

| # | Finding |
|---|---|
| F1 | On maap, 6 of the 15 analyser sections are columns, not rows: `2833:1643/1648/1650` and `1729/1732/1735`. S4 only covers markers around body children and inner sections. |
| F2 | Marker pairs in `mj-raw` around an `mj-column` inside an `mj-section` survive the compile, and the gate measures the right boxes (272/8/272 px). |
| F3 | Raw `<tr>` rows inside `mj-column`, MSO comments, and a `<style>` in the body all survive MJML 4.18.0, with no validation errors. |
| F4 | maap's `2833:1660` holds six "text + arrow" rows. Hand-written MJML, scored in the pinned image: stacked (FR5 as written) 0.9448, side by side 0.9886, baseline 0.9886. Stacking alone fails verdict condition 1. |
| F5 | The row-in-column shape appears 17 times across all seven cases (6/1/4/1/3/1/1 for 5/6/7/8/9/10/reframe). No case has a surface at depth 3, overlapping children or a multi-child non-auto-layout frame below a section root. |
| F6 | Schema v2 cannot hold S3: a column has no width, and leaves have no padding for FR2 and item spacing to move onto. Nothing writes a v2 document yet. |
| F7 | The import service keys image URLs by the displayed image node (`import_service.py:634`), and the committed assets are named the same way. N1 says `export_node_id`, which is wrong. |
| F8 | Stock MJML writes `width:100%` inline and the px widths only in the head, so kill test 4 fails by construction unless the widths are repeated in the body. |
| F9 | `_column_cta_row` paints a button with no fill `#0066cc` (`component_matcher.py:1147`). maap's "Discover" button has no fill. |

## Out of scope

- Default HTML template path (byte-identical), MJML templates and their widths, MJML section cache, section boundaries,
  baseline re-stamp, #422/#423, F9 on the template path, a table back end, `mj-group`, stored v2 documents,
  `DocumentColumn` fields, VML section backgrounds, scoring cases other than 5.

## Expected size

About 1,900 changed lines (`expected`): code 1,000, tests 800, schema and config 100. Docs, plan and golden not counted.

## Decisions

- D1: FR5 becomes a side-by-side `raw` table row. N4 already names it as the fallback when counts are high, and F5 shows
  the shape in every design. The rule keys on Figma structure. The report states that F4's score was read before this
  choice, gives both numbers, and says what the verdict would be with stacking.
- D2: schema v2 gains `width` on `node_column` and `padding` on every column leaf except `spacer`. These are fields, not a
  node type, so T-F is not fired by them. The spec changes in the same commit.
- D3: a marker pair goes around whichever node carries a section id, at wrapper, section or column level (F1, F2).
- D4: leaf payloads come from the analyser's own extractors, called on `DesignNode`. No second rule for "what is a
  button, image or divider".
- D5: `from_legacy` gets an opt-in `with_body: bool = False`. Only the import re-fetch path (flag on, MJML) and the spike
  runner pass it, so stored snapshots stay v1.
- D6: the DSL branch runs before the MJML section cache and neither reads nor writes it.
- D7: no per-section template fallback. S4 says a document is never half-compiled; it is later than the 2026-10-01
  comment. An invariant breach raises `CompilationError` (`app/core/exceptions.py:80`).
- D8: no new `DocumentColumn` fields; `ColumnNode.style` carries the column's fill and radius.
- D9: T-E stays at 80KB (81,920 bytes) as a re-plan trigger; 88,780 bytes is the warning line; 104,448 is the kill.
- D10: the compiler repeats multi-column widths in one body `<style>`, inside `@media only screen and (min-width:480px)`
  so mobile still stacks. Kill test 4 is then judged by markup and tagged inferred.
- D11: scoring is two steps: compile on the host against the sidecar, score in the pinned image, which has no Node.

## Build amendments (2026-12-28, before any score was read through the new path)

| # | Amendment | Why |
|---|---|---|
| B1 | `padding` also on `node_raw` | an FR5 row carries item spacing too (maap `2833:1660`, 14px) |
| B2 | side insets of a leaf come from Figma geometry, not from summed frame padding | one rule covers padding, alignment and FIXED boxes |
| B3 | a frame the analyser exports as an image is itself the leaf | the export already holds the frame's padding |
| B4 | warning codes `dsl.paint_dropped` (fill or stroke with no MJML carrier) and `dsl.node_dropped` | nothing is dropped silently |
| B5 | `build_body` takes `container_width` and `button_name_hints` | a connection setting may override both; without them widths would not sum and buttons could differ from the analyser's |
| B6 | `DslWarning` lives in `dsl/nodes.py` | the builder and the compiler both emit it |

## Review round 1 (PR #650, fixes to the eight findings)

| Code | Fix | Test line |
|---|---|---|
| review F1 | `import_service.py`: compiled MJML skips the web-tag clean-up and only loses heading tags; Scaffolder output still gets it. The contrast step no longer reads `background-color:` as text colour, and judges an Outlook button by its `fillcolor` | `run_conversion`, MJML: column classes and dark fills reach `_create_template`; on a failed conversion the fallback is cleaned |
| review F2 | `builder.py` `_sections_of`: dissolve a nested band only when a section root is below it | FR4: a section that is a VERTICAL or no-layout frame in a nested band keeps its id |
| review F3 | `mjml_template_engine.py`: no `position="head"` on `mj-raw` | `test_complete_document` |
| review F4 | none in the code | one tree with every style value, compared with hand-written values |
| review F5, F6 | one duplicate test and one repeated parameter removed | none |
| review F7 | footer links' drift in the report and the ledger | none |
| review F8 | how to start the sidecar: runner, `make help`, report; a readable error without it | none: developer script, run by hand |

## Deferred Items Touching This Plan

| id | match | decision | why |
|---|---|---|---|
| `ce-26-whole-file-documents-exceed-v1-caps` | `email_design_document.py`, `import_service.py` | carry forward | v2 documents are not stored (D5) |
| `ce-17-stacked-image-alignment-not-recorded` | `layout_analyzer.py` | carry forward | the builder reads x itself; the template path keeps the gap |
| `ce-10-cta-icon-not-rendered` | `layout_analyzer.py` | carry forward | button icons are absent on the DSL path too; warn `dsl.button_icon_dropped` |
| `ce-10-unnamed-button-icon-not-exported` | `import_service.py`, `layout_analyzer.py` | avoid | asset export untouched |
| `ce-16-gutters-dropped-above-four-cells` | `layout_analyzer.py` | avoid | the DSL has no cell limit |
| `ce-16-column-card-stroke-not-rendered` | `layout_analyzer.py` | avoid | template path only |
| `ce-2-tree-path-drops-footer-text`, `ce-9-tree-path-corpus-compile-fallback` | `converter_service.py` | avoid | tree bridge not used |
| `phase-53-a2-advisory-section-gate` | `converter_service.py` | avoid | rendered count untouched |
| `phase-53f-decorative-image-flag`, `phase-53g-g11-*`, `ce-10-large-styled-icon-*`, `598-stacked-link-*` | `layout_analyzer.py` | avoid | extractors are called, not changed |
| `tech-debt-19-design-sync-flag-cull-deeper` | `core/config/design_sync.py` | carry forward | one more flag, with a removal date |

## Tasks

| # | File | Change | Check |
|---|---|---|---|
| 1 | `docs/architecture/dsl-compiler.md`, `.agents/plans/dsl-epic-slices.md` | S1 fields (D2); FR2, FR5 (D1); S4 (D3, D5, D10, N1 key); stale refs to #436; T-A and T-E notes | read |
| 2 | `data/schemas/email-design-document-v2.json`, `dsl/nodes.py` | optional `width` and `padding`; v1 file unchanged | `uv run pytest app/design_sync/dsl/tests app/design_sync/tests/test_document_v2.py` |
| 3 | `figma/layout_analyzer.py` | extract `resolved_column_widths(widths, sizings)` from `compute_column_width_fractions` | `uv run pytest app/design_sync/tests/test_layout_analyzer.py -k width` |
| 4 | `component_matcher.py` | `_render_text_runs(..., styled=False)`; default output byte-identical | footer and column tests |
| 5 | `dsl/cells.py` (new) | leaf node to inline HTML: `text_css`, `text_html`, `button_html`, `image_html`, `row_html`; XML-well-formed, table-only | T9, T11, T12 |
| 6 | `dsl/builder.py` (new) | `build_body(structure, sections, ...)`; rules below | T1 to T6 |
| 7 | `dsl/compiler.py` (new) | `compile_tree(doc, *, image_urls)`; one emitter per node type; markers; body style; width check | T6 to T13 |
| 8 | `mjml_template_engine.py` | `render_shell(body, ctx, *, preheader="")` out of `render_email`, byte-identical | existing tests |
| 9 | `assets.py`, `import_service.py` | `fill_image_urls` moves to `assets.py`; URLs passed to both `convert_document_mjml` calls; flag on and MJML takes the re-fetch path (N2) | T16 |
| 10 | `email_design_document.py` | `from_legacy(..., with_body=False)` | T1 |
| 11 | `converter_service.py` | DSL branch in `convert_document_mjml`; no cache, no `inject_section_markers` | T14, T15 |
| 12 | `app/core/config/design_sync.py`, `feature-flags.yaml`, `.env.example` | `dsl_compiler_enabled: bool = False`, removal `2027-03-28` | `make flag-audit check-env-drift` |
| 13 | `scripts/dsl-spike.py` (new), `Makefile` | `compile [CASES]` on the host, `score 5` in the pinned image; only case 5 is scored | the two targets |
| 14 | `docs/o1-spike.md` (new) | verdict rule committed before `score` runs; then results | AC1 |

### Builder rules (task 6)

- Uses only `node_id` and `section_type` from `sections` (PREHEADER is skipped); everything else from `DesignNode`. If
  anything more is needed, T-D fires.
- Outer structure: VERTICAL band is a `WrapperNode`; HORIZONTAL frame is a `SectionNode` with one `ColumnNode` per visible
  child; any other child of a band is a `SectionNode` with one implicit column (FR1). Ancestors of a section root are
  rebuilt the same way.

| Case below a column | Rule |
|---|---|
| node is in `_extract_buttons` / `_extract_images` / `_column_divider_lines` of the section root | leaf with that payload; do not descend |
| TEXT | leaf from `_extract_texts`; role from `_assign_role_hints`; stack from `font_stack` |
| frame with one visible child, or a VERTICAL frame | FR2: hoist; its padding and item spacing go onto the children |
| HORIZONTAL frame with two or more visible children | FR5: `RawNode(row_html(...), "dsl.row_in_column_raw")`. A cell is a leaf or a VERTICAL frame of leaves (single-child frames unwrap first); anything deeper stacks, with `dsl.row_in_column_stacked` |
| empty frame with a height | `SpacerNode` |
| paint at depth 3 or more | FR3: drop that paint, keep children |
| band inside a band | FR4: merge, inner paint moves to the section |
| `_overlapping_children` hit, or `layout_positioning == "ABSOLUTE"` | FR6: keep the earlier child, drop the later |

- Values (S3): `round()` once; lowercase `#rrggbb`; node opacity below 1 blended against the nearest painted ancestor.
- Widths: `resolved_column_widths`, then integers, remainder to the last FILL column (last column when none is FILL). A
  gap is split into the neighbours' inner padding. Slack goes to the section's side padding by `primary_axis_align`.
- Item spacing is `padding-top` on the next child. When that child is painted, warn `dsl.gap_on_surface`.
- No design name, node id, fixture colour or fixture pixel value anywhere (verdict condition 4).

## Tests

**Seams**: `from_legacy(with_body=True)`, `compile_tree`, `convert_document_mjml`, `run_conversion`, `compileMjml`.
**Set-up**: `data/debug/*`; minimal `DesignNode` trees; sidecar stubbed as in `tests/test_convert_document.py:221`.

| # | Seam | Behaviour | Expected value | Source |
|---|---|---|---|---|
| T1 | `from_legacy` on case 5 | body JSON equals `dsl/tests/golden/maap_body.json`, reviewed by hand against `structure.json` and committed before any HTML score | equal | issue, IR goldens |
| T2 | `from_legacy`, one minimal tree each | FR1 to FR6 | the node shape and warning code in S2 | S2 |
| T3 | same | FR5: leaves and VERTICAL cells side by side; deeper nesting | one `raw`; stacked with a warning | task 6 |
| T4 | same | widths: FILL/8 FIXED/FILL in 552; 140 FIXED/145 FIXED/FILL in 552; two FILL in 601; gap 20; FIXED row narrower than its section | 272/8/272; 140/145/267; 300/301; widths sum; slack in side padding | S3; maap |
| T5 | same | column fill and radius; band plus card | `ColumnNode.style`; wrapper around section | issue, surfaces |
| T6 | `from_legacy` + `compile_tree`, all seven cases | compiles; document validates; ids equal the analyser's; no nested or repeated marker | no error | S4, S5 |
| T7 | `compile_tree` | same document twice | byte-identical | S4 |
| T8 | same | tampered column width; missing section id | `CompilationError` | S4 |
| T9 | same, maap | "Discover": outlined, no fill | `v:roundrect`, `arcsize="50%"`, `strokecolor="#000000"`, `fill="f"`; anchor without `background-color` | kill test 3 |
| T10 | same | multi-column body style; single column only | rules inside `min-width:480px`; no style | D10 |
| T11 | same | image url found, missing, and inside a raw row | src set; `dsl.image_unresolved`; src set | N1 |
| T12 | same | style run with link, bold and colour; `<` and `"` in text | escaped, styled | S3 |
| T13 | `MjmlImportAdapter().parse` on maap MJML | round trip | section count; text and image counts outside `mj-raw` | S5 |
| T14 | `convert_document_mjml` | flag off with a body; flag on without one | template MJML path, unchanged | N3 |
| T15 | same, flag on | `section_node_ids` filled; warnings kept on a second call with a `connection_id` | equal both times | #648 comment |
| T16 | `run_conversion` | flag on, MJML, stored v1 document | re-fetch path; URLs passed | N2 |
| T17 | `compileMjml` (vitest) | markers around a column, `<tr>` in `mj-raw`, body `<style>` | all present in the HTML | F2, F3 |
| T18 | `_render_text_runs` default | existing footer and column tests | unchanged | task 4 |

## Acceptance

- [x] AC1: `docs/o1-spike.md` answers every line of the issue's done check, with the verdict and a #438 recommendation
- [x] AC2: `make dsl-spike-score` ran on the head, and the report's table is that run's output
- [x] AC3: with the flag off, `make fidelity-gate` passes with no re-stamp, and the ladder and snapshots are unchanged
- [x] AC4: all seven cases compile with the width sum holding (T6)
- [x] AC5: `grep -nE "maap|kask|2833" app/design_sync/dsl/*.py` finds nothing
- [x] AC6: `make check-full` green; `npm test` green in `services/maizzle-builder`

A3 (`scripts/score-fidelity-cases.py`) reads the default path. Run it before and after and expect no move; state it.
