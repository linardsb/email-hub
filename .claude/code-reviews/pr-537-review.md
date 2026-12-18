**Verdict: REQUEST CHANGES.** This is posted as a comment because the PR is self-authored and GitHub blocks a formal review from the author.

# PR #537 review: chore(skills): cap plans at 300 lines with a shorter template

**Head** `98bec5ba6e9cc9fb98db1cd93920e41ee2c8142d` · **Base** `main` @ `d9e83d7c75b0cea4211dcc5de43b61dedde261e7` · round 1

**Plans:** taxi `.claude/plans/plan-cap-300-lines.md` (email-hub is tasks 10 to 25) and `.claude/plans/plan-cap-300-finish.md` (task 8).
**Reports:** taxi `.claude/reports/plan-cap-300-lines-report.md` and `.claude/reports/plan-cap-300-finish-report.md`.

## Summary

The PR covers both plans, and the gate is green on the head. The new planning skill is coherent. Every live reader of a plan accepts the new `Tasks` heading as well as the old ones:
- `piv-implement`
- `piv-commit`
- `piv-review-pr`
- `preflight-check` and `fe-preflight-check`
- `rules/deferred-items.md`

The 700-line cap is gone from all live files. Every Makefile target and path that the skill text names exists. Two things block the merge:
- **The required Trivy check is red.** The PR did not cause it.
- **The scope pass flags three skill sentences that no task asked for.**

There are also two Mediums. The trial result in the PR body omits the weakened requirements. The departure rule's evidence rests on one run per round.

Counts: 0 Critical · 2 High · 1 Medium · 10 Low.

## Issues

### High

**H1. Required check `Container image scan (Trivy)` failed.** Location: `.github/workflows/ci.yml:182-186` (step `Trivy scan — db`) and `.trivyignore`.
- **What failed:** the scan found `Total: 5 (HIGH: 5, CRITICAL: 0)` in `usr/local/bin/gosu` (Go stdlib v1.24.6, inside the `pgvector/pgvector:pg16` base image). The CVEs are CVE-2026-97044, -97047, -97048, -97049 and -97053, and none of them is in `.trivyignore`.
- **Not caused by this PR:** the PR touches no image. The same job fails on the two dependabot `services/mock-esp` PRs opened in the same minutes.
- **Why it still blocks:** Trivy is in the branch protection's required contexts. Because of it, the `Ready for review` job failed with "PR #537 stays a draft".
- **Fix:** on `main`, add dated `.trivyignore` entries in the existing "pg16 base gobinary" pattern, or bump the pgvector image. Then re-run this PR's CI.

**H2. Scope pass: skill text that no plan task asked for.**
- **The reading used:** in a PR that changes only skills, the skill text is the code. A sentence counts as asked for when it does one of these:
  - implements a task's Change or Watch line, or a Decision;
  - carries a rule that used to reach the implementer through the old plan template. D1 moves those rules out of the template.

  By that reading, `piv-implement:57-58` ("Watch wins") is asked for. It replaces the old template's binding-GOTCHA sub-bullet. These three are not asked for:
  - `.claude/skills/piv-implement/SKILL.md:70`: "add no test the table does not list". Tasks 2 and 11 only rename the test step's headings. The wording is copied from gilchrist `piv-implement/SKILL.md:74` (the plan's Builds-on source), but no task names it, and neither report lists it as a deviation. The old bullet it replaces, "Ensure tests cover edge cases", is gone.
  - `.claude/skills/piv-implement/SKILL.md:72`: "Take expected values from the table, never from what the code returns". No task, Decision or source asks for it.
  - `.claude/skills/piv-review-pr/SKILL.md:103-104`: "where a task points at another file for its content, read that file; if it is gone, report that instead of a High". Tasks 3 and 12 list the scope-pass details, and this is not among them.
- **Fix:** remove the three sentences. This PR's own rule (`piv-fix-review-findings:113`) says to remove code no task asked for, never to add a task for it. If the owner wants them, that is a decision to record in the plan, not a reviewer's call.

### Medium

**M1. The trial claim in the PR body ("round 2 … no requirement lost") leaves out what round 2 weakened.** Location: PR body § Validation, 3rd paragraph.
- **What the comparer counted:** `plan-cap-finish/email-hub-434-compare.md:54` says "**0 lost, 8 weakened, 2 changed.**" Round 1 was 1 lost / 6 weakened / 4 changed. The rule the second commit adds targets exactly "does less than a line of the ticket", which is the *weakened* bucket, and that bucket grew from 6 to 8.
- **What the body says:** it names "two departures … made as decisions" (D1 edge spacers, D2 `resolve_column_widths`). The comparer also records four ticket lines narrowed with no question at all, not as Decisions:
  - #13: AC5 passes if one section rises;
  - #15: the R9 half of the "wrong if" condition;
  - #20: no side-by-side for c5;
  - #22: the A3 stop rule is written only for c5/c7.
