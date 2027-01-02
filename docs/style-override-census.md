# Style override census (CE-12)

**Status:** #430, plan `.agents/plans/ce-12-style-override-census.md`. **Date:** 2026-12-24.
**Provenance:** `uv run python scripts/style_override_census.py` at `937455eb` (converter code identical to `main` @ `34df72ee`).
Every count in a table is observed from that run unless a line says otherwise.
**Scope:** the 7 committed cases (5, 6, 7, 8, 9, 10, reframe). All are Email Love designs, so the counts are biased towards that style.

A `TokenOverride` is one design value (a colour, a font size) the converter tries to write into a template.
A no-op is an override that leaves the HTML unchanged.

## 1. Answer

The counts support #431 for four templates and one missing case in the applier, not for all 15 templates.

| Question | Count (observed) |
|---|---|
| Overrides emitted | 982, in 92 sections |
| Changed nothing (no-op) | 536 (55%, derived: 536 / 982) |
| Design style missing from the output (lost) | 82 (15% of no-ops, derived: 82 / 536) |

- **The brief's "wrong if" is not met.** It drops #431 when no-ops are near zero. They are 55%.
- **The raw count overstates the problem.** 453 of the 536 no-ops lose nothing: the element already has the value, from the matcher, another override or a default.
- **The losses are concentrated.** `event-card` holds 36 of the 82, in 2 sections. Six of the 15 templates lose nothing.
- **Input for #431, not a decision.** Sorted by where the fix would go (derived from section 5):
  - 51 losses are in four templates: `event-card` 36, `col-icon` 7, `navigation-bar` 6, `article-card` 2.
  - 8 are a missing case in the applier, seen on `cta-button`.
  - 23 are in HTML the matcher builds, where a `data-role` attribute added to templates changes nothing.
  - Adding `data-role` to the other ten templates may still suit a single role-keyed applier, but it would recover no loss counted here.

## 2. Templates used at runtime

The 7 cases use exactly 15 templates, so the "top 15" is every template used, not a selection.
The three most-used templates lose 0, 0 and 8.

| rank | template | sections | emitted | no-op | lost | cases (sections) |
|---|---|---|---|---|---|---|
| 1 | full-width-image | 22 | 34 | 0 | 0 | 10 (3), 5 (4), 6 (2), 7 (3), 8 (4), 9 (2), reframe (4) |
| 2 | text-block | 18 | 321 | 42 | 0 | 10 (3), 5 (2), 6 (1), 7 (4), 8 (3), 9 (2), reframe (3) |
| 3 | column-layout-2 | 15 | 194 | 155 | 8 | 10 (3), 7 (4), 8 (2), reframe (6) |
| 4 | td | 7 | 64 | 56 | 7 | 5 (2), 6 (4), 7 (1) |
| 5 | column-layout-3 | 6 | 78 | 65 | 4 | 10 (2), 5 (1), 7 (2), 9 (1) |
| 6 | divider | 4 | 12 | 0 | 0 | 5 (2), 9 (2) |
| 7 | social-icons | 4 | 88 | 81 | 0 | 10 (1), 6 (1), 8 (1), 9 (1) |
| 8 | column-layout-4 | 3 | 34 | 30 | 4 | 5 (1), 7 (1), 8 (1) |
| 9 | spacer | 3 | 1 | 1 | 0 | 10 (2), 5 (1) |
| 10 | article-card | 2 | 20 | 2 | 2 | 10 (1), 9 (1) |
| 11 | cta-button | 2 | 16 | 8 | 8 | reframe (2) |
| 12 | email-footer | 2 | 40 | 36 | 0 | 5 (1), 7 (1) |
| 13 | event-card | 2 | 64 | 46 | 36 | 6 (1), reframe (1) |
| 14 | col-icon | 1 | 8 | 8 | 7 | 9 (1) |
| 15 | navigation-bar | 1 | 8 | 6 | 6 | 5 (1) |

## 3. No-ops per template and property

`_text_*` and `_image_*` stand for one target per design node.

