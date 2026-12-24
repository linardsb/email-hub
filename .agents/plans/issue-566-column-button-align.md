# Column buttons follow the design's horizontal alignment (#566)

Loop: R-PIV. Root-cause analysis from `piv-investigate-issue`; built with `piv-implement-issue` and `.claude/skills/converter-fix/SKILL.md`. Epic: #439. Base: origin/main @ cd1db394.

## Root cause

- A column button is centred because its cell inherits `text-align: center` from the seed (`email-templates/components/column-layout-{2,3,4}.html:4`).
- `_column_cta_row` (`app/design_sync/component_matcher.py`) opens a bare `<td>`, because `ButtonElement` carries no alignment.
- `_walk_for_buttons` (`app/design_sync/figma/layout_analyzer.py`) sees the button without its parent frames, so the design's placement is lost at extraction.
- Not a regression: `_column_cta_row` dates from `c3f7fcd8` (Phase 53 B2).

## The rule

One owner: `_button_align` in `layout_analyzer.py`, called only from `_walk_for_buttons`, stored as `ButtonElement.align` (`left` / `center` / `right`, `None` = unknown).

Geometry only. An absent `primary_axis_align` is ambiguous: Penpot sets `layout_mode` but never the axis fields. Node `x` is absolute on both sources (Figma `absoluteBoundingBox`, Penpot `selrect`), so a button and its ancestors compare directly.

1. Start with the button's box. Missing `x` or `width`: `None`.
2. Per ancestor, innermost first, up to the walk's root:
   - no `x` or `width`: `None`;
   - `HORIZONTAL` ancestor: widen the box to its visible, measured children, so buttons sharing a row are placed as one;
   - gaps are measured to the ancestor's content box (frame minus side padding);
   - total slack <= 2px: the box fills the frame and says nothing, so climb with the ancestor's own box;
   - otherwise the nearest of left, centre and right.
3. Nothing decided: `None`, which keeps the seed's centring.

## Tasks

| # | File | Change |
|---|---|---|
| 1 | `app/design_sync/tests/test_column_button_align.py` (new), `test_section_cache.py`, `test_mjml_templates.py`, `test_bridge_roundtrip.py` | RED tests T1 to T9 |
| 2 | `app/design_sync/figma/layout_analyzer.py` | `ButtonElement.align`, `_button_align`, `ancestors` on `_walk_for_buttons` |
| 3 | `app/design_sync/email_design_document.py`, `data/schemas/email-design-document-v{1,2}.json` | carry the optional field; no version bump (CE-16 precedent) |
| 4 | `app/design_sync/component_matcher.py` | `_column_cta_row` opens `<td align style="text-align">`; the VML twin shares the cell |
| 5 | `app/design_sync/mjml_templates/content_{two,three,multi}_col.mjml.j2` | `align` on `mj-button` (MJML centres by default) |
| 6 | `app/design_sync/section_cache.py` | `align` in the button entry of the cache key |
| 7 | `data/debug/{5,7}/expected.html`, `data/debug/fidelity_baseline.json`, `docs/fidelity-gate.md` | audited regen, then a re-stamp after the gate passes on the old baseline |

## Tests

| # | Behaviour |
|---|---|
| T1 | VERTICAL column > HORIZONTAL full-width frame > narrower button at the left edge renders `<td align="left" style="text-align:left;">` |
| T2 | the same tree centred gives `center`; at the right edge gives `right` |
| T3 | a hug wrapper the size of the button makes the rule climb |
| T4 | two buttons in one centred row both give `center` |
| T5 | side padding on the column, button at the content edge: `left` |
| T6 | missing `x`, or a button filling the column: `None`, bare `<td>` |
| T7 | in the Outlook view the `v:roundrect` sits inside the aligned `<td>` |
| T8 | sections differing only in button `align` hash differently |
| T9 | the three MJML column templates emit `align` when set and nothing when `None` |

## Cases

Targets: 5 and 7. Non-targets, expected byte-identical: 6, 8, 9, 10, reframe. The ladder must not move.

## Out of scope

- Single-column buttons under a text block (`CompositeSlot.align`), such as maap "Discover". A follow-up can read `ButtonElement.align`.
- CTA seed templates and `_cta` slots (#431, CE-13); seed `text-align` and baked widths (#435).
- HTML and MJML imports: no design geometry, so `align` stays `None`.
- Other button properties missing from the section-cache key.

## Deferred items touching this plan

`phase-53g-g5-pill-white-on-light-latent` (`_column_cta_row`) and the `ce-10-*` icon entries (`_walk_for_buttons`): carried forward. No open entry covers button alignment.
