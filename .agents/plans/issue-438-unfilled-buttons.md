# A button with no fill in the design renders transparent (issue-438-unfilled-buttons)

**Epic**: #439, cut from #438. **Base**: `main` @ `d1835b21`. **Builds on**: `.agents/plans/ce-11-vml-every-button.md`.
**Loop**: R-PIV (broken behaviour; root cause below). **Render path**: default renderer; the tree bridge is untouched.
**Target cases**: 5, 6, 9. **Non-target**: 7, 8, 10, reframe (byte-identical).

## Root cause
- Case 5 shows blue: both code-built builders (`_column_cta_row`, `_fills_text_block`) fall back to `#0066cc`, while
  their Outlook twin passes `None` = transparent.
- Cases 6 and 9 show the template's colour: `_cta_overrides` emits nothing when there is no fill, so the sample fill
  survives; `_apply_vml_buttons` reads the same missing fill as transparent.
- Both guess, because `fill_color is None` means three things: the design has no fill; the paint is a gradient or image
  the parser skipped (`figma/service.py`, `_parse_visual_props`); or the producer never read a fill (HTML and MJML
  importers, older stored documents).
- **Root cause**: "the design has no fill" is never recorded as a fact, so each builder decides alone. Long-standing,
  not a regression.

## Goal
Record the fact once, when the button is extracted. One rule turns it into a fill. HTML and Outlook both take that
value. Everything whose fill is merely unknown keeps today's HTML.

## Out of scope
- Tree bridge (`tree_bridge.py`): off by default; `ButtonSlot.bg_color` must be a hex and the scaffolder shares it.
- MJML templates (`mjml_templates/`): they ignore every design fill.
- `product-grid`: no design colour, border or Outlook twin reaches its buttons, filled or not.
- Penpot: its parser reads no strokes, so an outlined button would become bare text. Its buttons stay "unknown".
- Filled buttons: label fallback (ledger g5), and `class="cta"` seeds that keep their sample colour when filled.
- Solid fills with alpha 0: they already blend to the background colour and count as filled.
- Template choice, button padding, icons, footer links, and dark-mode colour of ordinary text.

## Decisions
- D1: The fact is **positive**: `unfilled: bool = False` on the button. False means "filled or unknown", so importers,
  old documents and hand-built records keep today's HTML with no edit.
- D1b: The parser's flag has **three** states, and only `False` from the Figma parser allows `unfilled`. Stored design
  snapshots are reloaded without a re-parse, so a two-state flag would read an old snapshot's gradient as unfilled.
- D2: No new token override. A `background-color` override never reaches `class="cta"` tables, `<td>` fills or
  `hero-2cta`. `_apply_vml_buttons` already isolates each template button's own markup, so the HTML is repainted there
  from the same `VmlButton` record Outlook gets.
- D3: When unfilled, omit `background-color` and `bgcolor`. `bgcolor="transparent"` is invalid.
- D4: A fill that is not one solid colour keeps the colour the HTML shows today, and Outlook now takes that same
  colour instead of transparent. HTML for these buttons does not change.
- D5: A missing label colour on an unfilled button is filled in once per section, before any builder runs, so text,
  column, template and Outlook all read `btn.text_color`. Dark `#1a1a1a` where readable on the surface, else
  `#ffffff`. Filled and unknown buttons keep their fallback, so the g5 ledger entry stays open.
- D6: Dark mode. Without this step case 5's black label would sit on the dark-mode surface `#1a1a2e`. Reuse the
  existing `dark-text` and `cta-ghost` classes, added only where the surface flips and the label cannot be read on it.
  No new CSS: the style block is in every email, so a new rule would change all seven outputs.
- D7: No feature flag: a filled button's output is unchanged.

## Deferred Items Touching This Plan
| id | match | decision | why |
|---|---|---|---|
| `phase-53g-g5-pill-white-on-light-latent` | `_column_cta_row`, `_fills_text_block` | carry forward | A filled light pill still falls back to white. One `notes` line added: the unfilled half is covered here |
| `phase-53g-g3-template-cta-padding-uncovered` | template CTAs | carry forward | Padding is out of scope |
| `ce-10-cta-icon-not-rendered` | `_fills_cta` | carry forward | Icons are out of scope |
| `phase-53g-g4-tree-html-slot-row-shape`, `ce-9-tree-path-corpus-compile-fallback` | `tree_bridge.py` | avoid | Flag off; see Out of scope |
| `ce-19-dsl-path-container-strokes-and-button-icons` | `dsl/` | avoid | Only the fill line in `dsl/cells.py` changes |

## Tasks
1. `protocol.py`, `figma/service.py`, `services/_serialization.py`, `diagnose/report.py`:
   `DesignNode.uncaptured_fill: bool | None`. True: a visible paint that neither `fill_color` nor `image_ref` holds.
   False: the parser looked and found none. None: nobody looked.
2. `figma/layout_analyzer.py`: `ButtonElement.unfilled`. `_walk_for_buttons` sets it only when `uncaptured_fill is
   False`, the frame has no `fill_color` and no `image_ref`, and no painted child or ancestor has the same box (within
   0.9 on width and height). A rectangle behind the label, or a filled frame wrapped tightly around the button, is a
   fill in the design.
3. `email_design_document.py` and both JSON schemas: `DocumentButton.unfilled`, carried both ways. Production renders
   from the stored document, so a missed converter here would make the fix do nothing in the app.