| template | target | property | no-op | lost |
|---|---|---|---|---|
| article-card | _cta | border-color | 1 | 1 |
| article-card | _cta | border-width | 1 | 1 |
| col-icon | _body | color | 1 | 1 |
| col-icon | _body | font-family | 1 | 1 |
| col-icon | _body | font-size | 1 | 1 |
| col-icon | _body | font-weight | 1 | 0 |
| col-icon | _body | line-height | 1 | 1 |
| col-icon | _body | text-align | 1 | 1 |
| col-icon | _cell | padding | 1 | 1 |
| col-icon | _outer | background-color | 1 | 1 |
| column-layout-2 | _body | color | 12 | 0 |
| column-layout-2 | _body | font-family | 12 | 0 |
| column-layout-2 | _body | font-size | 12 | 0 |
| column-layout-2 | _body | font-weight | 12 | 0 |
| column-layout-2 | _body | line-height | 12 | 0 |
| column-layout-2 | _body | text-align | 12 | 0 |
| column-layout-2 | _body | text-decoration | 1 | 0 |
| column-layout-2 | _cta | background-color | 4 | 0 |
| column-layout-2 | _cta | border-radius | 4 | 0 |
| column-layout-2 | _cta | color | 4 | 0 |
| column-layout-2 | _heading | color | 9 | 0 |
| column-layout-2 | _heading | font-family | 9 | 0 |
| column-layout-2 | _heading | font-size | 9 | 0 |
| column-layout-2 | _heading | font-weight | 9 | 0 |
| column-layout-2 | _heading | line-height | 9 | 0 |
| column-layout-2 | _heading | text-align | 9 | 0 |
| column-layout-2 | _image_* | border-bottom-left-radius | 4 | 4 |
| column-layout-2 | _image_* | border-bottom-right-radius | 4 | 0 |
| column-layout-2 | _image_* | border-top-left-radius | 4 | 4 |
| column-layout-2 | _image_* | border-top-right-radius | 4 | 0 |
| column-layout-3 | _body | color | 5 | 0 |
| column-layout-3 | _body | font-family | 5 | 0 |
| column-layout-3 | _body | font-size | 5 | 0 |
| column-layout-3 | _body | font-weight | 5 | 0 |
| column-layout-3 | _body | line-height | 5 | 0 |
| column-layout-3 | _body | text-align | 5 | 0 |
| column-layout-3 | _cta | background-color | 3 | 0 |
| column-layout-3 | _cta | border-radius | 3 | 0 |
| column-layout-3 | _cta | color | 3 | 0 |
| column-layout-3 | _cta_primary | background-color | 3 | 0 |
| column-layout-3 | _cta_primary | border-radius | 3 | 0 |
| column-layout-3 | _cta_primary | color | 3 | 0 |
| column-layout-3 | _cta_secondary | background-color | 3 | 0 |
| column-layout-3 | _cta_secondary | border-radius | 3 | 0 |
| column-layout-3 | _cta_secondary | color | 3 | 0 |
| column-layout-3 | _image_* | border-bottom-left-radius | 2 | 2 |
| column-layout-3 | _image_* | border-bottom-right-radius | 2 | 0 |
| column-layout-3 | _image_* | border-top-left-radius | 2 | 2 |
| column-layout-3 | _image_* | border-top-right-radius | 2 | 0 |
| column-layout-4 | _body | color | 2 | 0 |
| column-layout-4 | _body | font-family | 2 | 0 |
| column-layout-4 | _body | font-size | 2 | 0 |
| column-layout-4 | _body | font-weight | 2 | 0 |
| column-layout-4 | _body | letter-spacing | 1 | 0 |
| column-layout-4 | _body | line-height | 2 | 0 |
| column-layout-4 | _body | text-align | 2 | 0 |
| column-layout-4 | _cta | background-color | 1 | 0 |
| column-layout-4 | _cta | border-radius | 1 | 0 |
| column-layout-4 | _cta | color | 1 | 0 |
| column-layout-4 | _cta_primary | background-color | 1 | 0 |
| column-layout-4 | _cta_primary | border-radius | 1 | 0 |
| column-layout-4 | _cta_primary | color | 1 | 0 |
| column-layout-4 | _cta_secondary | background-color | 1 | 0 |
| column-layout-4 | _cta_secondary | border-radius | 1 | 0 |
| column-layout-4 | _cta_secondary | color | 1 | 0 |
| column-layout-4 | _image_* | border-bottom-left-radius | 2 | 2 |
| column-layout-4 | _image_* | border-bottom-right-radius | 2 | 0 |
| column-layout-4 | _image_* | border-top-left-radius | 2 | 2 |
| column-layout-4 | _image_* | border-top-right-radius | 2 | 0 |
| cta-button | _cta | border-bottom-left-radius | 2 | 2 |
| cta-button | _cta | border-bottom-right-radius | 2 | 2 |
| cta-button | _cta | border-top-left-radius | 2 | 2 |
| cta-button | _cta | border-top-right-radius | 2 | 2 |
| email-footer | _body | color | 2 | 0 |
| email-footer | _body | font-family | 2 | 0 |
| email-footer | _body | font-size | 2 | 0 |
| email-footer | _body | font-weight | 2 | 0 |
| email-footer | _body | line-height | 2 | 0 |
| email-footer | _body | text-align | 2 | 0 |
| email-footer | _text_* | color | 4 | 0 |
| email-footer | _text_* | font-family | 4 | 0 |
| email-footer | _text_* | font-size | 4 | 0 |
| email-footer | _text_* | font-weight | 4 | 0 |
| email-footer | _text_* | line-height | 4 | 0 |
| email-footer | _text_* | text-align | 4 | 0 |
| event-card | _cta | border-color | 1 | 1 |
| event-card | _cta | border-width | 1 | 1 |
| event-card | _heading | color | 2 | 2 |
| event-card | _heading | font-family | 2 | 2 |
| event-card | _heading | font-size | 2 | 2 |
| event-card | _heading | font-weight | 2 | 2 |
| event-card | _heading | letter-spacing | 1 | 1 |
| event-card | _heading | line-height | 2 | 2 |
| event-card | _heading | text-align | 2 | 1 |
| event-card | _text_* | color | 5 | 4 |
| event-card | _text_* | font-family | 5 | 4 |
| event-card | _text_* | font-size | 5 | 4 |
| event-card | _text_* | font-weight | 5 | 3 |
| event-card | _text_* | letter-spacing | 1 | 1 |
| event-card | _text_* | line-height | 5 | 4 |
| event-card | _text_* | text-align | 5 | 2 |
| navigation-bar | _heading | color | 1 | 1 |
| navigation-bar | _heading | font-family | 1 | 1 |
| navigation-bar | _heading | font-size | 1 | 1 |
| navigation-bar | _heading | font-weight | 1 | 1 |
| navigation-bar | _heading | line-height | 1 | 1 |
| navigation-bar | _heading | text-align | 1 | 1 |
| social-icons | _body | color | 4 | 0 |
| social-icons | _body | font-family | 4 | 0 |
| social-icons | _body | font-size | 4 | 0 |
| social-icons | _body | font-weight | 4 | 0 |
| social-icons | _body | letter-spacing | 1 | 0 |
| social-icons | _body | line-height | 4 | 0 |
| social-icons | _body | text-align | 4 | 0 |
| social-icons | _text_* | color | 9 | 0 |
| social-icons | _text_* | font-family | 9 | 0 |
| social-icons | _text_* | font-size | 9 | 0 |
| social-icons | _text_* | font-weight | 9 | 0 |
| social-icons | _text_* | letter-spacing | 2 | 0 |
| social-icons | _text_* | line-height | 9 | 0 |
| social-icons | _text_* | text-align | 9 | 0 |
| spacer | _outer | background-color | 1 | 0 |
| td | _body | color | 7 | 0 |
| td | _body | font-family | 7 | 0 |
| td | _body | font-size | 7 | 0 |
| td | _body | font-weight | 7 | 0 |
| td | _body | line-height | 7 | 1 |
| td | _body | text-align | 7 | 0 |
| td | _image_* | border-bottom-left-radius | 3 | 3 |
| td | _image_* | border-bottom-right-radius | 3 | 0 |
| td | _image_* | border-top-left-radius | 3 | 3 |
| td | _image_* | border-top-right-radius | 3 | 0 |
| td | _inner | background-color | 1 | 0 |
| td | _inner | border-radius | 1 | 0 |
| text-block | _cta | background-color | 7 | 0 |
| text-block | _cta | border-bottom-left-radius | 1 | 0 |
| text-block | _cta | border-bottom-right-radius | 1 | 0 |
| text-block | _cta | border-color | 3 | 0 |
| text-block | _cta | border-radius | 7 | 0 |
| text-block | _cta | border-top-left-radius | 1 | 0 |
| text-block | _cta | border-top-right-radius | 1 | 0 |
| text-block | _cta | border-width | 3 | 0 |
| text-block | _cta | color | 8 | 0 |
| text-block | _cta_primary | background-color | 1 | 0 |
| text-block | _cta_primary | border-color | 1 | 0 |
| text-block | _cta_primary | border-radius | 1 | 0 |
| text-block | _cta_primary | border-width | 1 | 0 |
| text-block | _cta_primary | color | 1 | 0 |
| text-block | _cta_secondary | background-color | 1 | 0 |
| text-block | _cta_secondary | border-color | 1 | 0 |
| text-block | _cta_secondary | border-radius | 1 | 0 |
| text-block | _cta_secondary | border-width | 1 | 0 |
| text-block | _cta_secondary | color | 1 | 0 |

