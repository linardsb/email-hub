# Design styles that never reach the template (#431, CE-13)

Prototyped on `c8677753` by the planning run and reverted. `main` is `c8677753`.

**Epic**: #439. **Base**: `main` @ `c8677753`. **Skill**: `converter-fix`. **Render path**: default renderer; the tree-bridge path is untouched.
**Target cases**: 6, 9, reframe. **Non-target**: 5, 7, 8, 10 (byte-identical).
**Ruling**: Linards, 31 Dec 2026, answer `accept-and-restamp`: "Accept, re-stamp". The drop on reframe `2833:1566` is accepted; cases 6, 9 and reframe are re-stamped with the reason and each moved section written down.

## Goal
53 design styles are emitted but never reach the HTML: event-card 36, cta-button 8, col-icon 7, article-card 2 (census at `c8677753`: 76 lost, of which 23 are in HTML the matcher builds and are excluded by Linards, 28 Dec 2026). The matcher knows which text fills which slot, so it records the text's node id on the fill. The renderer stamps that id on the slot's cell, and the existing `_text_<id>` styles land there. The button step learns to insert as well as replace.

The ticket as written (a `data-role` codemod on 15 templates and a role-keyed applier) is not built: a role carries only the first text's values, event-card's texts differ, col-icon has body text in a heading slot, and it would be a second mechanism deciding what `_text_<id>` already decides.

## Expected size
About 180 changed lines of code and templates across 4 files (observed on the prototype: +79/-100), plus about 150 lines of tests (expected).

## Decisions
- D1: No `data-role`, codemod or role applier. A role carries only the first text's values, and event-card's texts differ.
- D2: The fills are the only owner of "which texts have their own cell". `_build_token_overrides` reads ids from the fills instead of recomputing them.
- D3: `date` and `location` stay as `<span>` slots. Moving them to the `<td>` broke `test_template_chrome_kind[event-card-a]`, and the committed Jev labels name them.
- D4: event-card gets the class `eventcard-bg`, like article-card's `artcard-bg`. Without it case 6 shows cream text on a white card, while the census reports no loss.
- D5: A CTA border property is inserted only on an element that already declares `background-color` or a `border*` property. In cta-button that is the `cta-btn` table and not the link inside it.
- D6: col-icon's hidden mobile copy is deleted and `resptab` becomes `wf`. The converter's stylesheet has `.hide`, `.db` and `.wf` but no `.resptab` or `.show`, so the section is 0px high at 375px today.
- D7: A stroke colour without a weight emits 1px, as `_column_cta_row` does. A weight without a colour emits nothing.
- D8: The fidelity drop on reframe `2833:1566` is accepted and re-stamped (Linards, 31 Dec 2026). The missing card fill #F1F4F9 stays with #438.

## Deferred Items Touching This Plan
| id | match | decision | why |
|---|---|---|---|
| phase-53f-eyebrow-partial-padding-cell-theft | both files | carry forward | `_cell` targeting on eyebrow sections is not touched |
| phase-53g-g3-template-cta-padding-uncovered | both files | carry forward | button padding is not touched |
| phase-53g-g5-pill-white-on-light-latent | matcher | avoid | text colour fallback is not touched |
| ce-10-cta-icon-not-rendered | matcher | carry forward | button icons are not touched |

The other open entries whose `code_refs` name the two Python files are about images, columns, peel rows, dividers and the tree path; none touches text slots, CTA borders, event-card or col-icon.

## Tasks

### 1. `app/design_sync/component_matcher.py`
- `_text_node_id_attrs(text)` beside `_image_node_id_attrs` returns `{"data-node-id": text.node_id}`.
- `_anchored_text_ids(fills)` returns the ids from text fills: `attr_overrides["data-node-id"]`, plus the `<td data-node-id="...">` anchors in `value` and `stacked_before`, HTML-unescaped.
- `_build_token_overrides` takes `fills` (default none). Its per-node loop runs over the texts of `child_content_groups` and `section.texts`, unique by node id, whose id is anchored. Pass `fills` at all six call sites in `match_section` and the VLM rebuild.
- `_per_node_body_texts` stays, but only decides the text-block fill structure.
- `_fills_event_card`: id on `event_name`, `date` and `location`. `description`: one text gives plain text plus the id; two or more give `_per_node_body_html(parts, cell_class="dark-text")`; none gives `""`.
- `_per_node_body_html`: optional `cell_class`, default none.
- `_fills_col_icon`: id on `heading_1` and `heading_2`.
- `_cta_overrides`: D7.

