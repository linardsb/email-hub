# VLM on Jev-heuristic disagreement, shadow (CE-18)

**Issue:** #436, plan `.agents/plans/ce-18-vlm-disagreement-shadow.md`, PR #616. **Date:** 2026-12-27.
**Provenance:** `data/debug/vlm_shadow_results.jsonl`, recorded by the owner with `claude-opus-5-5`. Figures are observed from
`uv run python scripts/vlm_shadow_report.py --summary` (full output in section 7) unless a line says otherwise.
**Scope:** offline only, on seven Email Love designs. No converter output changes, and no model answer is applied anywhere.

Three sources name a section's type (hero, footer, nav and so on):

- the **heuristic**: the converter's own rules, which decide the output
- **Jev**: the text classifier measured in `docs/jev-shadow-report.md`
- the **VLM**: a vision model that sees a picture of the section

The question is whether the VLM names the type better than Jev where Jev and the heuristic disagree.

## 1. Verdict

**Don't wire it in.** The VLM fails the pass rule. It beats Jev on the ticket's 24 errors, but only by one row.

| Pre-registered line | Result |
|---|---|
| Rule result | don't wire it in: no confidence threshold meets breaks = 0, fixes >= 1, n >= 16 and Wilson >= 0.80 |
| Versus Jev | better: 21 of 24 against 20 of 24 |

| Rows | Heuristic | Jev | VLM |
|---|---|---|---|
| heuristic wrong | 0/24 | 20/24 | 21/24 |
| heuristic right | 13/13 | 0/13 | 6/13 |
| all | 13/37 | 20/37 | 27/37 |

The last two rows are not a fair comparison with Jev: where the heuristic is right and Jev disagrees, Jev is always wrong.

- **Why the rule fails.** Up to a threshold of 0.8 the VLM would break at least 4 sections the heuristic gets right. At 0.9 it
  breaks none and fixes 8, but 8 answers are too few: the rule needs 16.
- **The lead over Jev is not evidence of a better model.** On the 24 rows the VLM alone is right on 4 and Jev alone on 3 (derived
  from section 7). One changed answer would undo the lead, and a repeat run may differ.
- **The ticket's "wrong if" has two parts.** The first, no better than Jev on the 24 errors, is not met, by that one row. The
  second, a shift on designs not made with Email Love, was not measured (section 6).
- **Second view, not the verdict.** Without the two rows that no longer disagree, the VLM is right on 19 of 22 and Jev on 18 of
  22 (derived).

## 2. Pre-registration

Fixed on 2026-12-25 in commit `f452b66e` of PR #616, before any VLM answer existed. The answers were committed two days later,
in commit `f58de259` (recreated once, before the merge, with the same answers). The squash merge drops both commits from
`main`; the PR keeps them. The text below is unchanged since then.

**What was already known.** The labels and Jev's answers were public before this page (PR #413). Only the rule, rows, prompt,
crops and model are fixed ahead of the VLM's answers.

| Item | Fixed value |
|---|---|
| Disagreement | a labelled `o1_type` row in `data/debug/jev_shadow_labels.yaml` where `heuristic` differs from `jev` |
| Rows | the 37 such rows, with the answers stored in that file. The script refuses any other version of it: sha256 `a0f40fcb7126ba6758a581de6d465136431f25436752461b7596c8778c62216c` |
| Baseline | on the 37 rows the heuristic is wrong on 24, and Jev is right on 20 of those 24 (observed, counted from the labels file). Jev is wrong on the other 13 by definition: the heuristic is right there and Jev disagrees |
| Model | `claude-opus-5-5` on Anthropic, `max_tokens` 4096, no `temperature` sent. A repeat run may therefore differ |
| Prompt | `VLMSectionClassifier.request_sections` in `app/design_sync/vlm_classifier.py`, wording unchanged from before this ticket |
| Image | the section's box cut from `data/debug/<case>/reference_1x.png` at its own size, no upscaling |
| Also sent | the section's position ("Frame 3/15"), its Figma node id, and the constant name `section`. Real layer names are left out: they are mostly `mj-*`, which other designs do not have |
| Calls | one per section, one sample per section |