## 4. Plumbing or judgment

- **Delivered:** the element already has the wanted value. The ticket does not name this class; without it, harmless no-ops count as failures.
- **Plumbing:** the value is missing, and no role (`_heading`, `_body`, `_cta`, `_cta_primary`, `_cta_secondary`) reaches the element.
- **Judgment:** the value is missing, but the same value sent to another role reaches it.
- **Unplaced:** no element could be tied to the override (section 6).

| class | override rows | distinct (section, node or surface, property) |
|---|---|---|
| delivered | 453 | 405 |
| plumbing | 81 | 74 |
| judgment | 1 | 1 |
| unplaced | 1 | 1 |
| total | 536 | 481 |

The second column counts a design node once per property. `_heading` and `_text_<id>` both target the same `event-card` title, so override rows count it twice.

The one judgment row is case reframe, section 9: the text "Time: 9:30am – 6:30pm ET" wants weight 700 and has 400. It sits in the
`description` slot, which `_body` reaches, but `_body` carries the weight of the section's first body text.

The brief's split was 7 plumbing / 3 judgment / 1 mixed (brief, not re-run). It is not comparable with this one: it classified 11
hand-picked style failures, and that list is not in the repo.

## 5. Where each missing hook lives

Read from the code for each group of lost rows (row counts derived from the last table).