4. `component_matcher.py`: `_button_fill(btn, shown)` is the rule, used by both code-built builders for the anchor and
   its twin; `_with_readable_labels` fills in missing label colours before any builder runs, judged on the design's
   surface.
5. `component_renderer.py`: `_apply_vml_buttons` uses `_button_fill` and repaints an unfilled button's template markup;
   `keep_unfilled_labels_readable(html, css)` corrects a label nobody can see and handles dark mode.
6. `converter_service.py`: call the dark-mode step on the assembled email, where the surfaces exist.
7. `dsl/cells.py`: fill from `_button_fill`.
8. Fixtures: `"uncaptured_fill": false` on every node of the seven `structure.json` files. False is derived: each
   `tokens.json` lists no gradient and no file has an INSTANCE or COMPONENT node. `expected.html` for 5, 6 and 9, the
   DSL golden, the content-check allow-list, the g5 ledger note.

## Tests
**Seams**: `match_section` then `ComponentRenderer.render_section`; `FigmaDesignSyncService._parse_node`; `DocumentButton`; the full
case conversion. New file `app/design_sync/tests/test_unfilled_buttons.py`. Designs are `DesignNode` trees, never email
HTML.

| # | Seam | Behaviour | Expected value | Source |
|---|---|---|---|---|
| T1 | text section and column button (parametrised) | no fill, 2px outline | no background on the anchor; `border:2px solid` design colour; Outlook `fill="f"`, same stroke and label colour | acceptance |
| T2 | same two | no fill, no outline | no background, no border; `fill="f"`, `stroke="f"` | invariant |
| T3 | same two, on a white band, a `#2B2B2B` one, a white card on a dark band, and a dark gradient with no solid | no fill, no label colour | label `#1a1a1a`, `#ffffff`, `#1a1a1a`, `#ffffff`; the same in the Outlook `<center>` | invariant |
| T4 | template buttons from Figma trees: `event-card` or `article-card` (fill on the anchor), `cta-button` (fill on the table) | T1 to T3 | as T1 to T3, and no seed colour left in the button | acceptance |
| T5 | every slug in `_cta_slugs()`, with and without an outline | nothing of the seed's fill or border survives | no `bgcolor` or background inside the twin; one border with the design's stroke around the padding, with `border-collapse:separate` on a table, or none; label = design colour in both views | desired outcome |
| T6 | `hero-block` | unfilled, no label colour | label `#ffffff` | D5 |
| T7 | the Figma parser, raw node to `DesignNode` | gradient only; image on INSTANCE; image with no `imageRef`; gradient over a solid; hidden gradient; image on FRAME | True; True; True; `fill_color` set; False; False with `image_ref` set | invariant |
| T8 | text section, column and template | a button with an uncaptured paint or an image, one covered by an image or solid RECTANGLE, one tightly wrapped by a gradient frame | HTML as on `d1835b21`; Outlook `fillcolor` equals the HTML colour | invariant |
| T8b | `_node_from_dict` then text section | a stored node without the key (an old snapshot) | `unfilled` False; HTML as on `d1835b21` | D1b |
| T9 | `DocumentButton` and both schemas | `unfilled` survives to_json, from_json and to_button_element; a button without the key | True; False, and it renders as on `d1835b21` | D1 |
| T10 | HTML importer button (bg-coloured `<a>`) from an existing importer fixture | not unfilled | `unfilled` False | D1 |
| T11 | filled button beside an unfilled one in one text section | no leak either way | each keeps its own fill, stroke and corners | invariant |
| T12 | case 5, 6 and 9 conversion | the three named buttons, both views | no fill; outline and label from the item's table | acceptance |
| T13 | `keep_unfilled_labels_readable` through case 5; through a light inner card inside a column section | flipped surface; dark-painted card | case 5 anchor carries `dark-text`; label readable on the colour the CSS gives its surface in every case | D6 |
| T14 | `cta-button` with an unfilled button | dark mode | label readable on a surface that stays white, which a kept `cta-btn` breaks (the last T13 row) | D6 |

## Found in the build
- A template can paint another surface than the design has: `text-block` and `cta-button` draw no nested card,
  `cta-pair` stays white on a dark section, the page shows through an unfilled section. So the last word on a label
  falls on the assembled email: below 1.7:1 on the surface really painted, it becomes `#1a1a1a` or `#ffffff`. Above
  that the design's own colour stays, also where it is under 3:1.
- A rectangle behind the button's frame, or deeper inside it, also counts as its fill.
- The email's stylesheet collapses table borders, and a collapsed border ignores `border-radius`. A seed whose button
  box is a `<table>` or `<td>` showed a square outline; the repaint sets `border-collapse:separate` on that table.
- An image fill without an `imageRef` also counts as an uncaptured paint.
- `dark-text` and `cta-ghost` are decided separately, for the label and for the outline. The step also reaches a button
  whose fill is unknown when its template never painted one, because it is see-through too.
- Case 9's button sits in section `2833:2132`. All three target sections rose by more than 0.005 and were re-stamped.

## Acceptance
1. RED run of the tests quoted, then green.
2. `make check-full` green, `git diff` re-read after it, section counts unchanged.
3. Cases 5, 6 and 9 rendered at 600px light, 600px dark and 375px beside their `manual_component_build.html`.
4. A3 before and after. Only case 5 has its reference in this checkout; the seven-case fidelity gate covers the rest.
5. Every figure in the pull request tagged observed, derived or expected.
