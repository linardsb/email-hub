# CE-12: style override no-op census (#430)

**Epic**: #439. **Base**: `main` @ `34df72ee`. **Loop**: PIV (ticket from an epic): `piv-plan-implementation` followed here; the build follows `piv-implement`, then `piv-validate`.

## Goal
Count, over every committed case, which `TokenOverride`s change the HTML and which do not. For those that do not, say whether the design's style was lost and why. #431 uses the answer to decide whether to run and on which templates. No converter output changes.

## What the prototype showed
All figures are observed at `34df72ee` with a throwaway script, now deleted. The builder re-derives every one and copies none into the report.

- 982 overrides emitted in 92 rendered sections; 446 changed the output, 536 did not.
- Of the 536: 456 delivered anyway, 78 plumbing, 1 judgment, 1 unplaced.
- The 79 losses are 73 distinct (target, property) pairs on 26 targets. `_heading` and `_text_<id>` both target the same event-card title, so override rows double-count.
- Exactly 15 templates are used, so the "top 15" is all of them. By rendered sections: full-width-image 22, text-block 18, column-layout-2 15, td 7, column-layout-3 6, social-icons 4, divider 4, spacer 3, column-layout-4 3, article-card 2, email-footer 2, event-card 2, cta-button 2, navigation-bar 1, col-icon 1.
- Losses by template: event-card 33, column-layout-2 8, cta-button 8, col-icon 7, td 7, navigation-bar 6, column-layout-3 4, column-layout-4 4, article-card 2. The other six: 0.
- 23 of the 79 are in HTML the matcher builds (22 image corner radii on `<img>` tags with no `data-node-id`, and 1 `td` line-height). A `data-role` codemod on templates would not fix those.

## Expected size
About 330 lines in 2 files (`expected`): script 210, tests 120. The report and plan are not counted.

## Decisions
- D1: no production change. The ticket allows a "test-only hook"; the script patches `ComponentRenderer` during a real conversion. #431 plans to replace this applier, so a flag there would be short-lived.
- D2: add the class `delivered`, which the ticket does not name. Without it, harmless no-ops count as failures. The report always shows the raw no-op count beside it, so the ticket's own measure survives.
- D3: report each split twice: by override row and by distinct (case, section, target node or surface, property).
- D4: no held-out code. `discover_cases` picks up new cases by itself, and the usage table lists the cases per template.

## Deferred items touching this plan
| id | match | decision | why |
|---|---|---|---|
| `phase-53f-eyebrow-partial-padding-cell-theft` | code_ref `_apply_token_overrides`, `_cell` branch | carry forward | The override lands on the wrong element, so it changes the output and the census cannot see it. Name it under Limits. |

## Tasks

### 1. `scripts/style_override_census.py` (new, about 210 lines)
Model the header, `REPO`/`sys.path` lines and `argparse` on `scripts/jev_shadow_report.py`. Ruff allows `print` in scripts but not `assert` (S101): raise `RuntimeError`.

**Recording.** Frozen dataclass `Row(case, section_idx, slug, override, status, carrier, found)`. `carrier` is the design node id, or the surface name. `found` is the value the element actually has.

Context manager `record(case="")` yields an object with `rows` and `usage` (a count per slug). It patches two `ComponentRenderer` methods:
- `_apply_token_overrides`: keep the original and call it with one override at a time, noting whether the HTML changed. Then call it once with the whole list and raise if the results differ.
- `render_section`: count the slug (including sections with no overrides), run the original, then classify each no-op against the returned `RenderedSection.html`. Classifying the final HTML covers the insert-on-no-op fallbacks.

`census_case(case_id)` runs `capture_case` inside `record`. It passes no `connection_id`, so the section cache is not used.

**Classification** of one no-op against the section's final HTML. Strip HTML comments, then parse with `lxml.html.fragment_fromstring(..., create_parent="div")`.

