# Footer: the added links and legal lines take a colour that reads on the footer's fill (issue-438-footer-link-colours)

**Epic**: #439, cut from #438. **Base**: `main` @ `28e4d693`. **Builds on**: #661 (`.agents/plans/issue-438-unfilled-buttons.md`).
**Loop**: R-PIV (broken behaviour; root cause below). **Render path**: default renderer.
**Target cases**: 5 and 7. **Non-target**: 6, 8, 9, 10, reframe (byte-identical).

## Root cause
- `_FOOTER_LINK_STYLE` (`#0066cc`), `_FOOTER_LEGAL_TEXT_STYLE` (`#666666`) and `_FOOTER_UNSUB_CELL_STYLE` (no colour) in
  `app/design_sync/component_matcher.py` are constants. `_footer_legal_html` receives only the design system, so no fill
  or text colour can reach them.
- The separator cell has no class, so dark mode never recolours the separators.
- The matcher is also too early to know the fill. Painted fill behind the added line, read from rendered footers
  (observed, throwaway script on `28e4d693`):

| Footer | Painted |
|---|---|
| no fill | `#f5f5f5` (the template's own) |
| `bg_color #000000` | `#000000` |
| `container_bg #123456` only, or with a white `bg_color` | `#123456` |
| gradient only, fallback `#222222` | `#222222` |
| `inner_bg #000000` only, or with a `bg_color` | `#f5f5f5` (the template has no inner card) |

- Contrast before (observed, `contrast_ratio`): `#0066cc` on `#000000` 3.77; `#666666` on `#000000` 3.66; black on
  `#000000` 1.0; `#0066cc` on `#F4F4F4` 5.06.

## Decisions
- D1: The colour is decided in the renderer, after the token overrides, from `_surface_behind`. This adds no copy of the
  fill's precedence and no copy of `#f5f5f5` in Python.
- D2: **Rule.** Take the first text in design order whose own node colour is a valid hex and reaches 4.5:1 on the
  surface. Otherwise `#ffffff` if it reaches 4.5:1, else `#000000`. One of the two always does (derived: the worst case
  is sqrt(1.05 / 0.05) = 4.58). Only node colours count, not run colours: an accent link is not "the footer's text".
- D3: Links, separators and legal lines all take that one colour. Links stay underlined.
- D4: The separator cell gets `class="footer-text"`. The links keep `footer-link`. No new CSS: the style block is in
  every email, so a new rule would change all seven outputs.
- D5: The 3.0 constant in `app/shared/color.py` stays. `is_readable` gains a keyword `minimum`.
- D6: Included older bug: `_render_text_runs` gave a footer link `#0066cc` when neither the run nor the node has a
  colour, beside text that falls back to `#333333`. The `link_fallback` parameter goes and both callers use
  `_safe_color(text.text_color)`.

## Tasks
| # | File | Change |
|---|---|---|
| 1 | `app/design_sync/tests/test_footer_link_colours.py`, `app/shared/tests/test_color.py` | the table below, red first |
| 2 | `app/shared/color.py` | `is_readable(..., *, minimum=_MIN_READABLE_CONTRAST)` |
| 3 | `app/design_sync/component_matcher.py` | the added lines name no colour; separator cell class; `link_fallback` removed |
| 4 | `app/design_sync/component_renderer.py` | one step after `_apply_token_overrides` colours the `footer_legal` cell |
| 5 | `data/debug/{5,7}/expected.html` | recaptured: four changed lines each |
| 6 | `data/debug/content_check_allowlist.yaml` | both `default_blue` entries deleted |
| 7 | `data/debug/fidelity_baseline.json`, `docs/fidelity-gate.md` | re-stamped only if a target section moves |

## Tests
Designs are `DesignNode` trees through the stored document and `convert_document`, never email HTML.

| # | Design | Expected |
|---|---|---|
| T1 | dark footer `#000000`, text `#FFFFFF`; with and without project footer settings | every added link, separator and legal or address line is `#FFFFFF`, at least 4.5:1. Fails before the fix |
| T2 | light footer `#F4F4F4`, text `#000000`; with and without settings | all `#000000`, at least 4.5:1, no `#0066cc` in the email |
| T3 | no fill of its own, text `#111111`; also no fill inside a `#123456` wrapper with white text | readable on `#f5f5f5`; readable on `#123456` |
| T4 | text only `#222222` on `#000000`; then `#222222` followed by a `#FFFFFF` text | `#ffffff` both times; the design's `#222222` text keeps its colour |
| T5 | text `#1a1a1a` on `#767676` (3.83:1) | `#ffffff` (4.54:1). Proves 4.5 and not 3.0 |
| T6 | text `#ffffff` on `#808080` | `#000000` |
| T7 | no text colour, and a malformed colour given directly to a section | white or black by D2; the malformed value never reaches the HTML |
| T8 | T1 and T2 in the email's dark-mode block | links `#8ecae6`; separators and legal lines `#b0b0b0`; all at least 4.5:1 on `#1a1a2e` |
| T9 | T1 | one added line; `{{unsubscribeUrl}}` and `{{preferencesUrl}}` unchanged; the three links underlined |
| T10 | cases 5 and 7 | links and separators reach 4.5:1 on `#000000` and `#F4F4F4`; no `#0066cc` |
| T11 | T1's output through `DesignImportService._fix_text_contrast` | still at least 4.5:1 |
| T12 | a footer link whose run and node have no colour | the link takes the same colour as its cell. Fails before the fix |

`test_footer_text_runs_keep_their_defaults` pins the old blue and changes with D6.

## Deferred items touching this plan
| id | decision | why |
|---|---|---|
| `ce-2-tree-path-drops-footer-text` | avoid | The tree path strips tags from text slots; off by default |
| `issue-438-fixed-width-seed-keeps-white-surface` | carry forward | About `cta-pair` and `hero-text`; the footer template takes its band colour |
| `phase-53f-eyebrow-partial-padding-cell-theft` | avoid | Same file, unrelated padding rule |

## Found while building
- A gradient over another solid fill: the first build judged the added line on the solid, which only Outlook shows,
  and the checks returned it. The footer step asks `_surface_behind` for a gradient's stops (`gradient_stops=True`),
  and the line must reach 4.5:1 on each. Unfilled button labels keep the solid: their VML button is what Outlook shows,
  on that solid. The footer line is one element for both clients, so on a white solid under a near-black gradient
  Outlook shows it weak; no colour reads on both.
- The added line's cell had `mso-line-height-rule` without a `line-height`. Fixed here (`engineering.md`, "What a stage
  finds", 1); `email-footer.html` has the same omission and stays.
- Case 5 `2833:1738` moves by -0.0031 and case 7 `2833:2067` by +0.0010, both inside the margin. Re-stamped.

## Not doing
Whether the line appears, its wording and the placeholder privacy address; the design's own low-contrast text; the
design text's dark-mode colours; the `#333333` fallback for uncoloured design text; `email-footer.html` and other footer
templates; the shared 3.0 minimum; `_fix_text_contrast`; a footer's inner card.

## Gates
`make check-full` with section counts unchanged; the fidelity gate (targets 5 `2833:1738`, 7 `2833:2067`, any other
section beyond 0.005 stops for Linards); A3 before and after; 600px side-by-sides of cases 5 and 7, light and dark.