| # | Lost rows | Where | Why nothing reaches it | Would `data-role` on the template reach it? |
|---|---|---|---|---|
| G1a | `event-card` title: `_heading` 12 | `event-card.html` | The slot `event_name` is not in the applier's heading list. The list has a class `event-name` that no template carries. | Yes |
| G1b | `event-card` text: `_text_<id>` 22 (21 plumbing, 1 judgment) | `event-card.html` | These overrides need a `<td data-node-id>`, which only the matcher's own rows carry; this template has none. `date` and `location` are also in no role list. | Partly. A role carries only the first text's values, so texts that differ, as in reframe, need one target each. For `date` and `location` the role belongs on the `<td>`, not on the inner `<span>`. |
| G2 | `_cta` border: `event-card` 2, `article-card` 2 | the `<a>` in both templates | The applier only replaces an existing border; these links declare none. | Only if the new applier also inserts. |
| G3 | `_cta` corners: `cta-button` 8 | `component_renderer.py`, `_cta` branch | The template is hooked (`cta-btn`), but the branch handles `border-radius` and not the four per-corner properties. | No. This is a missing case in the applier. |
| G4 | `navigation-bar` heading: 6 | `navigation-bar.html` | The slot `nav_links` is in no role list. | Partly. The design has six left-aligned 40px links, each with an icon; the template is one centred 14px row. Only the first link emits overrides. |
| G5 | `col-icon`: text 5, `_outer` 1, `_cell` 1 | `col-icon.html` | The slot `heading_1` is in no role list; the band colour is a `bgcolor` attribute with no style to replace, and the fallback that inserts one needs a `width="100%"` table, while this template's are fixed width; no cell declares `padding`. | Yes, but the design text is body text in a heading slot, so `data-role="heading"` would still miss it. |
| G6 | Column image corners: `column-layout-2` 8, `column-layout-3` 4, `column-layout-4` 4 | matcher: `_column_image_row` | The `<img>` carries no `data-node-id`. | No |
| G7 | Card image corners: `td` 6 | matcher: `_card_image_row` | Left out on purpose: its docstring says the card clips its own corners. | No |
| G8 | Card text line height: `td` 1 | matcher: `_card_text_row` | It truncates 21.79 to 21px; the override rounds to 22px. | No |

