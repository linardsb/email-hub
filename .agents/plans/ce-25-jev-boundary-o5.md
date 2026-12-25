# Jev section-boundary shadow question o5 (#448, CE-25)

**Epic**: #439 · **Base**: `main` @ d853267d · **Builds on**: `.agents/plans/jev-shadow-classifier.md` (#413)
**Loop**: PIV (`piv-plan-implementation`, `piv-implement`, `piv-validate`).

## Goal
Measure, in shadow only, whether Jev draws section boundaries better than today's geometry rules. There are two yes/no
questions: does one candidate hold more than one section, and do two neighbouring candidates belong to one section?
Truth is a blind label file made under a written band rule. The baseline is the bands the converter renders today.
Converter output does not change.

## Decided by the operator (do not reopen)
- A section is a visual band or block. The baseline is rendered bands. Text arm only.
- A side-by-side card or icon row is one section. Only mammut's target is restated. The maap, Starbucks and reframe
  targets stay, and the report says they disagree with the rule and why.
- The owner makes the live calls on the branch before landing. The report is then written in the same pull request.

## Out of scope
- The JSON-plus-image arm. #433's questions. Relabelling O1 to O3.
- Any edit to `layout_analyzer.py`, `sibling_detector.py`, `converter_service.py` or a renderer.
- Held-out transfer. #423 has no designs yet, so the report says "not measured".

## Expected size
About 450 changed lines: code 270, tests 180 (`expected`). The label file, documents and plan are not counted.

## Decisions
- D1: Two decision points, `o5_boundary_split` and `o5_boundary_pair`, each with its own verdict. Pooling 56 mostly easy
  pairs with 38 splits would inflate n and the Wilson bound.
- D2: One request per question, not one per email, so one answer's state does not contain another's subject. At most 94
  requests (derived: 38 + 56).
- D3: Both are Noul (yes/no) questions. Split maps to `one`/`more`, pair to `same`/`different`. Confidence is
  `max(p, 1 - p)`, as O2 does.
- D4: A split label is stored as a count, `sections: N`. `one`/`more` is derived from it when labels load, because a
  yes/no label cannot give mammut's target.
- D5: Implied sections of a design = (pairs + 1) + sum of (`sections` - 1) - number of `same` pairs. A candidate with
  fewer than two child groups counts as 1.
- D6: The #413 rule is unchanged. A constant answer (`one`, `different`) is scored beside Jev. A pass where Jev is right
  on no more rows than the constant is reported as "no evidence to wire in".
- D7: `run_jev_shadow` and the new entry point share one request loop. `input_tokens` and the new `latency_ms` are
  stamped there, on the first record of each request.
- D8: Order: rule and code, then labels with their hash, then any Jev call. The ticket puts the label hash in the
  pre-registration commit, but no hash exists before the labels do. It goes in the label commit's message and the report.

## Deferred Items Touching This Plan
| id | match | decision | why |
|---|---|---|---|
| `phase-53-d3-mammut-below-candidate-undercount` | `ladder_harness.py`, `data/debug/manifest.yaml` | close if the labels give 12, else carry forward with the new number | task 10 |
| `phase-53-a2-advisory-section-gate` | the same files and both gate tests | carry forward, text updated | `regression_runner.py:168` still reads the converter's own count |
| `phase-53g-band-item-spacing-defaults-vs-wrapper-padding` | `sibling_detector.py` | avoid | that file is only read |

## Baseline facts (all `observed` on the base over `data/debug`)
| case | 5 | 6 | 7 | 8 | 9 | 10 | reframe | total |
|---|---|---|---|---|---|---|---|---|
| candidates | 9 | 5 | 8 | 10 | 8 | 12 | 11 | 63 |
| split questions | 6 | 4 | 5 | 7 | 4 | 7 | 5 | 38 |
| pairs | 8 | 4 | 7 | 9 | 7 | 11 | 10 | 56 |
| rendered bands | 13 | 9 | 8 | 10 | 8 | 12 | 11 | 71 |

Only four candidates render as more than one band: 5/2833:1641 (3), 5/2833:1727 (3), 6/2833:1440 (2), 6/2833:1453 (4).
No band spans two candidates, so today's pair answer is always `different`.

## Tasks

### Commit 1: rule, questions, code
| # | File | Change |
|---|---|---|
| 1 | `data/debug/jev_shadow_o5_labeling_rules.md` | `SECTION_DEFINITION`, the nine rules, how to fill a row. No targets, heuristic answers or worked example from the seven designs. |
| 2 | `data/debug/jev_shadow_o5_preregistration.md` | Rule, questions, label source and protocol, baseline, D5, D6, D8, restated "wrong if", disclosure, expectation. |
| 3 | `app/design_sync/jev_shadow/questions.py` | `SECTION_DEFINITION` (rules 1 to 5 and 9), `o5_split_question()`, `o5_pair_question()`. |
| 4 | `app/design_sync/jev_shadow/state.py` | `child_groups`, `build_split_state`, `build_pair_state` over one candidate serialiser. No node ids, layer names, hex colours or pixel values. `build_section_state` output unchanged. |
| 5 | `app/design_sync/jev_shadow/shadow.py` | `latency_ms`; one private request runner for both entry points; `BoundaryPlan`, `plan_boundaries`, `run_boundary_shadow`. |
| 6 | `app/design_sync/tests/jev_shadow_capture.py` | Capture the one `group_by_wrapper` result as `CapturedCase.bands`. |
| 7 | `scripts/jev_shadow_report.py` | `--o5` for run, dry run, label template and summary; `implied_sections`; every o5 row listed; constant answer, label sha256, model and latency printed. O1 to O3 tables unchanged. |
| 8 | `test_jev_shadow.py`, `test_jev_shadow_state.py` | See Tests. |

