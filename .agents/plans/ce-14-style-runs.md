# Style runs on every design text (#432, CE-14)

**Epic**: #439 · **Base**: `main` @ `d1835b21` · **Skills**: `piv-implement`, `converter-fix` · **Render path**:
default, plus the DSL path's shared helper.
**Target cases**: 5, 6, 7, 8, 9, reframe (each has a run or a typed break that now renders). **Non-target**: 10 (style
block only).
**Prototype**: built and measured in planning, not committed.
**Rulings** (Linards, 1 Jan 2027): "Accept, re-stamp" for the drop on case 9 `2833:2089`; "Keep breaks everywhere" for
typed line breaks, with case 8 re-stamped.

## Goal
Figma lets part of a text differ in size, colour or weight (a `StyleRun`). The default path reads runs only for links,
so performance's 12px units render at 50px and slate's white text renders black on dark. Every design text goes through
the one renderer that already writes runs as spans, and runs gain family, weight and letter-spacing.

## Expected size
About 240 changed lines of code across 11 source files, about 200 lines of tests, 2 schema files and 7 `expected.html`
(all expected).

## Decisions
- D1: No second renderer and no role applier (none exists since #431). `_render_text_runs` always styles; its `styled`
  switch goes.
- D2: One helper, `_text_html(text)`, gives the inner HTML of every design text in the template path, so line breaks
  follow one rule too (ruling 2).
- D3: The cell's line height is the design's times max(1, largest run size / text size): a `TextBlock.cell_line_height`
  property. `line_height` stays the design's value. Not computed at extraction: an import of a whole file renders the
  stored `document_json` without the analyser, so stored designs would keep a 14px line under 20px text. Keeping 14px
  would clip 20px text; it also scores lower (0.9026 against 0.9173, observed in the first planning run).
- D4: A numeric run weight wins; else `bold=True` writes bold; `bold=False` with no weight writes nothing. `bold=False`
  is ambiguous in stored data, and mapping it to 400 would take the 700 off case 8's units.
- D5: Run elements that declare a colour carry `class="text-run"`. In dark mode a run directly inside a cell with a
  dark-mode text class takes that cell's colour. Direct child only: the footer wraps its cells in `td.footer-text`, and
  a plain descendant selector recolours footer runs while the text around them stays dark (observed).
- D6: Run offsets shift by the whitespace the parser strips from the front of the text. Older bug, same file, included
  under `engineering.md`.

## Deferred Items Touching This Plan
| id | match | decision | why |
|---|---|---|---|
| ce-19-dsl-path-shapes-not-carried | `_render_text_runs` (plain spaces) | carry forward | runs of several plain spaces still collapse |
| phase-53f-eyebrow-partial-padding-cell-theft | `_pre_heading_rows_html` | carry forward | only the text inside the cell changes |
| phase-53g6-card-tree-path-text-only | `_fill_to_slot_value` | carry forward | the tree path still strips tags |
| ce-26-whole-file-documents-exceed-v1-caps | v1 schema | carry forward | caps are not touched |
Other open entries naming these files cover images, columns, dividers, buttons and padding.

## Tasks
Tests first, seen failing (see Tests). Then:

1. `app/design_sync/protocol.py` `StyleRun`: add `font_family: str | None`, `font_weight: int | None`, `letter_spacing:
   float | None`, last, default None. None means "same as the text around it".
2. `app/design_sync/email_design_document.py` `DocumentStyleRun`: the same three in the fields, `to_json` (only when not
   None), `from_json`, `from_style_run`, `to_style_run`. `$defs/style_run` in both
   `data/schemas/email-design-document-v1.json` and `-v2.json`: copy the three property definitions from that file's
   text definition. `services/_serialization.py`, `diagnose/report.py` and the section cache key need no change.
3. `app/design_sync/figma/service.py` `_parse_style_runs`: read `fontFamily`, `fontWeight` and, only when the override
   has the key, `letterSpacing` through `_parse_letter_spacing` with the run's size, else the node's, else 16. Use `is
   not None`, not `or` (`make lint-numeric` rejects it). Shift start and end left by the stripped leading whitespace,
   clamp to the stripped length, drop empty runs.
4. `app/design_sync/figma/layout_analyzer.py` `TextBlock`: the D3 property. No line height gives None; no font size
   gives `line_height` unchanged.
5. `app/design_sync/component_matcher.py`
   - `_run_font_css`: family via `font_stack`; weight by D4; letter-spacing `{:.2f}px` whenever it is not None, 0
     included, because 0 resets the cell's own.
   - `_render_text_runs`: drop `styled`; honour `collapse_breaks` for a text with no runs; move edge `<br />` out of
     spans as out of links (else case 7's footer shows two breaks for one); a run that is only breaks writes only
     breaks; class by D5, between `href` and `style` on a link. Update the docstring.
   - Add `_text_html(text)`: `_render_text_runs` with the text's colour as link fallback and `collapse_breaks=False`.
   - Use it in `_column_text_style` (the "only if a link" branch goes), `_spec_minitable_row`, `_card_text_row` (its own
     newline handling goes), `_fills_preheader`, `_fills_hero`, `_per_node_body_html`, `_pre_heading_rows_html`,
     `_fills_text_block`, `_fills_article_card`, `_fills_product_grid` (title, desc), `_fills_category_nav` (its slots
     are plain cells), `_fills_col_icon`, `_fills_event_card`.
   - Every read of `.line_height` in this file becomes `.cell_line_height` (8 functions: column, spec label, icon gap,
     card, paragraph gap, footer, and the two typography override builders).
   - `_fills_nav`, text fallback: `_multiline_to_br`, so typed breaks stay (ruling 2); no runs, because the text is
     already inside a link.
   - Leave `_safe_text` on button labels and the legal and unsubscribe rows. `_footer_editorial_row` keeps collapsing
     breaks.
6. `app/design_sync/converter_service.py` `_build_component_style_block`: in the existing rules that recolour text, in
   the media query and in the `data-ogsc`/`data-ogsb` twin, add `<selector> > .text-run` beside each of `dark-text`,
   `footer-text`, `social-label`, `imgblock-caption`, `product-desc`, `textblock-heading`, `artcard-heading`,
   `product-title`, `hero-title`, `textblock-body`, `artcard-body`, `hero-subtitle`. For `dark-text` also `> [data-slot]
   > .text-run`: event-card's date and location are spans inside the cell. Keep lines within the formatter's limit by
   splitting strings.
7. `app/design_sync/html_formatter.py`: inside an inline element, keep one space at a text edge, or between tags, when
   that whitespace has no newline. Today `<span>Date:</span> October` inside a slot span becomes `Date:October`.
8. `app/design_sync/dsl/cells.py` `text_html`: drop `styled=True` and the now pointless "has runs" branch
   (`_render_text_runs` covers both). `text_props` reads the line height from `text.to_text_block().cell_line_height`.
9. `app/design_sync/tree_bridge.py` `_fill_to_slot_value`: turn `<br />` into a space before tags are stripped, so words
   do not join.
10. `app/design_sync/jev_shadow/shadow.py` `_normalise_text`: remove `a` and `span` tags without adding a space, or
   "VIDEOPOWER*" stops matching. `jev_shadow/state.py` `_text_style`: when a run has `font_weight`, bold means >=
   `_BOLD_MIN`; else as now.
11. `.agents/deferred-items.json`: one entry. The committed cases were captured without run weight, family and
   letter-spacing, so case 9 `2833:2116` stays bold throughout, and `2833:2166` has offsets one too high, so its
   copyright sign stays 18px. Closes when the cases are pulled again and re-synced.
12. Baselines: capture all seven cases to scratch (`snapshot-capture.py` refuses an existing output file without
   `--overwrite`), trace every changed line, then overwrite all seven `expected.html`. Case 10 changes only in the style
   block.
13. `make fidelity-gate`, then `make fidelity-restamp CASES="5 7 8 9 reframe" FROM=<scores.json of that run>
   REASON=...`. Not 6 (no score moves) and not 10 (its gains are from earlier changes). `docs/fidelity-gate.md`: a dated
   "#432 stamp" entry with every moved section and both rulings.
14. Save this plan as `.agents/plans/ce-14-style-runs.md`.

## Tests
Seams: `_parse_node`/`_parse_text_props` on a minimal Figma node, `match_section` + `render_section`,
`run_case_conversion`, `format_email_html`.

| # | Behaviour | Expected |
|---|---|---|
| T1 | Figma text, 50px bold, last 3 characters 12px, converted in a column (RED) | 12px on a span holding only those characters; 50px and the design line height on the cell |
| T2 | 12px black text whose two runs cover it at 20px in two light colours, line height 14.4 (RED) | each run's colour and size on its span; cell line height 24px; the same after the text goes through document JSON and back |
| T3 | override with weight 400, family and letter-spacing 0 on a 700 text, through parse, document JSON (validated against v1 and v2) and render | `font-weight: 400`, the family's stack, `letter-spacing: 0.00px` on the span |
| T4 | override with only a size on a 700 text | no `font-weight` on the span |
| T5 | percent letter-spacing in an override without a size | computed from the node's size |
| T6 | leading whitespace before the run in the raw text; a run past the end | the span holds the same characters as in Figma |
| T7 | each slot filler of task 5 (parametrised) with a coloured run and a typed line break | the span and the `<br />` are in the cell |
| T8 | button label and `_fills_nav` with the same text | no span, no nested link; the nav text keeps its `<br />` |
| T9 | footer run ending in a break next to another break | one `<br />`, outside the span |
| T10 | `<span data-slot="date"><span>Date:</span> October</span>` formatted | the space stays |
| T11 | style block | a dark rule reaches a run directly in each text class cell, in both twins |
| T12 | tree-bridge text fill with `<br />` | words separated by a space |

Existing tests to change, keeping what they guarantee:
- `test_column_text_styling.py`: `test_column_row_renders_link_run_in_node_colour` and
  `test_convert_document_keeps_column_text_link` gain the class in the expected link;
  `test_styled_text_runs_render_each_run_property` loses only the half that asserts the removed default.
- `test_html_formatter.py` `TestInlineGlue::test_link_followed_by_punctuation_stays_on_one_line` and
  `test_br_resets_the_glue`: case 7's full stop now sits in a coloured span. Keep "nothing between link and full stop"
  and "text after a break starts its own line".
- `test_section_cache.py` `_full_style_run`: add the three fields. With them the cache-key tests pass (observed).

## Acceptance
- AC1: T1 to T12 green, T1 and T2 seen failing first.
- AC2: cases 8 and 9 side by side at design width against `data/debug/<case>/reference_1x.png` (performance's
  `visual_design.png` is not in the checkout) and, for slate, `manual_component_build.html`: small units, readable
  boxes.
- AC3: ladder file unchanged. Invariant over all cases: every run with a visible property on a rendered text that is not
  a button label or nav link appears on a span or link in the output.
- AC4: gate: only 9 `2833:2089` and 8 `2833:2322` drop past 0.005; green after the re-stamp. Any other drop past the
  margin stops for Linards.
- AC5: A3 before and after. The A3 script can score only case 5 here, the other design exports are not on this machine.
  Report that row, and all seven with `score_case_fidelity` against `reference_1x.png`, labelled as such. See "A3 to
  expect".
- AC6: emulated dark scheme: the links in case 7 `2833:1874`, case 6's event card and reframe `2833:1501` have their
  cell's light colour; footer runs keep their own.
- AC7: `make check-full` green, then `git diff` re-read.

## Measured on the prototype (observed, planning runs)
Gate, pinned image. Past the margin: 9 `2833:2089` -0.0274, 8 `2833:2322` -0.0057, 8 `2833:2278` +0.0219, 8 `2833:2289`
+0.0285, reframe `2833:1603` +0.0151. Everything else this change moves is within 0.005; case 10's gains are older. The
gate ran before the dark-mode selector was final; the light-mode HTML body is the same.

### A3 to expect
`score_case_fidelity` against `reference_1x.png`, full image, before and after, local Chromium:

| case | before | after |
|---|---|---|
| 5 | 0.9277 | 0.9276 |
| 6 | 0.8063 | 0.8063 |
| 7 | 0.8483 | 0.8483 |
| 8 | 0.8644 | 0.8840 |
| 9 | 0.9067 | 0.9082 |
| 10 | 0.7373 | 0.7373 |
| reframe | 0.8539 | 0.8487 |

Reframe's lowest A3 band falls from 0.5425 to 0.2823. That is band shift, not a worse section: kept line breaks add one
line in `2833:1582` (24px) and three in the legal text `2833:1606` (45px), and A3 cuts at fixed heights. The gate, which
cuts per section, shows both sections rising (+0.0033, +0.0151). The breaks are ruling 2. Say this in the pull request.

Cache: the render cache has no version number. Entries in Redis expire after one hour and the in-memory ones at restart,
so a text without runs can show its old line breaks for up to an hour after a deploy.

## Not doing
- Icon above text and missing borders in slate's boxes: layout faults; #438 describes the same fault for the box below.
- Runs or run links in button labels: tried before and reverted (ledger). Runs in `_fills_nav`: a link inside a link is
  invalid.
- Runs in the tree-bridge path, which strips tags and is off by default.
- Choosing heading or body from the largest run's size: it changes template matching.
- Pulling the cases from Figma again: needs a token.
- Gradients, opacity or a line height per run. Dark-mode classes for cells that have none.
- Sideways scroll at 375px in cases 6, 7 and 8: the same before the change.

## As built
- Task 3: `letterSpacing` is read without a "has the key" check, because `_parse_letter_spacing` already returns None
  for a missing key. Also, a hidden fill (`visible: false`) no longer gives a run its colour: the colour reader of whole
  texts skips hidden fills, and run colours now show on every text.
- Task 8: `text_html` calls `_text_html`, not `_render_text_runs`, so the DSL path and the template path share one call.
- Task 9: `<br>` counts as well as `<br />`, because the fillers join paragraphs with `<br><br>`.
- Tests were written by a separate session from this plan, before the change. The file is about 800 lines instead of
  200: T7 runs each of 28 fillers and branches, and D3, D5 and AC3 have tests of their own.
- A review of the change found four more places that spoil runs; each has a test that failed first. `unsubscribe_links.py`
  reads a line across its `<span>` tags (and the newlines the formatter puts beside them), or a run inside "opt out" lost
  the unsubscribe link. `cell_line_height` ignores
  a run that covers only breaks or spaces. `_typography_overrides` lets a slot's cell fit a larger run in a later text it
  also holds. `figma/tree_normalizer.py` keeps the runs of every text it merges, not only the first's (an older loss).
- Returned once by the factory's checks. Changes from that round:
  - A sized run writes `line-height: 1` (D3 grew the cell for a larger run, but every sized run inherited the cell's
    pixel line height and made the line taller than the cell's). Not 0, which would fit exactly: where a mail client
    drops the doctype, a cell made only of runs would collapse. Left over in Chromium: a larger run on a tight line
    still adds 1px (20px in 12px text, 24px line) to 7px (40px in 12px text, 47px line); inherited it added 3 to 10px.
    This is not the run line height under "Not doing",
    which is Figma's own value.
  - The unsubscribe link the converter adds has class `unsub-link`, which dark mode sets to the colour around it.
  - `_top_solid_hex` in `figma/service.py` reads the colour of a text, a run and a fill, so runs blend like their text.
    The DSL builder's `_color` no longer blends a node's own opacity a second time; a button's label keeps its blend.
  - Three repeated tests are gone (among them T4 and the per-class half of T11), as the check asked.
  - Case 10 changes in the class of its unsubscribe link as well as the style block.
  - Gate scores are in `docs/fidelity-gate.md`; they replace the ones under "Measured on the prototype".