**Unusable answers.** An answer that arrives but cannot be used is final. It is stored with no type and confidence 0, and
counts as wrong in every x/24, y/13 and z/37 figure. Confidence 0 is below every threshold, so the row leaves the
threshold table's n. These are unusable:

- no JSON, or a single object where the prompt asks for an array
- the node id missing or different
- a type outside the vocabulary, or `unknown` (the classifier turns unlisted types into `unknown`)
- a confidence that is not a number from 0 to 1. If only the confidence is missing, the type is kept with confidence 0
- an answer cut off by `max_tokens`, which includes the model's thinking. The report will name any row that used all 4,096

Every raw answer is stored, and the report will list the unusable ones separately.

**No answer.** A call that gets no response is not stored, and the run stops there. A rerun asks only the rows still
missing. Any missing row blocks the verdict.

**Known before the run**, and not a reason to drop or change a row afterwards:

- Two rows, `reframe` 2833:1553 and 2833:1589, no longer disagree. The converter now calls both `cta`, which is also the
  label (observed). The verdict still uses all 37 stored rows. As a second view, the report will also give the VLM's count
  on the other 22 heuristic errors, where Jev is right on 18 (derived: 20 - 2).
- Row `10` 2833:1270 is labelled `footer`, but its legal text is not visible in the reference image: the crop shows a logo
  and social icons on black. Jev was given the text. The row counts against the VLM as it stands.
- 15 of the 37 crops are under 200 px on one side (observed), where small detail is harder to read.

**Two verdict lines**, both printed by `scripts/vlm_shadow_report.py --summary`:

1. *Rule result*: the #413 rule, by the same code that judged Jev (`report_rule` in `scripts/jev_shadow_report.py`). At some
   confidence threshold: breaks = 0, fixes >= 1, n >= 16 and Wilson 95% lower bound >= 0.80, with no break when each design
   is left out in turn. With all 37 answers above the threshold, the bound needs 35 right (derived: 35/37 gives 0.823, 34/37 gives 0.787).
2. *Versus Jev*: "better" only if the VLM is right on more of the 24 rows than Jev's 20. Otherwise the ticket's "wrong if" is met.

After the run, a change to the prompt, crops, rows, model or rule voids the stored answers and needs a new paid run.

## 3. What the VLM got wrong

Ten of 37 rows (counted from section 7, derived). The model's own reasons are in the results file.

**Breaks: the heuristic is right, the VLM is wrong (7).** Five of the seven are an image below the opening hero, also called `hero`.

| Case | Section | VLM (confidence) | Label | What the crop shows |
|---|---|---|---|---|
| 10 | 2833:1154 | hero (0.85) | content | full-width photo of one model in four outfits |
| 10 | 2833:1222 | hero (0.80) | content | full-width photo of two hikers |
| 8 | 2833:2272 | hero (0.85) | content | engine on a dark background |
| 8 | 2833:2300 | hero (0.60) | content | large photo of a car on a dark background |
| reframe | 2833:1561 | hero (0.72) | content | speaker photo with a name band |
| 7 | 2833:1892 | divider (0.82) | content | thin decorative band, no text |
| 7 | 2833:2041 | header (0.55) | content | account bar: "Andy" and a count |

Jev also answers `hero` on six of these seven rows. It gets the seventh, 7 2833:2041, wrong as `social`.

The label for 7 2833:1892 follows a revised labelling rule: a decorative band between sections is `content`
(`data/debug/jev_shadow_labeling_rules.md`). An earlier line in that file said `divider`, and the prompt does not state the
revision. The pass rule fails either way: with that row counted as right, three breaks remain at 0.8, and at 0.9 there are
still only 8 answers (derived).

**Missed fixes: the heuristic is wrong and so is the VLM (3).**

| Case | Section | VLM (confidence) | Label | What the crop shows |
|---|---|---|---|---|
| 10 | 2833:1270 | social (0.88) | footer | logo and social icons. The legal text is not in the image, as declared before the run |
| 5 | 2833:1629 | content (0.75) | hero | heading, text and a small button under the first image |
| reframe | 2833:1497 | cta (0.72) | hero | text and a wide button under the first image |

