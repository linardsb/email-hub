# #438 (piece): a callout with one small icon keeps every text and button

**Issue:** part of #438 (converter fidelity epic #439). **Loop:** R-PIV (bug). **Base:** `d1835b21`.

## Root cause (observed at `d1835b21`, full converter on built Figma trees)

| Why | Evidence |
|---|---|
| A third text or a button is missing, and the body is not under its heading | Output order was icon, heading, body for every variant; the third text and the buttons never appeared |
| The `col-icon` fill takes two images and two texts and no button, one text per column | `component_matcher.py` `_fills_col_icon` |
| The scorer picks `col-icon` for one icon and 1-3 texts and never looks at buttons or at what the template holds; with buttons and no text it picks `image-block`, which drops them | `_score_extended_candidates` |
| **Root cause:** nothing between the pick and the fill asks whether the template can hold the section | `match_section` |

Older faults the new route exposes, fixed where they live:

| Fault | Owner |
|---|---|
| The section's fill repaints the first button and the surface stays unpainted: a link counted as a button only when it had a CTA `data-slot`, which links built by the matcher do not have | `component_renderer._first_bg_is_overlay_or_cta` |
| Inside one visual row, items sort by x only: with a 64px icon beside a centred heading over a wider body, the order is icon, body, heading | `layout_analyzer._content_rows` |
| An icon centred beside stacked lines can overlap only one of them, so it reads between the heading and the body (found while building, not in the first plan) | `layout_analyzer._content_rows` |

## Design

| Fact | Owner | Readers |
|---|---|---|
| Whether `col-icon` can hold all of a section: no button, at most two images, no more real texts than images | `component_matcher._fits_col_icon` (new) | `match_section`, `match_section_with_vlm_fallback` |
| Which texts are sample copy: blank, nothing but a sample phrase, or opening with "lorem ipsum" | `component_matcher._is_sample_copy` (new) | `_fits_col_icon`, `_fills_col_icon`. `_is_placeholder` and its other readers are unchanged |
| Reading order of texts, images and buttons | `layout_analyzer._content_rows`, stored on `EmailSection.content_rows` | `_fills_icon_callout` via `_row_index`; #598's link list and the column fills (unchanged) |
| Whether the first painted element is a button or overlay, not the surface | `component_renderer._first_bg_is_overlay_or_cta` | `_apply_token_overrides`, `_outer` background branch |

- **Route.** `match_section` has one `td` return after the type match, shared by CE-8, #598 and this rule:
  `col-icon` that does not fit goes to `td`, filled by `_fills_icon_callout`. The scorer offers `col-icon` for one
  small icon with at most `CALLOUT_MAX_TEXTS` texts and at least one text or button.
- **Fill.** `_fills_icon_callout` writes one row per icon, text and button in `content_rows` order, with the row
  builders the column fills use. The icon follows the first text's (else the first button's) `center` or `right`
  alignment.
- **Order in a row.** The y split that makes rows is a helper (`_split_on_axis`) used on x and then on y again,
  so items stacked beside a taller one read top to bottom. A label box spanning its arrow stays label, arrow;
  stacked boxes that overlap by less than half the shorter one are separate lines.
- **Icon beside the block.** `_boxes_to_read`: in a callout (not a navigation section, one image, at most
  `CALLOUT_MAX_TEXTS` texts, no second column), an icon or single button stands beside the texts and buttons in its
  nearest shared frame, when there are two or more. Wholly left of their texts it is read level with the first,
  wholly right of them with the last, and no taller than that line. Below the last text it must be beside the next
  button too, so an icon above a button keeps its place. With no text, the buttons take the texts' place. An arrow
  in a row frame stays with its row, and an icon and a button in a frame of their own move together. Longer lists
  keep their rows, which #598's link list reads.
- **Columns.** A single `ColumnGroup` no longer splits the section: an icon beside one column frame is ordered
  against that column's texts.
- **Sample copy.** A callout on the `td` route shows every text, sample or not. `_fits_col_icon` counts a longer
  text with a sample phrase in it as real, so a heading and its body stay in one column. On `col-icon`,
  `_fills_col_icon` puts real texts first and sample ones after. The shared column builder still drops a text
  that contains a sample phrase.
- No schema change, no new seed.

## Tasks

| # | File | Change |
|---|---|---|
| 1 | `app/design_sync/tests/test_icon_callout.py` | Failing tests, written by a separate agent before the fix |
| 2 | `app/design_sync/figma/layout_analyzer.py` | `CALLOUT_MAX_TEXTS`, `_split_on_axis`, `_boxes_to_read`, `_content_rows` |
| 3 | `app/design_sync/component_matcher.py` | `_score_extended_candidates`, `_is_sample_copy`, `_fits_col_icon`, `_fills_icon_callout`, `_fills_col_icon`, the shared `td` return, the VLM refusal |
| 4 | `app/design_sync/component_renderer.py` | a painted link is always CTA chrome |
| 5 | `test_component_matcher.py::test_icon_image_matches_col_icon`, `test_style_follows_text.py::test_padded_col_icon_fits_its_container` | The first asserted the fault; the second only needs a section that routes to `col-icon` |
| 6 | `docs/architecture/opus-figma-to-html-process.md` | what `col-icon` takes |

## Gates

`app/design_sync` tests; all seven cases converted before and after, byte-identical, with identical
`content_rows`; ladder unchanged; `make check-full` with the fidelity gate and no re-stamp; a 600px picture of a
built design before and after.

## Not doing

The full callout look from case 9 (icon beside the text, border, radius); gaps between icon and heading or
between stacked buttons; an image's x position (`ce-17-stacked-image-alignment-not-recorded`); the `#0066cc`
default of a button with no fill; `inner_bg` on a re-routed section; `article-card` and `navigation-bar`
capacity; SOCIAL, CTA or HERO sections with one icon; divider lines inside a callout.
