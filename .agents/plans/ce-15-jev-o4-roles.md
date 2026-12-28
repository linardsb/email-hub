# Jev O4 style roles and the pre-registered O3 re-run (#433, CE-15)

**Epic**: #439 · **Base**: `main` @ 1f2f6d02 · **Builds on**: `.agents/plans/jev-shadow-classifier.md` (#413),
`.agents/plans/ce-25-jev-boundary-o5.md` (#448)
**Loop**: PIV (`piv-plan-implementation`, `piv-implement`, `piv-validate`).

## Goal
Measure, in shadow only, whether Jev picks text roles and surface roles better than the converter does today, and
re-run the slot question (O3) with better wording on a larger sample. Converter output does not change.

## Decided by the operator (do not reopen)
- The O3 sample has n >= 30 (Q1, 2026-09-30).
- The rule is the #413 rule, written and committed before any label is read.

## Out of scope
- Any converter change. `_detect_content_hierarchy`, `_detect_inner_bg` and `component_matcher.py` are only read.
- `data/debug/jev_shadow_labels.yaml`: `scripts/vlm_shadow_report.py` checks its sha256 at run time.
- Re-running or relabelling O1 and O2. Case 8 (performance), which has no hand build.
- Held-out transfer: #423 has no designs yet, so the report says "not measured".
- A constant-answer line or a heading / not-heading score for O4: neither is in the #413 rule or the ticket.
- Removing `mj-*` layer names from the O1 to O3 state: that would change O3's input beyond its question.
- Coloured wrappers above a section. They sit outside the section's subtree and are shared by several sections.

## Baseline facts (all `observed` on the base with `capture_case`)
| case | 5 | 6 | 7 | 9 | 10 | reframe | total |
|---|---|---|---|---|---|---|---|
| O3 slots asked (one source node, `o3_eligible`) | 3 | 5 | 9 | 7 | 8 | 8 | 40 |
| texts (`section.texts`) | 14 | 9 | 27 | 10 | 27 | 20 | 107 |
| filled frames (D4) | 19 | 4 | 21 | 8 | 9 | 19 | 80 |

- Today's answers: texts heading 26, body 81; frames section_band 37, button_fill 23, card_surface 12, none 8.
- The brief's 157 texts and 72 frames include case 8 and were not re-run. This table replaces them.
- 7 of the 40 slots have one candidate node. In no section do the asked slots outnumber the candidates.
- `build_section_state` sends `counts.headings`, the converter's own `is_heading` count, so O4 needs its own state.

## Decisions
- D1: Labels go to `data/debug/jev_shadow_labels_o4.yaml`, not to the file the ticket names. That file is frozen by
  hash, and its 20 O3 rows were chosen as disagreements plus two designs, so they cannot be reused.
- D2: The new O3 design replaces the old one in `o3_questions`, so there is one O3 wording for both modes.
  - A Choice per slot over the candidate nodes, each option described as text, with no `none_of_the_above` option.
  - A Noul `o3_<slot>_empty` per slot: should the slot stay empty? It carries `EMPTY_SLOT_RULE`, the rule the first O3
    labels were made under, which the labelling rules repeat word for word.
  - P(empty) >= 0.5: the answer is `none_of_the_above`, confidence P(empty). Otherwise `resolve_slots` over the
    non-empty slots picks one node per slot, confidence (1 - P(empty)) x p(option).
  - One candidate: no Choice is sent, because there is nothing to choose, and p(option) = 1. The API's documented
    confidence formula divides by zero for one option.
  - No node left for a slot: `none_of_the_above`, confidence P(empty). It cannot happen on these 40 slots.
- D3: Text role. Subjects: every `section.texts` entry. Baseline: `heading` if `is_heading`, else `body`. Scored over
  all four options, so `label_eyebrow` and `legal` rows are baseline misses by construction.
- D4: Surface role. Subjects: visible FRAME, COMPONENT and INSTANCE nodes with a fill in the section's subtree, root
  included. Baseline, read from the shipped `EmailSection`: a node in `section.buttons` is `button_fill`; the root is
  `card_surface` if `inner_bg` is set, else `section_band`; any other frame is `none`, because the converter reads no
  fill from it.
- D5: `build_role_state` in `state.py` describes every visible text and filled frame from the design tree and the fill of
  the wrapper behind the section: no node ids, layer names, hex colours, pixel values or converter decisions.
  `plan_roles` picks which items are asked. `build_section_state` is unchanged. Changed after a design review, before any
  label: widths are relative to the email, size words do not repeat the options, size and weight follow the style runs, a
  rule line is not an image, a frame says whether one image covers it, and button labels are shown. The marks for "inside
  a button" are gone, because they depended on layer names. `none` now says "a backdrop hidden behind a picture" for
  "image backdrop".
- D6: One role request per section, one Choice per subject. The texts next to a line are the evidence for its role, and
  questions in one request cannot see each other.
- D7: `--o4` sends two requests per section: O3 alone on the unchanged section state, and the roles on their own state.
  O1 and O2 are not asked, so their old records stay.
- D8: The #413 rule, unchanged, through `report_rule`. O3 n = 40, every asked slot, all labelled. Derived: 37/40 gives a
  Wilson bound of 0.801, 36/40 gives 0.769.
- D9: Order: verdict tests; pre-registration, rules and code; labels with their sha256 in the message; draft pull
  request; the owner's run; report. No Jev call before the label commit.

## Deferred items touching this plan
| id | match | decision |
|---|---|---|
| `tech-debt-19-design-sync-flag-cull-deeper` | names the jev_shadow settings | avoid: no config field is added |

## Tasks

### Commit 1: verdict tests
1. `test_jev_shadow.py`: three cases through `_summary` on `o5_boundary_split` rows.

| case | rows | expect | fails when this is removed |
|---|---|---|---|
| Wilson | design 5, 20 rows at 0.95: 1 fix, 1 row both wrong, 18 both right | `don't wire it in (no threshold meets` | `lower >= 0.80` in `report_rule` |
| no fix | design 5, 20 rows, both right | `don't wire it in (no threshold meets` | `fixes >= 1` in `report_rule` |
| held-out pick | design 5: fix at 0.9, break at 0.6, 18 right at 0.9; design 6: 20 right at 0.9 | `passes at t=0.7` | `fixes >= 1` in `_pick_threshold` |

`len(above) >= MIN_N` cannot have such a test: the Wilson condition already refuses every n below 16.

### Commit 2: pre-registration, rules, code
| # | File | Change |
|---|---|---|
| 2 | `data/debug/jev_shadow_o4_preregistration.md` | Questions word for word, subjects, baselines, rule, O3 n, labels, wrong-if, disclosure. |
| 3 | `data/debug/jev_shadow_o4_labeling_rules.md` | Every option description verbatim, the O3 rule, how to fill a row. No baseline answer. |
| 4 | `jev_shadow/questions.py` | D2 `o3_questions`; `TEXT_ROLE_OPTIONS`, `SURFACE_ROLE_OPTIONS`, `o4_questions`; the `NONE_OPTION` branch of `resolve_slots` goes. |
| 5 | `jev_shadow/state.py` | `build_role_state`, `candidate_descriptions`. |
| 6 | `jev_shadow/shadow.py` | `_o3_records` shared by both modes; `RolePlan`, `plan_roles`, `run_o4_shadow`. |
| 7 | `scripts/jev_shadow_report.py` | `--o4` for the run, dry run, template and summary; every O4 row printed; O1 to O3 and O5 tables unchanged. |
| 8 | `test_jev_shadow.py`, `test_jev_shadow_state.py` | See Tests; written by another agent than the builder. |

### Commit 3: labels
9. `data/debug/jev_shadow_labels_o4.yaml`, 227 rows (derived: 40 + 107 + 80), from the blank template. Two blind
   labellers work separately from the rules, the hand builds and the reference images. A third, equally blind, labels
   only the rows where they differ. The majority wins; when all three differ, the third labeller's answer stands and the
   row is named in the report. No label is edited after this commit.

### Draft pull request, then the owner's run
10. The description opens with the owner's steps and says the pull request must not land before
    `docs/jev-shadow-report-o4.md` exists.

### After the send-back
11. `docs/jev-shadow-report-o4.md`, in the shape of the O5 report: pass or fail per point from the `Rule result` lines;
    O3 against 36/40 and the old 9/20; the rows where the baseline was wrong; labels (sha256, agreement, sources); cost
    and latency; "held-out: not measured"; the transfer caveat; the SHAs of commits 2 and 3; the pasted output. If the
    sha256 differs or a request failed, ask for another run and write no verdict.

## Tests (Jev mocked, real `capture_case` fixtures)
| # | Behaviour | Expected |
|---|---|---|
| T1 | O4 subjects | 107 texts and 80 frames over the six designs, held by T2 and T9; the test per design was removed (review F6) |
| T2 | O4 baselines | heading 26, body 81; band 37, button 23, card 12, none 8 |
| T3 | O3 per case | 3/5/9/7/8/8 slots; every option described; no `none_of_the_above`; one `_empty` Noul per slot; no Choice for a single candidate |
| T4 | role state and questions | excerpts present; no node id, `mj-`, hex or pixel value, and no converter decision |
| T5 | O3 resolution | P(empty) 0.7: none at 0.7. P(empty) 0.2 with p 0.9: the node at 0.72. Two slots wanting one node: one each |
| T6 | mocked Jev echoes the baseline under `--o4` | all records agree; no O1 or O2 record |
| T7 | flag off or no key | `[]` |
| T8 | one request returns 500 | its records carry an error, the others are answered, the request count equals the plan; the run names the case to run again and exits 1 (review F3) |
| T9 | label template | blind keys only; refuses to overwrite labels |
| T10 | `--o4 --summary` | exit 1 on a null O3 label; sha256 and one `Rule result` per point |
| T11 | rules file | every option description verbatim |
| T12 | default summary on the old label file | O3 still optional |
| T13 | no `--cases` | `--o4` runs the six designs, the other question sets all seven (review F5) |
| T14 | `--cases` with an unknown id, or empty | one line with the valid ids, non-zero exit, nothing started (review F4) |

## Acceptance
- [ ] AC1: `git log` on the branch shows verdict tests, pre-registration, labels, in that order; the report cites the SHAs.
- [ ] AC2: T1 to T5 pass.
- [ ] AC3: output is byte-identical: `make snapshot-test` and `test_ladder_no_drift` pass, and no `expected.html`,
  template or converter module is in the diff.
- [ ] AC4: after the owner's run, the report gives pass or fail per point under the pre-registered rule.
- [ ] `make check-full` is green on the head.