1. Find the source node and its element:
   - `_text_<id>`: the section text with that id.
   - `_heading` / `_body`: the first text of that role whose `_text_node_overrides(text)` contains this (property, value). None: `unplaced`.
   - `_cta`, `_cta_primary`: `buttons[0]`. `_cta_secondary`: `buttons[1]`.
   - Element for text and buttons, in order: a non-`img` element with that `data-node-id`; the smallest, deepest element whose text equals the content; the smallest, deepest whose text contains it. Compare with `\W+` removed and lower-cased. Exact before contains, because "man" is inside "woman".
   - `_image_<id>`: the `img` whose `data-node-id` is, or whose `src` contains, the image's `node_id` or `export_node_id`.
   - Surfaces (`_outer`, `_inner`, `_cell`, `_divider`): start from the section's first text or image that can be found.
   - No element: `unplaced`.
2. Read the value the element has:
   - Font, colour, line-height, letter-spacing, text-align, text-transform and text-decoration: nearest declaration going up the ancestors.
   - Background, border and radius on a button: climb only while the ancestor shows nothing but the button's label, up to and including its first `<table>`. Otherwise the card's border is read as the button's.
   - Radius on an image: the `img` itself only.
   - Surfaces: any ancestor of the start element declaring exactly that value counts.
   - Also read `bgcolor` as background colour; `align` on `td`/`th`/`tr`/`div` as text-align (not on `table`, where it positions the table); `b`/`strong`/`th` as weight 700; the `border` shorthand for border colour and width; `border-radius` for a missing corner.
   - Defaults when nothing is declared: text-align `left`, font-weight `400`, any radius `0px`.
   - Compare after lower-casing, removing quotes, spaces around commas and trailing `.0`, and mapping `bold` to 700 and `normal` to 400.
3. Assign the status:
   - `delivered`: the element already has the override's value.
   - `judgment`: it does not, but the same property and value sent through the real applier to another of `_heading`, `_body`, `_cta`, `_cta_primary`, `_cta_secondary` reaches this element. Text and buttons only.
   - `plumbing`: it does not, and no such role reaches it.

**Output** (stdout, markdown): the commit from `git rev-parse --short HEAD`; totals per status; emitted, no-op and lost per template; no-op and lost per template and property, with node ids collapsed to `_text_*` and `_image_*`; usage per template with cases listed, ranked by sections; the split by row and by distinct pair; every plumbing, judgment and unplaced row with its wanted and found value. Option `--cases`, default all of `discover_cases()` by directory name.

- **Watch**: do not copy the renderer's regexes or slot lists; every "does a hook exist" question goes through the real applier. Do not edit `app/design_sync/*.py` or `jev_shadow_capture.py`.
- **Check**: `uv run python scripts/style_override_census.py` prints totals the same as, or explainably different from, the prototype's (AC1, AC2). Investigate a difference before writing the report.

### 2. `app/design_sync/tests/test_style_override_census.py` (new, about 120 lines)
Load the script as `test_outlook_export.py:_export_script` does. Content is in Tests. Engineering rules want tests written from this plan, not from the finished code.
- **Check**: `uv run pytest app/design_sync/tests/test_style_override_census.py` passes (AC4).

