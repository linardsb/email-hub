# #598: stacked links with icons stay a stacked list

**Issue:** #598 (converter fidelity epic #439). **Loop:** R-PIV (bug). **Base:** `2389ae41`.
**Decision:** Linards, 2026-12-24: build the `content_rows` owner in this item ("Build it in #598").

## Root cause (observed at `2389ae41`)

Case 5 section `2833:1660` is six rows, each [TEXT 40px/700/#222222/left, h 46; IMAGE 20x20 at the
text's right edge], rows 60px apart. `_score_candidates` adds `navigation-bar` at 0.9 whenever every image
is 30px or smaller (`component_matcher.py:419-420`). `TextBlock` / `ImagePlaceholder` carry no x or y, so
no matcher path can tell stacked from side by side. `navigation-bar.html` is one centred 14px row with
class `hide`: the links collapse into one 19.6px row and vanish at 375px.

## Design

| Fact | Owner | Readers |
|---|---|---|
| `content_rows`: a section's text, image and button ids banded into visual rows within each column, each row's design y and height | `layout_analyzer._content_rows`, stored on `EmailSection.content_rows` (`ContentRow`) | `DocumentContentRow` / `DocumentSection` (carry), v1 + v2 schema `$defs/section` (shape), `component_matcher._row_index` (id -> row), `_is_stacked_link_list`, `_fills_stacked_link_list`, `_group_spec_pairs` via `_same_row` |
| Column-text typography | `component_matcher._column_text_style` (extracted from `_column_text_row`) | `_column_text_row`, `_fills_stacked_link_list` |

- Rows never cross a `ColumnGroup` (case 7: a 188px right-column image overlaps every left-column item).
  Boxes that only touch are separate rows (`ROW_OVERLAP_PX = 1.0`). Any item without geometry gives `()`.
- `match_section`: after the CE-8 block, a `navigation-bar` result whose rows are stacked, one real text per
  row, icons only, no buttons, becomes `td` with `_fills_stacked_link_list` (`slot_type="attr"`, CE-9).
- Each label stays an `<a>`, as on the navigation bar it replaces: its own URL, else `#` (all six case 5 labels
  carry no URL). Style runs that already carry links keep theirs.
- `_group_spec_pairs(elements, row_of)`: a pair folds only when icon and label share a row, or when the
  index does not place both. Threaded from `_build_column_fills` through both group builders.
- Sections without rows (older documents, hand-built sections) keep today's behaviour.

## Tasks

| # | File | Change |
|---|---|---|
| 1 | `app/design_sync/tests/test_stacked_link_list.py` | RED tests 1a-1e (written by a separate agent, proven RED on base); 1f and the schema checks were dropped in review as duplicates of the case 5 snapshot and the existing schema tests |
| 2 | `app/design_sync/figma/layout_analyzer.py` | `ContentRow`, `EmailSection.content_rows`, `ROW_OVERLAP_PX`, `_content_rows`, call in `analyze_layout` |
| 3 | `app/design_sync/email_design_document.py`, `data/schemas/email-design-document-v{1,2}.json` | `DocumentContentRow`, four hops, schema (`maxItems` 130 = 50 texts + 50 images + 30 buttons) |
| 4 | `app/design_sync/component_matcher.py` | swap, `_row_index`, `_is_stacked_link_list`, `_fills_stacked_link_list`, `_column_text_style`, `_same_row`, `row_of` threading |
| 5 | `data/debug/5/expected.html`, `data/debug/5/assets/2833_16{66..86}.png`, `.gitignore` | regenerated target; six icon assets (2x crops of `maap/visual_design.png`), allowlisted |
| 6 | `app/design_sync/tests/test_jev_shadow.py` | case 5's `nav_links` container fill no longer exists (the new fill is `attr`, which O3 does not ask) |
| 7 | `data/debug/fidelity_baseline.json`, `docs/fidelity-gate.md` | re-stamp case 5 to lock in `2833:1660`'s gain |
| 8 | `.agents/deferred-items.json` | `598-stacked-link-icon-flush-top` (speculative) |

## Gates

Target case 5; non-targets 6-10 byte-identical; ladder unchanged; full-corpus A3 before/after; per-section
fidelity gate; `make golden-conformance`; `make check-full` via `piv-validate`.

## Not doing

Hiding of a real horizontal `navigation-bar` on phones; `_fills_nav` and its `#333333`; the NAV-branch
heuristic (`component_matcher.py:353`); `_is_icon_label_tile`; #431 role hooks; decorative-image alt;
`ce-26` caps; text-to-icon gap and icon vertical alignment (ledgered).