Two notes on G6 and G7, for whoever plans the fix:

- The four `column-layout-4` rows are 30px icons. The design rounds the 60px frame around each icon, not the icon, so little or nothing visible is lost.
- The six other column images (12 rows) sit 20px inside their card (observed in Chromium), so the card's own rounding does not hide the missing 6px corners.

## 6. Unplaced rows

| Case | Section | Override | Verdict |
|---|---|---|---|
| 5 | 3 | `spacer` `_outer` background `#FFFFFF` | Nothing lost. A spacer shows no text or image, so the script has no element to start from, and the template has no visible table to paint. The row wrapper around it already declares `background-color:#FFFFFF` (read in the converted HTML). |

## 7. Checks on the classification

- **Browser comparison.** The classes of all 411 text-style no-ops (font, size, colour, weight, line height, spacing, alignment, decoration) and all
  44 image-corner no-ops were compared with Chromium's computed styles on the converted HTML at 900px wide. All 455 agree (observed; one-off
  check, not committed). It uses the same rule to find the element, so it tests the value read, not the element chosen.
- **Not covered by the browser comparison:** 81 no-ops (derived: 536 − 455): 76 button background, border and radius rows, 4 surface rows and the unplaced one.
- **Blind reading.** A reader who was not shown the classes read 37 values from the converted HTML. The first pass disagreed on one row:
  `event-card` alignment in case 6 was classed delivered, but a wrapper outside the section centres it. The script now reads those wrappers,
  which moved 3 rows from delivered to lost. All 10 lost rows and all 26 delivered rows in the sample now agree with the reader; the 37th is the unplaced row above.

The 26 delivered rows, with the value the reader saw:

| Case | Section | Template | Target | Node | Property | Wanted | Seen |
|---|---|---|---|---|---|---|---|
| 6 | 8 | social-icons | _body | 2833:1488 | font-weight | 400 | 400 |
| 10 | 11 | column-layout-2 | _heading | 2833:1244 | font-weight | 700 | 700 |
| 5 | 10 | column-layout-4 | _cta_secondary | 2833:1717 | color | #FFFFFF | #FFFFFF |
| 9 | 4 | col-icon | _body | 2833:2116 | font-weight | 700 | 700 |
| 7 | 6 | column-layout-3 | _cta_secondary | 2833:1939 | border-radius | 25px | 25px |
| 10 | 1 | text-block | _cta_secondary | 2833:1152 | border-color | #FE5219 | #FE5219 |
| 7 | 10 | column-layout-2 | _body | 2833:2001 | text-align | left | left |
| 7 | 9 | column-layout-2 | _image_* | 2833:1972 | border-top-right-radius | 0px | 0px |
| 5 | 14 | email-footer | _text_* | 2833:1744 | font-family | Helvetica, Arial, sans-serif | Helvetica, Arial, sans-serif |
| 10 | 1 | text-block | _cta/_cta_primary | 2833:1149 | border-color | #FE5219 | #FE5219 |
| 7 | 5 | column-layout-3 | _body | 2833:1915 | font-size | 22.0px | 22px |
| 7 | 8 | column-layout-2 | _cta | 2833:1961 | border-radius | 25px | 25px |
| 10 | 14 | social-icons | _body/_text_* | 2833:1287 | font-size | 10.0px | 10px |
| reframe | 9 | event-card | _text_* | 2833:1574 | line-height | 24px | 24px |
| 7 | 14 | td | _image_* | 2833:2064 | border-bottom-right-radius | 0px | 0px |
| 7 | 13 | column-layout-4 | _body | 2833:2047 | font-weight | 600 | 600 |
| 5 | 9 | column-layout-3 | _cta/_cta_primary | 2833:1700 | background-color | #222222 | #222222 |
| 5 | 10 | column-layout-4 | _cta/_cta_primary | 2833:1713 | border-radius | 25px | 25px |
| 7 | 15 | email-footer | _body/_text_* | 2833:2070 | text-align | center | center |
| 5 | 10 | column-layout-4 | _cta/_cta_primary | 2833:1713 | color | #FFFFFF | #FFFFFF |
| 10 | 1 | text-block | _cta/_cta_primary | 2833:1149 | border-radius | 0px | 0px |
| 7 | 14 | td | _inner | - | background-color | #FFFFFF | #FFFFFF |
| 7 | 5 | column-layout-3 | _cta/_cta_primary | 2833:1912 | background-color | #4E3092 | #4E3092 |
| 7 | 6 | column-layout-3 | _image_* | 2833:1927 | border-bottom-right-radius | 0px | 0px |
| 6 | 6 | td | _body | 2833:1469 | font-weight | 400 | 400 |
| 7 | 13 | column-layout-4 | _image_* | 2833:2044 | border-top-right-radius | 0px | 0px |