### 2. `app/design_sync/component_renderer.py`
- `_fill_text_slot`: when the fill has a `data-node-id`, stamp it on the nearest `<td` at or before the slot's content.
- `_BG_CLASSES`: add `eventcard-bg`.
- `_cta` branch: `border-color`, `border-width`, `border-radius` and the four corner properties go through one upsert built on `_upsert_style_decl`, under D5. On `border-color`, add `border-style:solid` when the element declares neither `border` nor `border-style`.
- Delete `_replace_cta_css_prop` and its two regex templates.
- `_apply_cta_pair_override`: upsert the four corner properties into the button table's style.
- Keep the rule that `class` or `data-slot` must come before `style`. Match the seven properties by name.

### 3. `email-templates/components/event-card.html`
- `eventcard-bg` on the `_inner` table; `class="dark-text"` on the `date` and `location` cells.

### 4. `email-templates/components/col-icon.html`
- Outer table: class `_outer`, `background-color:#ffffff` in the style, no `bgcolor` attribute. Its `<td>` gets `style="padding:0;"`.
- Delete the hidden mobile copy. The 520px table changes `hide` to `wf`; every `resptab` becomes `wf`. The 32px gutter keeps `hide`.
- Added in the build: the 520px and 244px tables become `width:100%` with those widths as `max-width`, and the two columns `width="50%"`. With the section padding on the outer cell, the fixed widths held case 9's 552px band open to 564px (612px page at a 600px viewport). Outlook ignores `max-width`, so there the content fills the padded cell. Test T11.

### 5. Baselines and docs
- Capture all 7 cases, audit each changed line, then overwrite `expected.html` for 6, 9 and reframe only.
- Fidelity baseline (D8): `make fidelity-gate` in the pinned image, then `make fidelity-restamp CASES="6 9 reframe" FROM=<that scores.json> REASON=...`. Cases 5, 7, 8, 10 are not re-stamped.
- `docs/fidelity-gate.md`: a dated "#431 stamp" entry listing every moved section.
- `docs/style-override-census.md`: a dated note with the new counts and the 23 excluded rows.

## Tests
Seams: `match_section` + `ComponentRenderer.render_section`, and `run_case_conversion`. Sections are minimal Figma-side objects. Each test is written and seen failing before the code change.

| # | Behaviour | Expected |
|---|---|---|
| T1 | event-card with a name, date, location and one more text, each with its own size, weight and colour | each value is on the cell holding that text |
| T2 | event-card with two extra texts | two cells with their own styles, both with class `dark-text` |
| T3 | event-card on a dark band without a card fill; then with one | card surface is the band colour; then the card fill |
| T4 | col-icon with body text on a dark band with 22px padding | text style on the `heading_1` cell; band colour in the style and `bgcolor`; `padding:22px 22px 22px 22px` on the outer cell |
| T5 | cta-button with corners 0/12/12/0 | four corner properties on the `cta-btn` table, none on the link |
| T6 | article-card and event-card button with a 2px stroke | `border-style:solid`, the colour and `2px` on the link |
| T7 | stroke colour without weight; weight without colour | `1px`; no border |
| T8 | cta-pair whose primary button has unequal corners | the corners on the primary table only |
| T9 | census over all committed cases | the lost rows are exactly the 23 excluded ones |
| T10 | col-icon output | no `class="show"` block; content tables carry `wf` |
| T11 | padded col-icon in a 552px container (added in the build) | the section's narrowest width fits the container |

## Acceptance
- AC1: `uv run python scripts/style_override_census.py` reports 23 lost: 16 `_column_image_row`, 6 `_card_image_row`, 1 `_card_text_row`.
- AC2: cases 5, 7, 8 and 10 are byte-identical, and `ladder_snapshot.json` is unchanged.
- AC3: `make fidelity-gate` is green after the re-stamp; reframe `2833:1566` is recorded as the accepted drop.
- AC4: 600px side-by-sides for 6, 9 and reframe; text readable in light and dark mode; case 9's section shows at 375px with no sideways scroll.
- AC5: `make check-full` is green, then `git diff` re-read.
- AC6: the PR names the 23 excluded losses, Linards's 31 Dec ruling on `2833:1566`, and the "not doing" list.

## Not doing
- The 23 losses in HTML the matcher builds (Linards, 28 Dec 2026).
- `data-role` on the 15 templates and the codemod script.
- Button padding, alignment, font and width for template buttons (`phase-53g-g3-template-cta-padding-uncovered` stays open).
- `_cell` targeting on eyebrow sections; the outline-button solid fill; reframe's card fill, radius and padding; case 6's promo read as an event (all #438).
- Bold on part of a line (#432).
- Outlook buttons with unequal corners: one VML `arcsize` cannot express them.
- `event-card-minimal`, `event-card-banner`, event-card's fixed slot order, other seeds using `resptab`.
- Re-stamping cases 5, 7, 8 and 10.