The last two follow a labelling rule the prompt does not state: the first text band under the hero image is also `hero`.

**Where Jev and the VLM differ on the 24 errors.** Jev is right on all three rows above. The VLM is right on the four rows Jev
misses: the icon-and-label tiles in case 6 (2833:1455, 1460, 1465, 1470), which Jev calls `content` and the label calls `nav`.

**Unusable answers:** none. Every answer was an array with a listed type and a confidence from 0 to 1. The longest used 426 of the
4,096 output tokens, so none was cut off (observed in the results file).

**No sign that small crops hurt.** The VLM is right on 13 of the 15 crops under 200 px on one side, and on 14 of the other 22
(derived). The two groups hold different kinds of section, so this is not a test of size alone.

## 4. Cost

| | Total, 37 sections | Mean per section |
|---|---|---|
| Input tokens | 22,411 | 606 |
| Output tokens, including thinking | 9,750 | 264 |
| Cost (derived) | $0.2846 | $0.0077 |

- Prices: $4 per million input tokens and $20 per million output tokens, read on 2026-12-25 from
  https://platform.claude.com/docs/en/about-claude/pricing.
- Not included: the unscored smoke call, and anything billed for a request the SDK gave up on and sent again.
- Jev cost about $0.000115 per section (derived: 251,644 input tokens at $0.042 per million over 92 sections, from
  `docs/jev-shadow-report.md` section 4). The VLM costs about 67 times as much per section (derived from unrounded totals), and
  Jev's figure also covers its template, icon and slot questions.

## 5. Latency

| | Seconds per section |
|---|---|
| Median | 3.7 |
| Mean | 13.4 |
| Maximum | 124.3 |

- **Three sections took 123 to 124 seconds:** 5 2833:1650, 6 2833:1475 and reframe 2833:1497. The adapter gives up on a request
  after 120 seconds and the SDK then tries again, so these look like one lost request plus a normal second one. The results file
  does not record retries, so this is an inference.
- The other 34 took 2.1 to 5.8 seconds, with a mean of 3.6 (derived from the results file).
- `VLMSectionClassifier.classify_sections`, written for the converter but not called by it, gives up after 15 seconds by default
  (`vlm_classification_timeout`). A request this slow would return nothing there. It sends all sections in one request, which
  was not timed.
- Each figure includes setting up a new connection. Jev's latency was never recorded, so there is no comparison.

## 6. Limits and what is left out

- **Seven Email Love designs only.** Whether disagreement rates shift on other designs was not measured: #423 has no committed
  design yet.
- **One answer per section**, with no fixed temperature. The spread between runs is unknown.
- **Only disagreement rows.** The VLM was not scored on the 55 sections where Jev and the heuristic agree (one served as the
  smoke call), so this says nothing about its accuracy on a whole email.
- **At most 37 answers.** The rule has little room for error at this size: 35 of 37 right, or 16 of 16 at a higher threshold
  (derived).

**Not built: the live fallback.** The ticket also asks for an async `match_all`, a live per-node image export, and
`match_section_with_vlm_fallback` triggered by disagreement. This result does not support building them. They would first need:

1. a Jev answer while the converter runs; today Jev runs only in the offline shadow script
2. a fallback that logs the VLM's answer without applying it. The converter does not call `match_section_with_vlm_fallback` today.
   With its flag on, that function applies the answer, and it picks a component rather than a section type, with another prompt

## 7. `--summary` output (observed, 2026-12-27)

To reproduce it without calling a model: `uv run python scripts/vlm_shadow_report.py --summary`. The commands for the paid run are
in this page's first version (PR #616, commit `f452b66e`).