- **Attribution:** "After the second commit, round 2 …" credits the commit. Between rounds the prompts were held constant, but the agents were fresh, and there was one run per round. So 1 → 0 lost cannot be separated from run-to-run variance.
- **Fix:** write "0 lost, 8 weakened, 2 changed (comparer count); six narrowings still made without a question (D1, D2, #13, #15, #20, #22)". Then call the result one run per round, not proof of the rule.

### Low

- **L1.** `.claude/skills/piv-review-pr/SKILL.md:103` and `.claude/skills/piv-implement/SKILL.md:46`. "Old format" is defined as `STEP-BY-STEP TASKS`/`GOTCHA`/`VALIDATE`. `be-planning`, `fe-planning`, `parallel-plan` and `fe-parallel-plan` still write a third live format (Files to Create/Modify, Implementation Steps), and neither definition names it. **Fix:** "any plan without `## Expected size`: skip that flag; its Implementation Steps count as tasks".
- **L2.** `.claude/skills/piv-implement/SKILL.md:149` and `.claude/skills/converter-fix/SKILL.md:130` still say piv-commit "amends the plan". That echoes the retired AMENDMENTS log (`piv-commit:32`: "No amendments log"). **Fix:** "edits the plan in place".
- **L3.** `.claude/skills/piv-slice-epic/SKILL.md:44-46`. "often around 500 … up to 1,500" has no provenance tag, and the `derived` sentence before it does not state its condition: the other sections stay at 120 lines whatever the file count. The arithmetic itself holds: 120 + 20×8 = 280 and 120 + 10×8 + 20×4 = 280, both ≤ 300. **Fix:** tag 500 and 1,500 as `expected`, and add "assumes Tests, Coverage and Acceptance fit in the 120".
- **L4.** `.claude/skills/piv-plan-implementation/SKILL.md:166`. "The plan's size equals the sum of its code and test tasks" can be read as the `wc -l` count from line 148. **Fix:** "The Expected size equals the sum of the code and test task sizes."
- **L5.** `CLAUDE.md:72`. It says "≤ 300 lines", but `piv-plan-implementation:170` says the cap applies at handover, and piv-commit and fix-review-findings grow plans after that. **Fix:** "≤ 300 lines at handover".
- **L6.** `.claude/skills/piv-review-pr/SKILL.md:96-101`. Two problems:
  - "Tests … are asked for" while `piv-implement:70` forbids tests the table does not list. This goes away if H2 removes that clause.
  - "leave out … tagged review fixes" does not say how to find those lines: the `review Fn` tags live in the plan, not in `gh pr diff`.

  **Fix:** "the lines of files and tests named by plan lines tagged `review Fn`".
