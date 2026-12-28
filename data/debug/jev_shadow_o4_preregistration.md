# Text roles, surface roles and slots (O4, O3): pre-registration

**Issue:** #433 (CE-15). **Plan:** `.agents/plans/ce-15-jev-o4-roles.md`. Committed before any O4 label, any new O3 label
or any Jev answer to these questions existed. Shadow only: converter output does not change.

## Designs

Cases 5 (maap), 6 (Starbucks), 7 (LEGO), 9 (slate), 10 (mammut) and reframe. Case 8 (performance) has no hand build and
is in no point.

| case | 5 | 6 | 7 | 9 | 10 | reframe | total |
|---|---|---|---|---|---|---|---|
| `o3_slot` | 3 | 5 | 9 | 7 | 8 | 8 | **40** |
| `o4_text_role` | 14 | 9 | 27 | 10 | 27 | 20 | **107** |
| `o4_surface_role` | 19 | 4 | 21 | 8 | 9 | 19 | **80** |

Observed, `scripts/jev_shadow_report.py --o4 --cases 5,6,7,9,10,reframe --emit-label-template` and the plan functions it
reads. The ticket's 157 texts and 72 filled frames came from the brief, included case 8 and were not re-run; this table
replaces them. The run is 101 requests (observed, `--o4 --dry-run`).

## Questions

Three decision points, each with its own verdict. A section gets at most two requests: its O3 questions on the section
state O3 always used, and its O4 questions on a state of their own. Questions in one request cannot see each other.

### `o3_slot`

Asked for each slot the converter filled with text or an image from exactly one node of the section. `<template>` is
`` `<slug>` template (<its line in SLUG_DESCRIPTIONS>) ``.

- **Which node** (Choice). "The section is rendered with the <template>. Which node should fill its `<slot>` slot, a
  <type> slot? Each option is the id of a node in `nodes`, with its content." The options are the section's texts,
  images and buttons, each described: `text: "<up to 60 characters>" (<size>)`, `image: <icon-sized, small, half-width or
  full-width>`, `button: "<label>"`. The text sizes are the words O4 uses, listed below. There is no "none" option.
- **Leave it empty** (yes/no). "Should the `<slot>` slot (a <type> slot) of the <template> be left empty, because no node
  in the section could plausibly fill it? <rule>" True: "No node could plausibly fill it; the slot stays empty." False: "A
  node in the section can fill it." `<rule>` is also in the labelling rules, and follows the rule the first O3 labels
  were made under:
  "A general text slot such as `body` or `description` takes the best text available. A slot stays empty only when no node could plausibly fill it, such as a `date` slot when no node gives a date."
- **One candidate:** only the yes/no question is asked and p(option) is 1, because there is nothing to choose. That is 7
  of the 40 slots (observed).
- **Answer.** If P(empty) >= 0.5: `none_of_the_above`, with confidence P(empty). Otherwise the slots of the section that
  are not empty take one node each, highest p(option) first, and a node is used once. The confidence is
  (1 - P(empty)) x p(option), for the node the slot got. A slot with no node left would be `none_of_the_above` with
  confidence P(empty); no section here has more asked slots than candidates, so it cannot happen (observed).

### `o4_text_role`

Asked for every text of `EmailSection.texts`. That list leaves out the labels of what the converter took for a button,
two LEGO category tags among them, so those are not asked. "Which role does the text "<up to 200 characters>" (item
`<id>`) play in this section?"

- `heading`: "The headline of its block: the line that names or announces what follows, set larger or bolder than the text around it."
- `body`: "Body copy: sentences or lines that carry the block's message under or beside a heading."
- `label_eyebrow`: "A short label: a kicker, tag or category line above a heading, or a line naming an item; not the headline itself."
- `legal`: "Small print: terms, copyright, company address, unsubscribe or preference wording."

### `o4_surface_role`

Asked for every visible frame, component or instance with a fill in the section, the section's own frame included. "What
is the filled frame `<id>` (<width>, <height>, holds <n> texts, <n> images, <n> lines) in this section?"

- `section_band`: "The background of a whole full-width section."
- `card_surface`: "A card: a filled box drawn on a different background that holds a block of content."
- `button_fill`: "The filled shape of a button."
- `none`: "None of these: a divider, a spacer, a backdrop hidden behind a picture, or other decoration."

The confidence of both O4 points is the `confidence` the API returns with a Choice. It is not the option's probability:
with four options it is (p - 1/4) / (3/4), so 0.5 means p = 0.625 (derived from the API documentation).

### What the O4 state holds

It is read from the design: the section's node tree, and the fill of the coloured wrapper behind the section, if there is
one. Per section: its position, width and height, and every visible text and filled frame in document order, each with
the filled frame it sits on.

- A text: excerpt, size (`very small` under 12, `small` under 18, `medium` under 24, else `large`; the size most of its
  characters have), weight (`bold`, `partly bold`, `regular`), uppercase or not, word count.
- A frame: width (`edge to edge`, `wide but inset` from 60% of the email's width, else `narrow`), height (`short` under
  120, `medium` under 400, else `tall`), rounded or not, whether its background is the same as the one behind it, whether
  one image covers it, and how many texts, images and rule lines it holds.

No node ids, layer names, hex colours, pixel values or converter decisions are sent, and no image. The 26 button labels
are shown like any other text (observed); nothing marks them as buttons or as not asked.

