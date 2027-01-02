# Event card only for real events (issue-438-event-card-fit)

**Epic**: #439, cut from #438. **Base**: `main` @ `006b3191`. **Builds on**: `.agents/plans/issue-438-unfilled-buttons.md`.
**Loop**: R-PIV (broken behaviour; root cause below). **Render path**: default renderer; the tree bridge is untouched.
**Target**: case 6 `2833:1445`. **Must stay an event card**: reframe `2833:1566`, HTML unchanged.

## Root cause (long-standing, not a regression)
- Why is the promo an event card? `_score_extended_candidates` ran a date regex over all the section's texts joined
  together, so a date anywhere counted.
- Why did the card fill oddly? `_fills_event_card` decided again, with the same regex plus a location one that matched
  a bare "at ". Selection and filling were two rules.
- Why were there blank rows? The builder emits an empty fill. That blanks the text, but only `social_label` lost its
  row on an empty fill. `date` and `location` are `<span>`s inside a `<td>`, which the row removal did not match.
- Why is fixing selection not enough? `_fills_text_block` always centred the button row, with no space above it. It
  assumed the cell above leaves 24px. With no heading row, that cell takes the section's own padding, 0 in case 6.

## Decisions
- D1: One function classifies a text: `_event_detail(text) -> "date" | "time" | "location" | None`. Selection and
  filling both use it.
- D2: A text is a detail when every hard line is under 80 characters and either
  - it **starts with a label and a colon** (leading symbols allowed): date, date and time, when = date; time, doors,
    doors open = time; location, venue, where, address = location; or
  - **every word is a date or time word** (month, weekday, day number, year, am/pm, time zone, at/from/to/until/and).
    It is a date when it holds a month with a day, in either order, or a full `d/m/yyyy`; a time when it holds a time
    of day.
- D3: The card is chosen when a section has **a labelled date, details of two kinds** (date, time, place), **or a date
  and a time of day in one text and no image**. The gate stays: no image of 200px or wider, at most one button. A bare
  date alone is a dateline, and so is "23 October 2026, 14:30" beside an image, which the card would drop. Opening hours
  or a store address alone are not events.
- D4: `date` and `location` take the first text of that kind. Everything else except the name goes to `description`,
  texts marked as headings included; those were dropped.
- D5: `_COLLAPSE_ON_EMPTY_FILL` is a map from template to slots: `social-icons` -> `social_label`; `event-card` ->
  `date`, `location`, `description`. Keyed by template, because `product-card` and `video-placeholder-inline` also have
  a `description` slot and keep it. The row removal also matches a cell holding only the empty `<span>`.
- D6: The text section's button row:
  - **Side**: the design's (`ButtonElement.align`) when all buttons agree and it is known; otherwise centred.
  - **Padding**: under a heading row and a body row, the literal `padding:0 24px 24px;` stays. Otherwise the cell
    above carries the section's padding, so the row takes the section's sides, 24px below, and on top
    `max(0, design gap - section bottom padding)`. A padding the section does not give is the template cell's own.
  - **Design gap**: `content_rows`, the button's row top minus the bottom of the row above. 24 when unknown.
- D7: In the body slot, the gap below a **heading** is the design's; `_paragraph_gap` is the fallback. Gaps between
  plain paragraphs do not change.
- D8: Nothing is lost in the text section and the article card. `_title_text` names the one text in the heading slot;
  every other text goes to the body, or above the title when it comes first (sections without content groups). A
  heading in the body gets its own cell.
  `category-nav` is not chosen when the section has a button or more than three texts: its template shows three.
- D9: Tolerance for the 26px gap: **±2px**, from the paragraph's last line box to the button's top edge at 640px. The
  test asserts the exact padding.

## Changed while building
- `category-nav`: the plan said its builder keeps six texts. The template has three cells, so texts 4 to 6 were lost
  (observed). The limit is three.
- Texts come from `section.texts`; the content groups only mark the title. A text directly under the section is in no
  group and would have been lost.
- "Date & time:" counts as a date label. The old rule took it.
- Cells of their own in a text section and an article card are `dark-text`. The event card had that class, so a
  re-routed promo with dark text would have become unreadable in dark mode. Cases 5, 8, 10 and reframe gain the class;
  light mode and the scores do not change.
- The eyebrow above the title now also applies to article cards. In a section with content groups, the title takes the
  heading slot only when it comes first; otherwise every text stays in the body, in the design's order.
- Found by the independent review: a dated section with small images fell to the image grid, the gallery or the link
  bar, which drop copy and buttons. Such a section now renders as the one stacked column #659 built
  (`_drops_copy` -> `_fills_icon_callout`), dated or not, so images that stood side by side above a button or
  copy now stack. A short text with a figure in it ("Ends June 12", "From $49") counts as copy too, so no section the
  old date rule caught loses its line. A plain title under 40 characters beside two or more images, with no button, is
  still not shown, as before.
- Found by the same review: in a section with no side padding the texts' 24px inset is shrunk to the design's width, and
  the button row was left out of it. The row now shrinks with them.