### Commit 2: labels
9. `data/debug/jev_shadow_labels_o5.yaml`: generate the blank file with `--o5 --emit-label-template`. Two separate
   subagents label their own copy from the rules, the hand builds and the reference images, and nothing else. A third
   blind subagent labels only the rows where they differ; the majority wins; with three different counts the middle one
   is taken and named in the report. Commit with the sha256 in the message. No Jev call before this commit, no edit to a
   label after it.

### Commit 3: mammut restated from the labels
10. Let M be the implied count for case 10 (D5). A ruled change of definition, not a baseline moved to pass a check.
    - **Always**: `data/debug/manifest.yaml` case 10, `data/debug/10/manifest.yaml`,
      `docs/converter-fidelity-ceiling.md` sections 3 and 4, `.agents/plans/converter-epic-slices.md`, both ledger
      entries, `data/debug/ladder_snapshot.json` (case 10's `target`; after review also five stale `bags` counts).
    - **If M = 12**: delete `SEMANTIC_UNDERCOUNT_CASES`, `SEMANTIC_UNDERCOUNT_REASON` and the xfail branches that read
      them, update `baselines-and-gates.md`, close the mammut ledger entry.
    - **If M is not 12**: keep them, rewrite the reason with M and its direction, leave the ledger entry open.

### Draft pull request, then the owner's run
11. The description opens with the owner's steps and says the pull request must not land before
    `docs/jev-shadow-report-o5.md` exists. The owner runs `--check-key`, `--o5` and `--o5 --summary` and returns the
    printed output with a send-back.

### After the send-back
12. `docs/jev-shadow-report-o5.md`: verdict per question from the printed `Rule result` line and the constant answer;
    the rows where rendered bands were wrong; labels (sha256, agreement, sources); implied, target and rendered counts
    per design, with why maap, Starbucks, reframe and any other design disagree; cost and latency; "held-out: not
    measured"; the SHAs of commits 1 and 2; the pasted output. Check the printed sha256 against the committed label file.
    If it differs, or a request failed, ask for another run and write no verdict.

## Tests
Set-up: `capture_case` on real cases; Jev always mocked.

| # | Behaviour | Expected value |
|---|---|---|
| T1 | questions built per case | splits 6/4/5/7/4/7/5, pairs 8/4/7/9/7/11/10 |
| T2 | heuristic answers | `more` only for the four ids above; every pair `different` |
| T3 | captured bands per case | 13/9/8/10/8/12/11, pinned by `test_ladder_no_drift`; T2 fails if the capture breaks |
| T4 | both states on cases 5, 6, 9 | text excerpts present; no node id, `mj-`, hex or pixel value |
| T5 | arrangement | 6/2833:1453 and 6/2833:1440 beside; 10/2833:1141 and 7/2833:1941 below |
| T6 | mocked Jev echoes the heuristic | all records agree, no error |
| T7 | flag off or no key | 0 requests, `[]` |
| T8 | one request returns 500 | that record carries an error, the others are answered |
| T9 | tokens and latency | one stamped record per answered request in both entry points |
| T10 | label template | no heuristic, Jev or band key; second run refuses once a label is set |
| T11 | implied count, checked in T12 | 3 candidates, one with `sections: 2`, one `same` pair -> 3 |
| T12 | summary on o5 labels only | exit 0 with no O1 record; all rows, constant line and sha256 printed |
| T13 | summary with one row lacking a Jev answer | exit 1 |
| T14 | committed labels against the manifest | implied count of case 10 equals its `target_sections` |
| T15 | rules file and prompt | the rules file contains `SECTION_DEFINITION` |
| T16 | the #413 rule through the summary | a break at every passing threshold, or on the held-out design, is not "wire in" |

## Acceptance
- [ ] AC1: `git log` on the branch shows the rule commit before the label commit; the report cites both SHAs.
- [ ] AC2: both questions are asked for the right items, described as text (T1, T4, T5).
- [ ] AC3: the baseline is the converter's own rendered bands (T2, T3).
- [ ] AC4: after the owner's run, `docs/jev-shadow-report-o5.md` gives pass or fail per question under the unchanged
  #413 rule, with the constant answer beside it.
- [ ] AC5: output is byte-identical: `make snapshot-test` and `test_ladder_no_drift` pass, and no `expected.html` or
  converter module is in the diff.
- [ ] AC6: mammut's target equals the labels' count (T14) and no live document in task 10 still says 18.
- [ ] `make check-full` is green on the head.