## Baseline

What the converter does today, read from the section it shipped.

- **Slot:** the node it filled the slot with.
- **Text:** `heading` when `is_heading` is set, else `body`. 26 heading, 81 body (observed). It never answers
  `label_eyebrow` or `legal`, so every row with one of those labels is a baseline miss by construction.
- **Surface:** `button_fill` for a frame it extracted as a button. For the section's own frame `card_surface` when
  `inner_bg` is set, else `section_band`. `none` for any other frame, because the converter reads no fill from it. 37
  section_band, 23 button_fill, 12 card_surface, 8 none (observed).

## Rule

The #413 rule, unchanged, applied to each point on its own by `scripts/jev_shadow_report.py --o4 --summary`:

- breaks = 0 and fixes >= 1 (a fix: Jev right where the baseline is wrong; a break: the reverse);
- n >= 16 answers at or above the threshold;
- Wilson 95% lower bound of Jev's accuracy at or above the threshold >= 0.80;
- thresholds 0.5, 0.6, 0.7, 0.8, 0.9; the first that meets all of the above;
- leave-one-design-out over the 6 designs: the threshold picked on the other designs causes no break on the held-out one.

An answer is right when it equals the label. O4 text is scored over all four options.

**O3 sample: n = 40**, every slot asked on the 6 designs, all labelled. This meets the decision that n is at least 30. If
all 40 answers clear the threshold, 37 right gives a bound of 0.801 and passes, and 36 right gives 0.769 and fails
(derived). An answer below the threshold leaves n, so n at a threshold can be smaller than 40.

## Labels

- File: `data/debug/jev_shadow_labels_o4.yaml`, 227 rows. Rules: `data/debug/jev_shadow_o4_labeling_rules.md`.
- Not `jev_shadow_labels.yaml`, which the ticket names: a second script checks that file's hash, and its 20 O3 labels were
  picked as disagreements plus two whole designs, so they are not a sample. None of them is reused.
- Source: the hand build of each design plus its reference image.
- Two labellers work separately, each from a blank file, the rules, the hand builds and the reference images. They do
  not see the baseline's answers, this file, the plan, the code or any earlier label.
- A third labeller, equally blind, labels only the rows where the two differ. The majority wins. When all three differ,
  the third labeller's answer stands and the row is named in the report.
- The label file is committed before any Jev call to these questions and not edited afterwards. Its sha256 cannot be in
  this file, because the labels do not exist yet: it goes in the label commit's message and in the report.

## Wrong if (restated)

- **O3:** Jev is right on fewer than 36 of the 40 slots, whatever its confidence (the brief's 18 of 20, scaled).
- **`o4_text_role`:** the threshold picked on the other designs causes a break on a held-out one.

New held-out designs are **not measured here:** none exist until #423 lands.

## Disclosure

- The planner and the builder had seen the counts and the baseline's answers when the questions and the labelling rules
  were written, and the builder had seen the texts and frames with the baseline's answer beside each. Neither had opened
  the hand builds or the reference images for this ticket. The reviewer of the first draft had seen the reference
  images, and told the builder which frames looked like clear `none` rows and where fixes were likely. After that the
  wording of `none` changed from "image backdrop" to "a backdrop hidden behind a picture". No label and no Jev answer to these questions existed.
- The first O3 run was known: Jev 9 of 20, with `none_of_the_above` on 11 of them (`docs/jev-shadow-report.md`). That
  result is why "none" is now a question of its own. The new sample contains slots from that run.
- **The state separates the baseline's bands from its cards.** Of the sections' own frames, all 37 that the baseline calls
  a band are edge to edge with an `unknown` background, and all 12 that it calls a card are inset on a `different` one
  (observed). The converter's rule is that same fact: a fill that differs from a coloured wrapper. The fact comes from
  the design and the question cannot be asked without it, but Jev repeating the baseline there is not independent
  evidence.
- An independent review of the first draft, before this commit, found fields that misled or gave the baseline away:
  widths measured against a fixed 600, rule lines counted as images, size words that repeated the options, size and
  weight read from the first style only, no mention of a fill hidden by a picture, and button labels left out. They were
  corrected here, before any label or Jev answer.
- **Some surface fixes are close to built in.** Of the 37 frames the baseline calls a band, one image covers 8, which
  matches "a backdrop hidden behind a picture", and 4 hold only a rule line, which matches "a divider" (observed). A fix
  on those 12 shows Jev reading a field that a one-line rule could read. The report lists the surface fixes by group.
- A text's weight can be read as `partly bold` when a coloured or linked part has no weight of its own in the design data.
  Such a part counts as bold from weight 700, the text as a whole from 600.
- No text option names a line that is only a link, such as a menu row or a "shop now" line. A product name or a numbered
  title can be read as "a line naming an item" or as the line that "names what follows". Jev and the labellers have the
  same four descriptions and no other rule, so those rows may be the least settled.
- The O3 state is unchanged from the first run. It still sends the number of headings the converter found
  (`counts.headings`), size words such as `body` and `subheading`, and the layer names. About 90% of them are `mj-*` (brief, not
  re-run), which a new design may not have. A pass may therefore not transfer; #423 is the transfer check.

Expected (not measured): the baseline is right on most slots, so O3 may have few rows to fix. The surface point has the 12
rows above, and the text point has the most, because the baseline cannot answer two of the four options.
