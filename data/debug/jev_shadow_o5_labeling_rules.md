# Section boundaries: labelling rules (O5)

A section is one full-width horizontal block of the email with one job. A shared background colour alone does not join two blocks. A picture that fills the content width is its own section; a logo strip directly above it belongs to it. A text block is one section: label, heading, paragraphs and the buttons directly under them on the same background or in the same box; several buttons under one text do not split it. A card group is one section: cards, product tiles, icon tiles or figures, in one or several rows, side by side or stacked; a heading directly above the group, with at most one short line and no button of its own, belongs to the group. Side-by-side columns are never separate sections. The footer is one section: account card, social icons, legal text, address and links at the bottom.

## Rules

1. A section is one full-width horizontal block with one job. A shared background colour alone does not join two blocks.
2. A picture that fills the content width is its own section. A logo strip directly above it belongs to it.
3. A text block is one section: label, heading, paragraphs and the buttons directly under them on the same background or
   in the same box. Several buttons under one text do not split it.
4. A card group is one section: cards, product tiles, icon tiles or figures, in one or several rows, side by side or
   stacked. A heading directly above the group, with at most one short line and no button of its own, belongs to the group.
5. Side-by-side columns are never separate sections.
6. A list or row of navigation links is its own section, with its label, unless it sits inside the footer.
7. A decorative strip, an empty coloured strip, or a rule line between two sections is its own section. Rules or gaps
   inside a list, group or footer are not.
8. A button outside the box above it, on another background, is its own section.
9. The footer is one section: account card, social icons, legal text, address and links at the bottom.

## Evidence

- Look at the reference image first (`reference_1x.png` of the case). The hand build shows what each block is and where
  it ends. Its comments and block numbers name components, not sections, and one section can be built from several of
  them. Where they differ from the rules above, the rules decide.
- `where` gives the vertical range in the reference image, in its own pixels. `hint` gives the first texts found there.

## How to fill a row

The email is cut into parts, top to bottom. A part is not always one section.

- **`o5_boundary_split`**: `sections: N`, the number of sections with any content inside this part. Count a section that
  starts in the part above or ends in the part below as one here too.
- **`o5_boundary_pair`**: `label: same` if one section continues across the join between the two parts, else
  `label: different`.
- **`source`**: `hand_build`, or `visual` for case 8, which has no hand build.
