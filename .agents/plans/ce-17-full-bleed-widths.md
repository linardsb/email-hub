# CE-17: fit full-bleed component widths to their box (#435)

Loop: PIV. Followed `piv-plan-implementation`; the build followed `piv-implement` and `converter-fix`. Factory-owned steps are skipped: branch, commit, PR, issue comments.

Epic: #439. Base: origin/main @ 1f2f6d02. Render path: default (`render_section`).

## Goal
Slate (case 9) renders 648px wide in a 640 viewport. `email-templates/components/col-icon.html:3` is a visible 600px table inside a band row cell with 24px side padding (`render_repeating_group`), so 600 + 2 x 24 = 648. Putting `container_width` there gives 688. Fluid tables also keep `max-width: 600px` in 640 cases (`full-width-image.html:5`), so 640 bands render 600 wide.

`_update_mso_widths` in `component_renderer.py` already decided that a full-bleed 600/640 follows the container, but only inside `<!--[if mso]>` blocks.

## Settled by Linards
- Renderer, not templates: a visible fixed width becomes `100%`, `max-width` becomes `container_width`.
- Scroll only: no analyser change for the logo. R9's logo half stays open.
- `ce-8-full-width-image-600-ghost-in-peel-cell` is carried forward.
- Correct slate's logo picture in the same PR; report the export script fault and the four other pictures.

## Decisions
- D1: one owner. Rename to `_fit_full_bleed_widths`, both branches in it. No sibling pass, no per-slug rule.
- D2: the visible branch touches `<table>` start tags only. `<img>` widths belong to `_fill_image_slot` and `_clamp_img_max_width`.
- D3: literal 600 and 640 only, as before.
- D4: "visible" means outside `_OUTLOOK_ONLY_BLOCK_RE`, which also matches `[if gte mso 9]`.
- D5: the scroll check needs no new field: the full-page PNG is as wide as the page's scroll width.
- D6: no baseline re-stamp. The gate passes without one.

## Deferred items touching this plan
| id | decision | why |
|---|---|---|
| ce-8-full-width-image-600-ghost-in-peel-cell | carry forward | Linards's answer |
| phase-53.7-asset-reexport-prerequisite | carry forward | same script and assets; only one picture is corrected here |
| ce-9-c6-mobile-page-overflow | avoid | other cause; case 6 is 458 wide at 375 before and after (observed, local Chromium) |
| ce-9-peel-row-fixed-width-wrap | avoid | viewports of 600 to 639 |
| phase-53g-g9-img-not-rescaled-with-column | avoid | images, D2 |
| phase-53g-band-item-spacing-defaults-vs-wrapper-padding | avoid | 100% follows whatever padding the row has |
| phase-53f-decorative-image-flag | avoid | not the logo's cause |

## Tasks
1. `data/debug/9/assets/2833_2078.png`, own commit first: the same 436x60 logo pixels at (342, 0) on a transparent 1120x60 canvas. From `structure.json`: frame `2833:2077` is 560x30 at x=2481, image `2833:2078` is 218x30 at x=2652; at scale 2 the offset is (2652 - 2481) x 2 = 342.
2. RED tests (below) and the pure rename.
3. The visible branch in `component_renderer.py`, with `data/debug/{6,9,reframe}/expected.html` regenerated.
4. `docs/fidelity-gate.md`: the scroll check and the picture's exception to the 600px rule.

## Tests
| # | Seam | Expected |
|---|---|---|
| T1 | `render_repeating_group`, container 640, two `col-icon` members | no fixed 600/640 on a visible table; each member's first table is `width="100%"` |
| T2 | `render_section` `full-width-image`, container 700 | visible `max-width` follows the container |
| T3 | `render_section` `col-icon`, container 600 | first visible table is `width="100%"` |
| T4 | `render_section` `full-width-image`, image width override | image `max-width` equals the override |
| T5 | `render_case`, every gated case, pinned image | PNG width equals the frame width |
| T6 | `render_section`, a 600px card in an unpadded 640 section, by both card routes | `width="600"`, `width:100%;max-width:600px` |
| T7 | full converter, 640 frame: a 600px pair, a 560px pair, left-drawn 135px badges (with and without padding), a padded icon above a 576px image | the stack keeps the seed's centred `max-width: 600px`; no image is moved |
| T8 | full converter, 640 frame with side padding, two images as wide as its content box (576px, also with the smaller one first, and 504px) | the stack follows the container; every image cell has the side padding |
| T9 | full converter, 600 frame with 48px padding, two 504px images | only the first cell is padded, as on `main` |

`test_640_outside_mso_block_untouched` pinned the opposite of Linards's first decision above; `test_visible_640_table_fits_its_box` replaces it.

## Acceptance
- T5 green for all seven cases in `make fidelity-gate`; no section drops more than 0.005; `fidelity_baseline.json` unchanged.
- `grep -cE 'width="600"|width: ?600px'` gives 0 on the `expected.html` of cases 6, 9 and reframe.
- Fresh captures of cases 5, 7, 8 and 10 are byte-identical to the base.
- Ladder unchanged. Full-corpus A3 at base, picture only and final; a non-target drop beyond jitter stops for Linards.
- `make check-full` green.

## Out of scope
- Template edits, Outlook ghost widths inside band rows and peel cells, visible `<td>`/`<div>`/`<video>` widths, column sub-widths.
- Fixing `scripts/export-case-assets.py`, and the four other pictures that hold the bare image instead of its frame.
- Re-stamping the fidelity baseline.

## Amendments (2026-12-28, build)
- **Stacked images.** Review found that a second full-width image in a section kept a 600px cap from `_stacked_image_row` (`component_matcher.py`) while the first now fills 640, so the two no longer lined up. The cap is now the image's own design width, as the primary image already had. `_card_image_row` shared the same rule and gets the same cap.
- **Two-column article seeds.** `article-2`, `article-reverse` and `editorial-1` to `editorial-4` hold fixed 300px columns, so they still render 648 wide in a padded band (observed, before and after). New ledger entry: `ce-17-fixed-inner-columns-hold-band-table-open`.
- **Design-set widths (product review and review, fixed).** The pass runs after design values are filled in, so it also turned a card the design makes 600 wide into 100%: in an unpadded 640 section the card filled 640, and image stacks lost their 20px offset. Now a card the design sized (Rule 11: `align="center"` plus class `wf`, which no full-bleed table has in a seed the matcher picks) keeps its width as `max-width` and still shrinks in a padded band. Running the pass before the fills was tried and dropped: it moves slate's section background onto the `col-icon` table, under dark text.
- **Tests trimmed (test check, fixed).** The `[if gte mso 9]` test is removed, and T2 renders once, at 700, without the Outlook ghost.
- **Image placement (review and product review, fixed).** The second build centred narrow images. That was a guess, because the converter records no x for an image: left-drawn badges jumped to the middle, and the second image of a padded stack went to x 0. The centring is gone. `_images_fill_section` now asks whether every image spans the section's content box. If so, the stack follows the container and every image cell gets the section's side padding (`_pad_stacked_image_cells`; the `_cell` override reaches only the first). If not, the seed keeps its centred 600px box, as on `main`. In a 600 email a stack with an image under 540px keeps its output. Cost: a 640px banner stacked with an icon stays 600 wide, as on `main`. Ledger: `ce-17-design-600-loses-margin-in-unpadded-640-section` is closed for 600px cards and stacks only; `ce-17-stacked-image-alignment-not-recorded` holds the rest.
