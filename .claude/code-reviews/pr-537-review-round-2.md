**Verdict: REQUEST CHANGES.** This is posted as a comment because the PR is self-authored and GitHub blocks a formal review from the author. Only H1, the red required Trivy check, blocks, and the fix for it belongs on `main`. None of this round's new findings blocks on its own: once Trivy clears, what is left is 3 Mediums and 6 Lows.

# PR #537 review, round 2: chore(skills): cap plans at 300 lines with a shorter template

**Head** `b2f4cb9b34543684a6343ade45d9ada6f4c9644f` · **Base** `main` @ `d9e83d7c75b0cea4211dcc5de43b61dedde261e7` · round 2

**Plans:** taxi `.claude/plans/plan-cap-300-lines.md` (email-hub tasks 10 to 25) and `.claude/plans/plan-cap-300-finish.md`
(email-hub tasks 8, 12, 14, 16, 18, 20; review fixes tagged there).
**Reports:** taxi `.claude/reports/plan-cap-300-lines-report.md`, `.claude/reports/plan-cap-300-finish-report.md`;
this repo `.claude/reports/pr-537-review-fixes.md`.

## Summary

The round-1 fixes are in, and every hunk of the third commit maps to a review-fix line tagged in the finish plan. H2 is
closed: the three sentences are gone, and removing them opens no new gap. `(blocks)` now has one meaning in the template,
the Report section and `piv-run-full-loop`. The gate is green on the head (`observed`, table below). All CI jobs pass
except Trivy.

What is still wrong:
- **H1, carried over**: the required `Container image scan (Trivy)` check is still red, on the same 5 HIGH CVEs in
  `gosu`. `main` has not moved, so nothing could have fixed it there.
- **Two Mediums from the fix-mechanism pass**, both about what the #343 fixes newly permit:
  - A departure from the ticket no longer stops the full loop, which is intended (lines-plan D4). The loop now builds
    the plan's Default and does not surface the question or that Default to the owner.
  - `piv-commit` now records each task edit "with the line as planned", but no skill reads that record, so the scope
    flag is still judged against the rewritten plan.
- **One Medium in the PR body**: the Summary still says the final wording was tried on a ticket.
- **Lows**: a derived count with no stated condition, a stale "not fixed" line, and three small mismatches between the
  plans and the text.

Counts: 0 Critical · 1 High (carried over) · 3 Medium · 6 Low.

## Issues

### High

**H1 (round 1, still open). Required check `Container image scan (Trivy)` failed.** Location: `.github/workflows/ci.yml`
(step `Trivy scan — db`) and `.trivyignore`.
- **Re-observed** in run 50272365633 on `b2f4cb9b`: `Total: 5 (HIGH: 5, CRITICAL: 0)`. The CVEs are CVE-2026-97044,
  -97047, -97048, -97049 and -97053, all in Go stdlib v1.24.6 inside `gosu`, which comes with the `pgvector:pg16`
  base image. As a result, `Ready for review` also fails.
- **Not caused by this PR**: it is Markdown only, and `origin/main` is still `d9e83d7c`.
- **Fix:** on `main`, add dated `.trivyignore` entries in the existing "pg16 base gobinary" pattern, or bump the image.
  Then re-run this PR's CI.

### Medium

**M1. The full loop now builds a departure from the ticket and does not surface the question or the Default it took.** Locations:
`.claude/skills/piv-run-full-loop/SKILL.md:31-33` and `:55-79`; `.claude/skills/piv-plan-implementation/SKILL.md:21-24`
and `:132`.
- **What section 1 does**: where a plan does less than a line of the ticket, section 1 makes that an Open question with
  the ticket's reading as one option. It does not make it a Decision.
- **What the #343 M1 fix changed**: `(blocks)` now means only a missing seam (`:130-131`). So a departure is a Q2-type
  question, and "the build follows [its Default] until the owner answers" (`:132`). The loop STOP line says the same:
  "Other questions carry a Default the build follows".
- **Effect**: in a hands-off run the owner never answers. The loop builds the plan's Default, which is often the
  narrower reading. Its Final Summary (`:55-79`) lists the plan path, files, tests and the commit, but not the Open questions or the Defaults the build took.
  `piv-implement`'s report template (`:114-136`) does not list them either.