- **L7.** `.claude/skills/piv-commit/SKILL.md:27`. "CLAUDE.md § Parallel Work Awareness" does not exist. The rule is the "Parallel work" bullet at `CLAUDE.md:79`. The reference came from base, but this PR rewrote the line. **Fix:** "(CLAUDE.md § Workflow, 'Parallel work')".
- **L8.** `.claude/skills/piv-plan-implementation/SKILL.md:21-24` (and §6 at :146-167). The departure rule sits only in §1. In round 2 it was followed for Q1 to Q5 and missed six times (M1).
  - The code-reviewer suggested marking every departure `(blocks)`. `plan-cap-300-finish.md:89-90` (task 7's Watch) forbids that, so it is not recommended here.
  - The template's own `(blocks)` definition (`:130`, "would change the tasks") already covers a departure whose default is the narrower reading.

  **Fix:** add a §6 check: "No Decision, task or AC does less than or other than a ticket line; each such is an Open question".
- **L9.** PR body § Validation and `plan-cap-300-finish-report.md:39`. They say round 1 "lost 'Closes: R6, and the column-width part of R7'". The r1 comparer (`plan-cap-round1/email-hub-434-compare-r1.md:25-26`) marks R6 *carried* (I2) and only the R7 part *lost* (I3). **Fix:** quote only "the column-width part of R7".
- **L10.** taxi `.claude/plans/plan-cap-300-finish.md:19` (not in this PR's diff). It says Expected size "8 (`observed`, `git diff --stat`)", but the report (`:69-70`) says it was set *before* the fix, when no diff existed. Setting the size after the fact is also what `piv-commit:33-34` now forbids. **Fix:** tag it `expected`, and say it was set after round 1.

## Scope pass

| Check | Result |
|---|---|
| Files against tasks | All 16 files map to tasks 10 to 25, plus finish task 8. No file is outside the plans. |
| Unrequested text | H2 (three sentences). |
| Expected size | Below twice the expected size; no flag. Expected: about 936 for email-hub (`derived`: task 10's 635 + 210, tasks 11 to 25's own sizes summing to 87, and finish task 8's 4). Actual: 970 (`observed`, `git diff --numstat`: 304 + 666), which is 1.04×. If skill Markdown counted as "docs", the counted size would be 0. Either way there is no flag. |
| Constraint pass | Each fix was checked against both plans' Watch lines, Out of scope and Acceptance. L8 avoids the `(blocks)` wording that finish task 7 forbids. `PORTED-FROM-TAXI.md:22` is out of scope (plan 1). `preflight-check.md` Step 2 stays on line 13. |

## Numbers pass (PR body)

| Claim | Provenance | Result |
|---|---|---|
| 16 files, 304 insertions, 666 deletions | `observed`, `git diff --shortstat origin/main..HEAD` | holds |
| seven `piv-*` skills, six commands, rules, ledger, `CLAUDE.md` | `observed`, file list | holds (7 + 6 + 3 = 16) |
| pytest 9380/0/130, vitest 780/0 at `98bec5ba` | `observed`, record-gate | holds, reproduced (table below) |
| 263-line round-2 plan | `observed`, `wc -l` | holds |
| "no requirement lost" | `observed` count, incomplete | M1 |
| "Round 1 lost 'Closes: R6, and … R7'" | `observed` | L9: only the R7 part was lost |
| five calls broken in `test_column_width_budget.py` | `observed` (compare :127: lines 198, 202, 203, 208, 209) | holds |
| "about 20 sections" in the old template | `derived` | holds roughly: 18 `##` sections in the old template body |
| taxi #343 is the same change | `observed`, `gh pr view 343` | holds (OPEN, same branch name) |
| cash-ride rewrite "against the PRD" | `observed` | holds: `docs/epics/sakta-cab-compliance.prd.md:34`, "No deleting or correcting" |

## Validation

| Check | Result |
|---|---|
| `record-gate.sh` (`make check-full`, Node 22) at `98bec5ba` | exit 0, `short_gate` false, tree clean before and after; pytest 9380 passed, 0 failed, 130 skipped; vitest 780 passed, 0 failed; window 2026-12-18T09:40:13Z to 09:42:32Z; log `.claude/state/gate/20261218T094013Z-98bec5ba.log` |
| CI gate jobs (Backend, Frontend) | pass |
| CodeQL (analyze + gate), Semgrep SAST, migrations, integration, E2E, SDK drift, commit lint | pass |
| Container image scan (Trivy) | **fail** (H1) |
| Ready for review | fail, a result of H1 |
| Code-scanning alerts on `refs/pull/537/merge` | 0 open, queried after Semgrep and CodeQL finished |

Guarantees pass and fix-mechanism pass were skipped: this is round 1, there is no earlier `pr-537-review*.md`, and the live `origin/main` tip `d9e83d7c` equals `baseRefOid`.

## What's good

- The template takes each fact once and gives one block per file. The Coverage table that ties every guard to an AC and a test is a real improvement over 18 sections that repeated the same facts.
- The repo lessons survived and were re-checked against the tree:
  - `TimestampMixin` is at `app/shared/models.py:31`;
  - `AGENT_REGRESSION_TOLERANCE` is `0.03`;
  - `tree_bridge_enabled` defaults to False;
  - squawk really is advisory (`ci.yml:280-287`);
  - all 14 Makefile targets named exist.

  The old skill's stale `Makefile:NNN` line numbers were replaced with target names (D8).
- Old plans keep working: every reader names both formats.
- The trial method was sound: separate planner and comparer agents, and the comparer was not given the verdict. The known limits are reported, not hidden.

## Recommendation

Request changes. Fix H1 on `main` (Trivy ignore entries or an image bump), then re-run CI. Remove the three H2 sentences, or the owner records them as decided. Restate the trial result per M1. The Lows are optional. Then a human reviews and merges.