- Found by the factory's first check round:
  - **A text under the button** moved above it, in the text section and the article card. Their body slot now holds the
    buttons too when a text stands under one (`_buttons_among_texts`), each in its row of the design. This keeps the
    template's padding and dark mode. Order is the analyser's reading order, inside a row too, for a tall image puts all
    beside it in one row. Sections stored without `content_rows` keep the button last.
  - **A bare date** made an event card of a teaser, which lost its image and its order. D3 is narrower for that reason.
  - **Labelled places beside small icons** became a link bar, which phones hide. `_drops_copy` counts an event detail as
    copy. The stacked column's texts are `dark-text` when the section has no fill, as the event card's were.
- Found by the reviews of those fixes:
  - A button in the body slot takes none of the copy's line height, spacing or case, and one right under the heading
    keeps the design's gap.
  - A narrow dated column becomes `editorial-2`. It keeps the order too, and its painted button box goes when nothing is
    in it (`_strip_empty_cta_chrome`).
  - In the stacked link list (#598) a labelled place is no link, and turns light in dark mode without a fill.

## Deferred items touching this plan
| id | decision | why |
|---|---|---|
| `phase-53g-g4-composite-slot-infra` (closed) | explain in the PR | Its "left-hugging" button was folded into the body cell. The button keeps its own row; the design now picks the side |
| `phase-53g-g4-tree-html-slot-row-shape` | avoid | Tree path, flag off |
| `phase-53f-eyebrow-partial-padding-cell-theft` | carry forward | Where section padding lands is a wider fault; D6 only reads the result |
| `phase-53g-g3-template-cta-padding-uncovered` | carry forward | Template button padding is not touched |
| `phase-53g-g5-pill-white-on-light-latent` | carry forward | Label colour is not touched |
| `ce-9-c6-mobile-page-overflow` | carry forward | Exists before and after |
| `issue-438-dateline-teaser-becomes-event-card` | closed here | D3 |
| `issue-438-labelled-places-in-phone-hidden-link-bar` | closed here | `_drops_copy` |

## Tests (`app/design_sync/tests/test_event_card_fit.py`, written by a separate agent)
| # | Design | Expected |
|---|---|---|
| T1 | heading, a paragraph with "on June 12" inside, one outlined unfilled button at the left, no bottom padding, 26px design gap | `text-block`; all there, in order; button row left, 26px on top; no fill in HTML or Outlook |
| T2 | T1 with a centred button; with an unknown place | centred in both |
| T3 | name, "Date:", "Time:", "Location:" lines, no button | `event-card`, each text in its own cell |
| T4 | event missing the date; the location; the description; each with a button | `event-card`; no row without content; no sample text |
| T5 | `_event_detail` table from D2 | the listed kind or None |
| T6 | five short lines | not `category-nav`; everything in the output |
| T7 | two headings and a dated sentence, with and without a 120px image; an event whose details are headings | every text in the output |
| T8 | empty `description` in `product-card` and `video-placeholder-inline` | as on `006b3191` (guard) |
| T9 | T1 from a stored document without `content_rows` | 24px above the button |
| T11 | copy beside small images, four cases: a title and a button; a sentence; a short text with a figure beside two and three images | not the grid or the link bar; everything in the output |
| T12 | a section without padding; a grouped eyebrow; dark mode | button on the text's edge; the section's inset; readable text |
| T13 | small print under the button, framed, in one column, with a 120px image; a text between two buttons; a button above the heading | the design's order; 26px above and 20px under the button; button left |
| T14 | a date line alone above, under or after the texts, day first and month first, with and without a 120px image; a date and time in one text with the image | not an event; the order and the image stay |
| T15 | a bare date and a bare time, apart or in one text | `event-card` (guard) |
| T17 | a tall image beside the copy, all in one row of the design; a button right under the heading; the same in a narrow column, with and without a button; copy in capitals with a tall line; an outlined button with no label colour | the design's 26px and 20px; the order, and no empty painted box; the button keeps its own text style; a dark label |
| T16 | two 24px icons and three "Where:" lines; an icon beside each line | a cell for each line, no link, not hidden on phones, readable in dark mode |
| T10 | all seven cases | `2833:1445` is a `text-block`; `2833:1566` is the only `event-card` |

Existing tests whose input relied on the old rule change their input and keep their assertions; the pull request lists
them.

## Not doing
- Design gaps between ordinary paragraphs; the section's own bottom padding under the button.
- Reframe's light blue card surface (`issue-438-column-card-surface`); sections with one small icon (#659).
- The event card's slot order, its missing image slot, `event-card-minimal` and `event-card-banner`.
- `_is_placeholder` dropping real copy that contains a sample phrase (noted on #438).
- `app/email_engine/schema_markup/classifier.py`, the tree path, the MJML templates, the DSL path, the Jev label files.

## Acceptance
1. Failing run of the new tests quoted, then green.
2. `make check-full` green; `git diff` re-read after it; section counts unchanged.
3. Gap, left edges and outline of case 6's button measured at 640px and 375px. Side-by-sides at 600px for cases 5, 6,
   9, 10 and reframe against `manual_component_build.html`.
4. Re-stamp the cases whose sections move, from the check run (`FROM=`), each move with its reason.
5. A3 before and after for all seven cases. A non-target fall beyond those named in the pull request stops for Linards.
6. Every figure tagged observed, derived or expected.
