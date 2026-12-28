# Text roles, surface roles and slots: labelling rules (O4, O3)

These are the options Jev is given, word for word. Label from them alone.

**Text role** (`o4_text_role`)

- `heading`: The headline of its block: the line that names or announces what follows, set larger or bolder than the text around it.
- `body`: Body copy: sentences or lines that carry the block's message under or beside a heading.
- `label_eyebrow`: A short label: a kicker, tag or category line above a heading, or a line naming an item; not the headline itself.
- `legal`: Small print: terms, copyright, company address, unsubscribe or preference wording.

**Surface role** (`o4_surface_role`)

- `section_band`: The background of a whole full-width section.
- `card_surface`: A card: a filled box drawn on a different background that holds a block of content.
- `button_fill`: The filled shape of a button.
- `none`: None of these: a divider, a spacer, a backdrop hidden behind a picture, or other decoration.

## Evidence

- Look at the reference image first (`reference_1x.png` of the case). The hand build shows what each block is for. Its
  comments name components; they are evidence, not the answer. Where they differ from the options above, the options
  decide.
- `where` gives the position in the reference image, in its own pixels: x from the left edge, y from the top. `hint`
  gives the first texts found there.
- A filled frame can be invisible, because it has the colour of what is behind it or because a picture covers it. It is
  still labelled, from the options above.

## How to fill a row

- **`o4_text_role`**: `label:` one of the four text options.
- **`o4_surface_role`**: `label:` one of the four surface options.
- **`o3_slot`**: the section is rendered with the named `template`. Its slot, of the given `slot_type`, takes one node.
  `label:` the id of the candidate that should fill it, or `none_of_the_above` when it should stay empty. For a button,
  use the button's id as listed. Within one section a node fills at most one slot.
  A general text slot such as `body` or `description` takes the best text available. A slot stays empty only when no node could plausibly fill it, such as a `date` slot when no node gives a date.
- **`source`**: `hand_build` when the hand build decided it, `visual` when the reference image did.
- Every row gets a label. When two options seem possible, take the one whose description fits better.
- Change nothing but `label` and `source`.