## 8. Limits

- **Judgment is a minimum.** An override that lands on the wrong element changes the HTML, so it is not a no-op and is not counted.
  Case 6, section 2 shows it: `_body` styles the empty `description` cell of `event-card`, while the text sits unstyled in `date`. Its six
  `_body` overrides count as changed. The open ledger entry `phase-53f-eyebrow-partial-padding-cell-theft` (`_cell` padding) is another such path.
  That entry was open when the census ran; the section-padding change for #438 closed it, and `_cell` padding now goes around all of a section's rows.
- **"Changed" does not mean "correct".** It means at least one byte changed, including a rewrite of the same value in another format.
- **Only `TokenOverride`s are covered.** Style lost in slot fills, VML buttons, column width passes or the tree path is not.
- **First-text targeting hides losses.** `_heading` and `_body` carry only the first text of each role. In case 5, section 6, the five other
  40px links emit no override, so their loss is not in these counts.
- **The style lookup is a simplified CSS reading.** It reads inline styles and a few attributes, not the `<style>` block, so mobile and dark-mode rules are outside it.
- **The section is read before document-level passes**, such as the contrast fix. Only inherited text styles are taken from the final document.
- **Differences are exact.** Weight 800 against `bold` counts as lost, and so does 22px against 21px.
- **Repeated text.** When a section shows the same text twice, the first match is read. This happened once (case 10, section 5), on delivered rows.

## 9. Held-out cases