| case | section | heuristic | Jev | VLM | conf | label |
|---|---|---|---|---|---|---|
| 10 | 2833:1154 | content | hero | hero | 0.85 | content |
| 10 | 2833:1168 | content | hero | content | 0.80 | content |
| 10 | 2833:1222 | content | hero | hero | 0.80 | content |
| 10 | 2833:1270 | social | footer | social | 0.88 | footer |
| 5 | 2833:1629 | content | hero | content | 0.75 | hero |
| 5 | 2833:1643 | hero | content | content | 0.62 | content |
| 5 | 2833:1650 | hero | content | content | 0.80 | content |
| 5 | 2833:1660 | content | nav | nav | 0.85 | nav |
| 5 | 2833:1697 | content | nav | nav | 0.60 | nav |
| 5 | 2833:1729 | hero | content | content | 0.70 | content |
| 5 | 2833:1732 | hero | content | content | 0.72 | content |
| 5 | 2833:1735 | hero | content | content | 0.75 | content |
| 6 | 2833:1430 | content | hero | hero | 0.65 | hero |
| 6 | 2833:1442 | hero | content | content | 0.60 | content |
| 6 | 2833:1455 | cta | content | nav | 0.50 | nav |
| 6 | 2833:1460 | cta | content | nav | 0.60 | nav |
| 6 | 2833:1465 | cta | content | nav | 0.55 | nav |
| 6 | 2833:1470 | social | content | nav | 0.60 | nav |
| 6 | 2833:1475 | social | footer | footer | 0.97 | footer |
| 7 | 2833:1870 | content | preheader | preheader | 0.90 | preheader |
| 7 | 2833:1892 | content | hero | divider | 0.82 | content |
| 7 | 2833:2041 | content | social | header | 0.55 | content |
| 8 | 2833:2258 | hero | header | hero | 0.80 | hero |
| 8 | 2833:2272 | content | hero | hero | 0.85 | content |
| 8 | 2833:2300 | content | hero | hero | 0.60 | content |
| 8 | 2833:2317 | content | hero | content | 0.60 | content |
| 8 | 2833:2334 | content | nav | nav | 0.95 | nav |
| 8 | 2833:2348 | social | footer | footer | 0.95 | footer |
| 9 | 2833:2132 | content | hero | content | 0.60 | content |
| 9 | 2833:2149 | social | footer | footer | 0.95 | footer |
| reframe | 2833:1497 | content | hero | cta | 0.72 | hero |
| reframe | 2833:1553 | content | cta | cta | 0.90 | cta |
| reframe | 2833:1561 | content | hero | hero | 0.72 | content |
| reframe | 2833:1577 | content | hero | content | 0.65 | content |
| reframe | 2833:1589 | content | cta | cta | 0.90 | cta |
| reframe | 2833:1597 | content | hero | content | 0.88 | content |
| reframe | 2833:1607 | social | footer | footer | 0.90 | footer |

| rows | heuristic | Jev | VLM |
|---|---|---|---|
| heuristic wrong | 0/24 | 20/24 | 21/24 |
| heuristic right | 13/13 | 0/13 | 6/13 |
| all | 13/37 | 20/37 | 27/37 |

| t | fixes | breaks | n at >= t | VLM correct at >= t | Wilson 95% lower |
|---|---|---|---|---|---|
| 0.5 | 21 | 7 | 37 | 27 | 0.570 |
| 0.6 | 19 | 6 | 34 | 25 | 0.569 |
| 0.7 | 13 | 5 | 24 | 16 | 0.467 |
| 0.8 | 10 | 4 | 18 | 13 | 0.491 |
| 0.9 | 8 | 0 | 8 | 8 | 0.676 |

Leave-one-design-out (threshold picked on the other designs):

| held out | t | fixes | breaks |
|---|---|---|---|
| 10 | 0.9 | 0 | 0 |
| 5 | 0.9 | 0 | 0 |
| 6 | 0.9 | 1 | 0 |
| 7 | 0.9 | 1 | 0 |
| 8 | 0.9 | 2 | 0 |
| 9 | 0.9 | 1 | 0 |
| reframe | 0.9 | 3 | 0 |

Rule result: don't wire it in (no threshold meets breaks=0, fixes>=1, n>=16, Wilson>=0.80).
Versus Jev: better

Answered at commit: f452b66ea837f19a414aa7ae2010221ef9a44c2f

| | total | mean per section |
|---|---|---|
| input tokens | 22411 | 606 |
| output tokens | 9750 | 264 |
| USD | 0.2846 | 0.0077 |

Latency per section: mean 13.4s, median 3.7s, max 124.3s