### 3. `docs/style-override-census.md` (new)
Follow the shape of `docs/jev-shadow-report.md`. Tag every figure observed, derived or expected, and name the commit and command. Sections:
1. **Answer**: three separate numbers (emitted, no-op, lost) and the reading of the brief's "wrong if". Raw no-ops are not near zero, so #431 is not dropped on that test; its scope should follow the lost rows. State this as input to #431, not a decision.
2. **Templates**: the usage list with cases; say how many distinct templates exist instead of claiming a top 15 out of more. Show losses beside usage, because the most-used templates are not the ones losing style. State the bias: 7 designs, all Email Love.
3. **No-ops per template and property**: script tables.
4. **Split**: by row and by distinct pair. Quote the brief's 7 plumbing / 3 judgment / 1 mixed as "brief, not re-run", and say it is not comparable: its 11 items are not in the repo.
5. **Where each missing hook lives**: seed template or matcher-built HTML, read from the code for each lost group. State which groups a `data-role` codemod would not reach.
6. **Unplaced rows**: read each by hand and give a verdict with the reason. The prototype had one: case 5, section 3, spacer `_outer` #FFFFFF.
7. **Hand check**: open the rendered HTML for at least 10 `delivered` rows across different templates and targets, and list them with the value seen.
8. **Limits**: judgment is a minimum, because an override that hits the wrong element changes the output and is not a no-op (name the `_cell` padding ledger entry). "Changed" means bytes changed, including rewrites of the same value. Only `TokenOverride`s are covered, not style lost in slot fills, VML buttons, column passes or the tree path. The style lookup is a simplified CSS reading.
9. **Held-out cases**: none committed (#423 open). Give the re-run command; a template listed only against held-out cases is one the fixtures do not use.
- **Check**: every table matches a fresh run of the script on the branch head (AC1 to AC3).

## Tests
**Seams**: `record()` around `ComponentRenderer().render_section(match)`, and `census_case`.
**Set-up**: build `ComponentMatch` objects on real component seeds with chosen `TokenOverride`s and slot fills; write no email HTML by hand. Do not assert corpus totals or a known converter fault, or #431 will turn them red.

| # | Behaviour | Expected | Source |
|---|---|---|---|
| T1 | text-block, `_heading` colour different from the seed | `changed` | ticket |
| T2 | text-block with heading "Hello" (id `n1`), `_text_n1` font-size 40.0px and the `_text_` hook removed | `judgment` (`_heading` reaches it) | ticket: hook exists, wrong role |
| T3 | as T2, value equal to the heading's rendered size | `delivered` | D2 |
| T4 | cta-button, `_cta` with `border-style: dashed`, a property no branch handles | `plumbing` | ticket: no hook |
| T5 | product-card, `_cta` border-color `#e0e0e0`, the card's own border colour | not `delivered` | ancestor border is not the button's |
| T6 | full-width-image with the `_image_` hook removed: corner 0px, then 6px | `delivered`, then `plumbing` | default radius |
| T7 | override whose text appears nowhere in the section | `unplaced` | step 1 |
| T8 | nav-style section: node "Man" beside "Woman" | `_by_text` finds the "Man" element | smallest match is the exact one |
| T9 | every case from `discover_cases()`: HTML captured under `record` equals HTML captured without it | equal | the census only observes |
| T10 | applier patched so that the whole-list result differs from the stepwise result | `RuntimeError` | step guard |
| T11 | event-card text with nothing declared and the `_text_` hook removed: alone, in a wrapper with CSS `text-align: center`, in one with only `align="center"` | `delivered`, not `delivered`, `delivered` | build's blind reading |

T2, T3, T6 and T11 need an override that does nothing, so they remove the hook themselves (`_remove_hook`) and stay green when the converter gains one (test check, PR #590).

If a seed cannot express a line as written, keep the behaviour and choose another real seed; say so in the build report.

## Acceptance
- [ ] AC1: the report has no-op counts per template and property, and the ranked usage list per case, observed at a named commit
- [ ] AC2: every no-op has a class; every `unplaced` row has a hand verdict
- [ ] AC3: the report gives the re-derived split in both units, the "wrong if" reading and the limits
- [ ] AC4: tests pass, and `git diff --stat origin/main...HEAD` shows only the script, test, report and plan
- [ ] AC5: `make check-full` green on the head, then `git diff` again because `make lint` rewrites files; restore any changed `skill-versions.yaml` dates

## Coverage
| Task | Behaviour | AC | Pinned by |
|---|---|---|---|
| 1 | stepwise equals batch | AC1 | T10 |
| 1 | instrumentation leaves output alone | AC4 | T9 |
| 1 | status rules | AC2 | T1 to T7 |
| 1 | carrier matching order | AC2 | T8 |
| 1 | tables and usage | AC1 | task 3 check |

The converter-output conventions (A3 before/after, side-by-sides) do not apply: no converter output changes, which T9, the diff stat and the snapshot tests in `make check-full` show.
