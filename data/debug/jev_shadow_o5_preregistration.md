# Section boundaries (O5): pre-registration

**Issue:** #448 (CE-25). **Plan:** `.agents/plans/ce-25-jev-boundary-o5.md`. Committed before any O5 label or Jev answer
existed. Shadow only: converter output does not change.

## Questions

Two decision points, each with its own verdict. One request per question.

- **`o5_boundary_split`** (yes/no). Instructions: "<definition> The state describes one part of an email: its `groups` in reading order, each with its position and background relative to the group before it. Does this part hold more than one section?" True: "It holds more than one section." False: "All of its groups belong to one section."
- **`o5_boundary_pair`** (yes/no). Instructions: "<definition> The state describes two neighbouring parts of an email: `lower` starts directly below `upper`. Does one section continue across the join, so that the last group of `upper` and the first group of `lower` belong to the same section?" True: "One section continues across the join." False: "One section ends at the join and another one starts."

\<definition\> is `SECTION_DEFINITION` in `app/design_sync/jev_shadow/questions.py`, word for word the paragraph that opens
`data/debug/jev_shadow_o5_labeling_rules.md`. It carries labelling rules 1 to 5 and 9. Rules 6 to 8 (navigation lists,
decorative strips and rule lines, detached buttons) are for the labellers only: Jev is not told them.

- A **candidate** is a frame returned by `_get_section_candidates`, on the normalised tree. The split question goes to
  each candidate with two or more child groups (`child_groups` in `state.py`), the pair question to each two
  neighbouring candidates. That is 38 split and 56 pair questions over the 7 designs (observed, `--o5 --dry-run`).
- Candidates are described as text: node types, text excerpts, size buckets, arrangement, background relation. No node
  ids, layer names, hex colours or pixel values are sent, and no image.
- Answers: split yes = `more`, no = `one`; pair yes = `same`, no = `different`. Confidence is `max(p, 1 - p)`.

## Baseline

What the converter renders today, read off its own `group_by_wrapper` result. Split: `more` when a candidate holds more
than one rendered band, else `one`. Pair: `same` when the two candidates share a band, else `different`.

## Rule

The #413 rule, unchanged, applied to each question on its own by `scripts/jev_shadow_report.py --o5 --summary`:

- breaks = 0 and fixes >= 1 (a fix: Jev right where the baseline is wrong; a break: the reverse);
- n >= 16 answers at or above the threshold;
- Wilson 95% lower bound of Jev's accuracy at or above the threshold >= 0.80;
- thresholds 0.5, 0.6, 0.7, 0.8, 0.9; the first that meets all of the above;
- leave-one-design-out: the threshold picked on the other designs causes no break on the held-out one.

A constant answer (`one` for split, `different` for pair) is scored on the same rows. When Jev is right on no more rows
than the constant, a pass is reported as **"no evidence to wire in"**.

## Labels

- File: `data/debug/jev_shadow_labels_o5.yaml`. Rules: `data/debug/jev_shadow_o5_labeling_rules.md`.
- Source: the hand build of each design plus its reference image; the reference image alone for performance (case 8),
  which has no hand build.
- Two labellers work separately, each from a blank file, the rules, the hand builds and the reference images. They do
  not see the baseline's answers, the committed section targets, this file or the plan.
- A third labeller, equally blind, labels only the rows where the two differ. The majority wins. With three different
  counts the middle one is taken and the row is named in the report.
- A split label is stored as a count, `sections: N`; `one` / `more` is derived from it.
- The label file is committed before any Jev call and not edited afterwards. Its sha256 cannot be in this file, because
  the labels do not exist yet: it goes in the label commit's message and in the report.
- **Sections implied by the labels**, per design: (pairs + 1) + the sum of (`sections` - 1) - the number of `same`
  pairs. A candidate without a split question counts as 1.

## Wrong if (restated)

The ticket's line named mammut's target of 18. By the operator's decision on #448 a section is a visual band or block,
and mammut's target is restated from these labels. The idea is wrong if any of these holds:

- Jev does not correct the candidates and pairs where the rendered bands differ from the labels;
- Jev does no better than the constant answer;
- Jev breaks on held-out designs. **Not measured here:** no held-out designs exist until #423 lands.

## Disclosure

The planner and the builder had seen the candidate geometry and the baseline's four `more` answers when the rule,
questions and labelling rules were written, and the planner had seen the seven reference images. The builder had also
seen the comment headings in the hand builds. No label and no Jev answer existed.

Expected (not measured): most splits are `one` and most pairs are `different`. A constant answer may therefore meet the
split rule, and the pair question may have few rows to fix.