- **Why it matters**: `CLAUDE.md:38` says "If a requirement has more than one reasonable reading, ask with 2–3 options
  … Never pick silently." Under one reading of the old template line ("would change the tasks"), such a question stopped
  the loop (#343 M1).
- **Constraint pass**: lines-plan D4 and finish task 7's Watch forbid marking departures `(blocks)`. This fix does not
  stop the loop and does not touch the section 1 rule.
- **Fix:** add to `piv-run-full-loop`'s Final Summary: "Open questions: each with the Default the build followed".

**M2. The "line as planned" record that `piv-commit` now keeps has no reader, so the scope flag is judged against the
rewritten task.** Locations: `.claude/skills/piv-commit/SKILL.md:30-35` and `.claude/skills/piv-review-pr/SKILL.md:92-101`.
- **The fix**: `piv-commit` edits a task's Change line to match what shipped. Since #343 M5 it also says "so does each
  edit to a task's text, with the line as planned", meaning the edit stays under Deviations.
- **No reader**: `grep -rn "as planned" .claude/skills .claude/commands .claude/rules` finds only `piv-commit:35`.
- **What the scope pass reads instead**: it judges "Code no plan task asked for" against "the plan Phase 2 loaded",
  which is the edited plan.
- **Effect**: code folded into an edited Change line never trips the High flag. Lines-plan task 4's Watch names exactly
  this risk ("or task 3's flags cannot fire").
- **A second gap**: no skill says who writes the as-planned line. `piv-implement`'s Deviations template has no slot for
  it, and `piv-commit` does not say to add it.
- **Fix:** in the scope pass, add "where Deviations quotes a task's line as planned, judge 'asked for' against that
  line". In `piv-commit`, add "add the line as planned to that Deviations entry".

**M3. The PR body's Summary claims the final wording was tried, but the third commit changed the planning skill after
the trial.** Location: PR body § Summary ("The final wording was tried on a fresh real ticket, CE-16 (#434), before this
PR") and § Validation ("Trial of the final wording").
- **What changed after the trial**: the third commit edited the planning skill's template Q1 and Q2 lines and its
  Report line (#343 M1). It also added the section 6 rule that Acceptance and Expected size stay as approved (#343 M2).
- **What the body admits**: the "Changed after the trial, untried" paragraph names only the `(blocks)` change, not M2.
- **What the record says**: the finish report (`:79-80`) says all the review fixes are "not tried on a ticket".
- **Fix:** write "The wording before the review fixes was tried on CE-16 (#434). The fixes to `(blocks)` and to
  Acceptance and Expected size after implementation starts came after the trial and are untried."

### Low

- **L1.** PR body § Validation: "six ticket lines are still narrowed without a question" is `derived`, and the body does
  not state its condition. `email-hub-434-compare.md:54-120` lists 10 items. Eight of them were raised as no question:
  #13, #15, #8, #20, #22, #4, plus #27 and #28a, which the comparer calls minor. #16 is half raised (Q2). "Six" holds
  only if the two minor items are left out. **Fix:** "six (eight counting the two the comparer calls minor)".
- **L2.** PR body § Notes: "the ten Lows are reported, not fixed". The fix report says "L9 was fixed in passing", and L10
  was reworded in taxi's plan. **Fix:** "L9 fixed, L10 reworded in taxi; the other eight reported, not fixed".
- **L3.** Commit `98bec5ba`'s message still reads "Round 2 passed: a 263-line plan with no requirement lost" right after
  "Section 1 now says …". That is the causal credit round-1 M1 took out of the PR body. **Fix:** if the PR is squash
  merged, write the squash message from the PR body, not from the commit messages.
- **L4.** `.claude/skills/piv-plan-implementation/SKILL.md:171-172` against finish-plan tasks 7 and 8 (review #343 M2).
  The plan says "After handover, Acceptance and Expected size are not edited". The skill says "Once implementation
  starts", which leaves both editable between handover and the start of the build. **Fix:** align them; the simplest is
  to change the plan line to "once implementation starts".
- **L5.** Undocumented deviations from lines-plan tasks 10 and 16:
  - Task 10 puts "the deferred-items grep" in section 7. The skill has it in section 2 (`:35-39`), which is reasonable
    because the grep is mandatory and section 7 lessons apply only "where the ticket touches", but
    `plan-cap-300-lines-report.md` § Deviations does not say so.
  - Task 16 (via 7) says "500 to 1,500 changed lines is only reachable when the change is mechanical or sits in few
    files". `piv-slice-epic/SKILL.md:44-45` says "often around 500 …, and up to 1,500 only when …", which makes 500 the
    usual size.

  **Fix:** add one line for each to the report's Deviations, or align the text with the plan.
- **L6.** Out-of-date Makefile line numbers, not caused by this PR. Round 1 checked target names, not line numbers:
  - `.claude/skills/piv-implement/SKILL.md:28` cites `Makefile:259-261` for `make db`, which is at `:280`.
  - `:31` cites `Makefile:263-264` for `make db-migrate`, which is at `:284`. Both cited ranges are now the `sdk` targets.

  No task covers these lines. **Fix:** a follow-up that cites target names, per lines-plan D8.

## Round-1 findings: status

| Finding | Status | Evidence |
|---|---|---|
| H1 Trivy | **open** | re-observed red, same 5 CVEs; `main` unchanged at `d9e83d7c` |
| H2 three sentences no task asked for | closed | `grep -c 'add no test\|Take expected values' piv-implement/SKILL.md` -> 0; `grep -c 'points at another file' piv-review-pr/SKILL.md` -> 0 (re-run at head); tagged as finish tasks 16, 20 |
| M1 trial claim in PR body | closed, on my reading of the live body | the body gives both rounds' comparer counts (1/6/4, 0/8/2, both re-checked against `email-hub-434-compare-r1.md:13-15` and `email-hub-434-compare.md:54`) and says one run per round. The fix report gives no closing command for it. New body issues: M3, L1 |
| L1 third plan format | open | `piv-implement:46`, `piv-review-pr` old-format line |
| L2 "amends the plan" | open | `piv-implement:147`, `converter-fix:130` |
| L3 slicing figures' provenance | open | `piv-slice-epic:41-45` |
| L4 "plan's size equals" | open | `piv-plan-implementation:167` |
| L5 cap "at handover" | open | `CLAUDE.md:72` |
| L6 tests asked for / tagged fix lines | first half settled by H2's removal; second half open | `piv-review-pr:99-101` |
| L7 "§ Parallel Work Awareness" | open | `piv-commit:27`; the rule is at `CLAUDE.md:79` |
| L8 departure check in §6 | open, and now matters more (M1) | `piv-plan-implementation:147-168` |
| L9 R6/R7 quote | fixed | PR body and finish report `:41` quote only the R7 part |
| L10 finish plan Expected size tag | reworded in taxi (`plan-cap-300-finish.md:19`: `expected`, set after round 1) | it is still an in-place edit of Expected size after implementation started, which the #343 M2 rule this PR adds forbids. The finish report's Deviations documents it, so it is not raised again |

The Lows stay open as the owner's brief asked; this is a record, not a request.

## Fix-mechanism pass (round 2)

- **H2 (closed by removal)**: nothing newly permitted.
  - With "add no test the table does not list" gone, `piv-review-pr:96-97` ("Tests … are asked for") no longer
    conflicts with anything.
  - Without the "points at another file" rule, an old-format plan's delegated content is still asked for by its task.
  - `piv-implement:70` still names the old test sections.
- **#343 fixes applied in the same commit** (not round-1 Highs here, checked anyway because they change reader
  behaviour): M1 (`(blocks)`) leads to this round's M1, and M5 (the as-planned line) to this round's M2.
- **Fix report**: H2 has a grep and an output for each sentence. M1 has neither, so I closed it from the live body, not
  from the report.

## Scope pass

| Check | Result |
|---|---|
| Round-2 hunks (`98bec5ba..b2f4cb9b`) against tagged plan lines | every hunk maps: `piv-plan-implementation` Q1, Report and §6 lines to task 8 (review #343 M1, M2); `piv-run-full-loop` to task 12; `piv-fix-review-findings` rewrap to task 14; `piv-review-pr` grep and removal to task 16; `piv-commit` to task 18; `piv-implement` removal to task 20 |
| Template Q2 clause "the build follows it until the owner answers" | asked for: it restates finish tasks 11 and 12 ("other questions carry a Default the build follows"), and task 8 is tagged review #343 M1, whose fix asks to "say whether a Default counts as an answer". Not flagged |
| Expected size | about 936 for email-hub (`derived` in round 1: task 10's 635 + 210, tasks 11 to 25's own sizes summing to 87, and finish task 8's 4). Counted: 972 (`observed`, `git diff --shortstat origin/main...HEAD` gives 473 + 666 = 1,139, minus 134 + 33 = 167 for the round-1 review and fix report). That is 1.04×, and still under 2× without the subtraction. No flag. The finish plan's review fixes are tagged and not counted. |
| Constraint pass | M1's fix leaves the section 1 rule without `(blocks)` (finish task 7 Watch, lines-plan D4). M2's fix does not change Acceptance or Expected size (lines-plan task 4 Watch). L5's fix is one report line. L6 is left to a follow-up, because no task covers those lines. |

## Numbers pass (PR body at `b2f4cb9b`)

| Claim | Provenance | Result |
|---|---|---|
| 18 files, 473 insertions, 666 deletions | `observed`, `git diff --shortstat` | holds |
| 7 skills + 6 commands + rules + ledger + `CLAUDE.md` + review + fix report | `observed`, file list | holds (7 + 6 + 5 = 18) |
| pytest 9380/0/130, vitest 780/0 at `b2f4cb9b`, window 10:01:46Z to 10:03:54Z | `observed`, record-gate | holds: the log `20261218T100146Z-b2f4cb9b.log` exists, and my re-run gives the same counts |
| Round 1: 296 lines, 1 lost / 6 weakened / 4 changed | `observed` | holds (`wc -l`; r1 tally `:13-15`) |
| Round 2: 263 lines, 0 / 8 / 2 | `observed` | holds (`wc -l`; compare `:54`) |
| "six ticket lines still narrowed without a question" | `derived`, condition unstated | L1 |
| "four buildability faults", five calls in `test_column_width_budget.py` | `observed` | holds (compare `:125-137`, B1 to B4) |
| "The final wording was tried" | — | M3 |
| "ten Lows reported, not fixed" | — | L2 |
| H1: 5 HIGH in `gosu` | `observed` | holds, re-observed in this round's run |

## Validation

| Check | Result |
|---|---|
| `record-gate.sh` (`make check-full`, Node 22) at `b2f4cb9b` | exit 0, `short_gate` false, `dirty`/`dirty_after` false. pytest 9380 passed, 0 failed, 130 skipped; vitest 780 passed, 0 failed. Window 2026-12-18T10:05:21Z to 10:07:42Z; log `.claude/state/gate/20261218T100521Z-b2f4cb9b.log` |
| CI gate jobs: Backend, Frontend | pass |
| CodeQL (analyze + gate), Semgrep SAST and OSS, both migration jobs, integration, E2E smoke, SDK drift, commit lint | pass |
| Container image scan (Trivy) | **fail** (H1) |
| Ready for review | fail, because of H1 |
| Code-scanning alerts on `refs/pull/537/merge` | 0 open, queried after CodeQL and Semgrep finished |

**Guarantees pass: skipped.** The live `origin/main` tip `d9e83d7c` (after `git fetch origin`) equals round 1's
recorded `**Base** main @ d9e83d7c`, so the base has not moved.

## What's good

- `(blocks)` has one meaning in all three places that use it, and taxi #343's review was applied to the same text here
  rather than letting the two repos drift.
- Every round-2 hunk was tagged in the plan before it was made, and the fix report gives a grep and a count for each one.
- The live files hold no 700-line cap, and every plan reader still accepts both formats. Lines-plan Watch constraints
  still hold: `preflight-check.md` Step 2 is on line 13, the Deferred Items table keeps its exact name, and the ledger
  rows point at section 6.
- The PR body now gives both rounds' comparer counts and says one run per round. That is the honest form of the claim.

## Recommendation

Request changes:
1. Clear H1 on `main`, then re-run CI.
2. Fix M1 (one Final Summary line) and M2 (one scope-pass sentence and one `piv-commit` clause), each tagged in the finish
   plan first.
3. Restate the Summary per M3.
4. The Lows are optional.

Then a human reviews and merges.