None is committed yet (#423 is open), so there is no re-count. New cases under `data/debug/` with a `manifest.yaml` are picked up without a code change:

```bash
uv run python scripts/style_override_census.py              # every committed case
uv run python scripts/style_override_census.py --cases 5,6  # some cases
```

In the template table, a template listed only against held-out cases is one the fixtures do not use.

## 10. Every row that was not delivered

| case | section | template | target | node | property | wanted | found | class |
|---|---|---|---|---|---|---|---|---|
| 9 | 7 | article-card | _cta | 2833:2140 | border-color | #FE5219 | - | plumbing |
| 9 | 7 | article-card | _cta | 2833:2140 | border-width | 2px | 0px | plumbing |
| 9 | 4 | col-icon | _outer | _outer | background-color | #2B2B2B | #ffffff | plumbing |
| 9 | 4 | col-icon | _body | 2833:2116 | text-align | left | center | plumbing |
| 9 | 4 | col-icon | _body | 2833:2116 | font-family | Arial, Helvetica, sans-serif | -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif | plumbing |
| 9 | 4 | col-icon | _body | 2833:2116 | font-size | 20.0px | 14px | plumbing |
| 9 | 4 | col-icon | _body | 2833:2116 | color | #F9F9F9 | #1A1A1A | plumbing |
| 9 | 4 | col-icon | _body | 2833:2116 | line-height | 23px | 21px | plumbing |
| 9 | 4 | col-icon | _cell | _cell | padding | 22px 22px 22px 22px | - | plumbing |
| 7 | 8 | column-layout-2 | _image_* | 2833:1965 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 8 | column-layout-2 | _image_* | 2833:1965 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 9 | column-layout-2 | _image_* | 2833:1972 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 9 | column-layout-2 | _image_* | 2833:1972 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 10 | column-layout-2 | _image_* | 2833:2011 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 10 | column-layout-2 | _image_* | 2833:2011 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 11 | column-layout-2 | _image_* | 2833:2018 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 11 | column-layout-2 | _image_* | 2833:2018 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 5 | column-layout-3 | _image_* | 2833:1907 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 5 | column-layout-3 | _image_* | 2833:1907 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 6 | column-layout-3 | _image_* | 2833:1927 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 6 | column-layout-3 | _image_* | 2833:1927 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 13 | column-layout-4 | _image_* | 2833:2044 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 13 | column-layout-4 | _image_* | 2833:2044 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 13 | column-layout-4 | _image_* | 2833:2050 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 13 | column-layout-4 | _image_* | 2833:2050 | border-bottom-left-radius | 6px | 0px | plumbing |
| reframe | 7 | cta-button | _cta | 2833:1557 | border-top-left-radius | 0px | 4px | plumbing |
| reframe | 7 | cta-button | _cta | 2833:1557 | border-top-right-radius | 12px | 4px | plumbing |
| reframe | 7 | cta-button | _cta | 2833:1557 | border-bottom-right-radius | 12px | 4px | plumbing |
| reframe | 7 | cta-button | _cta | 2833:1557 | border-bottom-left-radius | 0px | 4px | plumbing |
| reframe | 12 | cta-button | _cta | 2833:1593 | border-top-left-radius | 0px | 4px | plumbing |
| reframe | 12 | cta-button | _cta | 2833:1593 | border-top-right-radius | 12px | 4px | plumbing |
| reframe | 12 | cta-button | _cta | 2833:1593 | border-bottom-right-radius | 12px | 4px | plumbing |
| reframe | 12 | cta-button | _cta | 2833:1593 | border-bottom-left-radius | 0px | 4px | plumbing |
| 6 | 2 | event-card | _heading | 2833:1447 | text-align | left | center | plumbing |
| 6 | 2 | event-card | _heading | 2833:1447 | font-family | Roboto, Helvetica, Arial, sans-serif | Arial, sans-serif | plumbing |
| 6 | 2 | event-card | _heading | 2833:1447 | font-size | 40.0px | 22px | plumbing |
| 6 | 2 | event-card | _heading | 2833:1447 | color | #F7F0E4 | #333333 | plumbing |
| 6 | 2 | event-card | _heading | 2833:1447 | font-weight | 800 | bold | plumbing |
| 6 | 2 | event-card | _heading | 2833:1447 | line-height | 40px | 1.3 | plumbing |
| 6 | 2 | event-card | _heading | 2833:1447 | letter-spacing | -0.32px | - | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1447 | font-family | Roboto, Helvetica, Arial, sans-serif | Arial, sans-serif | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1447 | font-size | 40.0px | 22px | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1447 | color | #F7F0E4 | #333333 | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1447 | text-align | left | center | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1447 | font-weight | 800 | bold | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1447 | line-height | 40px | 1.3 | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1447 | letter-spacing | -0.32px | - | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1449 | font-family | Roboto, Helvetica, Arial, sans-serif | Arial, sans-serif | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1449 | font-size | 16.0px | 14px | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1449 | color | #F7F0E4 | #555555 | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1449 | text-align | left | center | plumbing |
| 6 | 2 | event-card | _text_* | 2833:1449 | line-height | 20px | 1.4 | plumbing |
| 6 | 2 | event-card | _cta | 2833:1451 | border-color | #F7F0E4 | - | plumbing |
| 6 | 2 | event-card | _cta | 2833:1451 | border-width | 1px | 0px | plumbing |
| reframe | 9 | event-card | _heading | 2833:1570 | font-family | Helvetica, Arial, sans-serif | Arial, sans-serif | plumbing |
| reframe | 9 | event-card | _heading | 2833:1570 | font-size | 24.0px | 22px | plumbing |
| reframe | 9 | event-card | _heading | 2833:1570 | color | #000000 | #333333 | plumbing |
| reframe | 9 | event-card | _heading | 2833:1570 | font-weight | 400 | bold | plumbing |
| reframe | 9 | event-card | _heading | 2833:1570 | line-height | 28px | 1.3 | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1572 | font-family | Helvetica, Arial, sans-serif | Arial, sans-serif | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1572 | font-size | 18.0px | 14px | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1572 | color | #000000 | #555555 | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1572 | line-height | 24px | 1.4 | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1574 | font-weight | 700 | 400 | judgment |
| reframe | 9 | event-card | _text_* | 2833:1576 | font-family | Helvetica, Arial, sans-serif | Arial, sans-serif | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1576 | font-size | 18.0px | 14px | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1576 | color | #000000 | #555555 | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1576 | font-weight | 700 | 400 | plumbing |
| reframe | 9 | event-card | _text_* | 2833:1576 | line-height | 24px | 1.4 | plumbing |
| 5 | 6 | navigation-bar | _heading | 2833:1665 | text-align | left | center | plumbing |
| 5 | 6 | navigation-bar | _heading | 2833:1665 | font-family | Helvetica, Arial, sans-serif | Arial, sans-serif | plumbing |
| 5 | 6 | navigation-bar | _heading | 2833:1665 | font-size | 40.0px | 14px | plumbing |
| 5 | 6 | navigation-bar | _heading | 2833:1665 | color | #222222 | #333333 | plumbing |
| 5 | 6 | navigation-bar | _heading | 2833:1665 | font-weight | 700 | 400 | plumbing |
| 5 | 6 | navigation-bar | _heading | 2833:1665 | line-height | 46px | 1.4 | plumbing |
| 5 | 3 | spacer | _outer | _outer | background-color | #FFFFFF | - | unplaced |
| 7 | 14 | td | _image_* | 2833:2060 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 14 | td | _image_* | 2833:2060 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 14 | td | _image_* | 2833:2064 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 14 | td | _image_* | 2833:2064 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 14 | td | _image_* | 2833:2066 | border-top-left-radius | 6px | 0px | plumbing |
| 7 | 14 | td | _image_* | 2833:2066 | border-bottom-left-radius | 6px | 0px | plumbing |
| 7 | 14 | td | _body | 2833:2062 | line-height | 22px | 21px | plumbing |

## 11. Re-count after #431 (2026-12-31)

`uv run python scripts/style_override_census.py` on `main` @ `c8677753` and again with #431's change on top. Counts are observed from those two runs.

| | `c8677753` | with #431 |
|---|---|---|
| Overrides emitted | 982 | 914 |
| No-op | 536 | 416 |
| Lost | 76 | 23 |

- **76, not 82, on `c8677753`:** #598 sends the stacked link list that was read as a `navigation-bar` to its own rows, so that template's 6 losses are gone.
- **#431 recovers the 53 losses in templates and in the `_cta` step:** `event-card` 36, `cta-button` 8, `col-icon` 7, `article-card` 2.
  - Each design text in an `event-card` or `col-icon` slot now has its own cell carrying the text's node id, and its `_text_<node_id>` styles land there. No `data-role` attribute was added: a role would carry only the first text's values.
  - The `_cta` step inserts the border and per-corner radius properties as well as replacing them.
  - 68 fewer overrides are emitted: the per-node styles now follow the cells the fills create, so styles for texts with no cell of their own are no longer emitted.
- **The 23 left are excluded from #431 by Linards (28 Dec 2026).** They are in HTML the matcher builds:
  - 16 image corners in `_column_image_row` (`column-layout-2/3/4`);
  - 6 image corners in `_card_image_row` (`td`, case 7);
  - 1 line height in `_card_text_row` (`td`, case 7: 21px against 22px).
- Section 10 above lists the rows as they were on 2026-12-24.
