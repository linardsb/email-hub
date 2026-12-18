**Verdict: REQUEST CHANGES.** This is posted as a comment because the PR is self-authored and GitHub blocks a formal review from the author. Only H1, the red required Trivy check, blocks, and its fix belongs on `main`, not in this PR. The fourth commit, read here for the first time, does what round 2 asked, but two of its fixes leave a gap each (M1, M2). This is the last review round.

# PR #537 review, round 3: chore(skills): cap plans at 300 lines with a shorter template

**Head** `567f74142f5ad8b8a4f35edc33dbae0f24ec5f6c` · **Base** `main` @ `d9e83d7c75b0cea4211dcc5de43b61dedde261e7` · round 3

**Scope:** the fourth commit `567f7414` ("docs(skills): PR 537 review round 2, list loop defaults"), which no review had
read, with the whole diff `origin/main...HEAD` for context.
**Plans:** taxi `.claude/plans/plan-cap-300-lines.md` (email-hub tasks 10 to 25) and `.claude/plans/plan-cap-300-finish.md`
(email-hub tasks 8, 12, 14, 16, 18, 20, with the review fixes tagged).
**Reports:** taxi `.claude/reports/plan-cap-300-lines-report.md`, `plan-cap-300-finish-report.md`; this repo
`.claude/reports/pr-537-review-fixes.md` and `pr-537-review-fixes-round-2.md`.
**Deep pass:** the `code-reviewer` agent, dispatched before any draft existed on disk, briefed with file paths, the
commit range, this repo's `CLAUDE.md` and `.claude/rules/`. It had no shell. Every finding below was re-checked
against the worktree at `567f7414`, with the evidence quoted.

## Summary

The fourth commit's hunks all map to review-fix lines tagged in the finish plan, and the five closing greps in the
round-2 fix report re-run to their stated values. `(blocks)` now means the same thing in all three places that use it.
The "Watch wins" removal restores the base text of `piv-implement`. The gate is green at the head (`observed`, table
below). All CI jobs pass except Trivy and the `Ready for review` job that depends on it.

What is still wrong:
- **H1, carried over**: `Container image scan (Trivy)` is red on the same 5 HIGH CVEs in `gosu`.
- **M1**: `piv-commit` now writes the "line as planned" entry into the implementation report, which is often left
  untracked, so the entry may never reach the branch the reviewer checks out, and the scope flag now depends on it.
- **M2**: the planning skill says only Acceptance and Expected size go under Deviations after a change, while
  `piv-commit` and the scope pass assume every task edit does. A task edit with no quoted line is judged against the
  edited text, which is the gap round-2 M2 named.
- **Lows**: a phrase split across a line break, no fixed slot for the ticket's reading in the Q2 line, an unrecorded
  narrowing of what blocks the loop, and two wording slips in the fix report and PR body.

Counts: 0 Critical · 1 High (carried over) · 2 Medium · 5 Low.

## Issues

### High

**H1 (round 1, still open). Required check `Container image scan (Trivy)` failed.** Location: `.github/workflows/ci.yml:177`
(`trivyignores: .trivyignore`) and `.trivyignore`.
- **Re-observed** in run 50276344956 (`pull_request`, head `567f7414`): `Total: 5 (HIGH: 5, CRITICAL: 0)` in
  `usr/local/bin/gosu (gobinary)`, `stdlib` `v1.24.6`, fixed in `1.26.12, 1.27.5`: CVE-2026-97044, -97047, -97048,
  -97049, -97053. `Ready for review` fails because of it.
- **Cause, for the fix on `main`**: none of the five CVEs is in `.trivyignore` (`grep -nE '97044|97047|97048|97049|97053'
  .trivyignore` prints nothing), so the expiry of other entries is moot for them. The `expires:` tags sit after `#`;
  lines 15-34 carry 2026-08-31, lines 35-45 carry 2026-12-31 and 2027-03-31. Ignoring the five means adding five new
  entries, not renewing dates.
- **Not caused by this PR**: it is Markdown only, and the same job fails on Dependabot runs 50269068734
  (`dependabot/npm_and_yarn/cms/react-d5ca84e7a1`) and 50269436770 (`dependabot/uv/backend-minor-patch-7f6c64de7b`).
- **Fix:** on its own branch and PR from `main`, never inside #537. Then re-run this PR's CI.

### Medium

**M1. The "line as planned" entry is written into a report that is often not on the branch, so the scope flag
cannot rely on it.** Location: `.claude/skills/piv-commit/SKILL.md:24-27` and `:33-36`;
`.claude/skills/piv-review-pr/SKILL.md:96-97`.
- The fourth commit's text, `piv-commit:35-36`: "and so does each edit to a task's text: add that Deviations entry
  here, quoting the line as planned. An old-format plan is edited under its own headings. Staged here, not later: a
  stale plan on `main` misleads the next ticket." "Staged here" names only the plan. Step 1, `:24-27`: "Any other file
  outside the plan's Tasks section (…), or from parallel work: leave it unstaged and name it in the output."
- **Untracked report** (the usual case): `record-gate.sh:91-93` says reports "are often left untracked until a
  follow-up PR", and `:60-61` that "the loop writes them and ships them later". The quote is then not on the branch,
  and a review run from a checkout of the PR (Phase 1) has nothing to judge against.
- **Report in a WIP commit**: `piv-implement:141-142` lets this branch's report into a `chore(wip):` commit.
  `piv-commit` step 1 folds it with `git reset --soft`, which leaves the report staged. The Deviations entry step 2
  adds afterwards is a tracked, unstaged edit unless it is staged again; `record-gate.sh:91-94` counts it ("Tracked
  edits there still count"), and `piv-create-pr` (`SKILL.md:81-84`) stops on a dirty record.
- **Pre-existing versus new**: Phase 2 already read Deviations from a report that is often untracked, so the
  off-branch gap predates this PR. What the fourth commit adds is that the High scope flag now depends on that report.
- **Fix:** in the scope pass (`piv-review-pr:96-97`, finish task 16), add: "With no Deviations quote, compare the task
  with the plan as first committed on the branch." That needs no report on the branch and also covers M2's unquoted
  edit. Staging the report in `piv-commit` would also work, but it reverses the ship-later convention in
  `record-gate.sh:60-61`, so it is the owner's call, not a review fix. Constraint pass: no Watch line in either plan
  forbids the sentence; lines-plan task 4's Watch is not touched.

**M2. Two skills disagree on which plan edits go under Deviations, so the scope flag can still be judged against the
rewritten task.** Locations: `.claude/skills/piv-review-pr/SKILL.md:96-97` and
`.claude/skills/piv-plan-implementation/SKILL.md:171-173`.
- Scope pass, `:96-97`: "A task edited after planning is judged against its line as planned, quoted in the report's
  Deviations."
- Planning skill, `:171-173`: "After approval, a change **edits the plan text in place** … Once implementation starts,
  Acceptance and Expected size stay as approved: a change to either goes under the report's Deviations." A task's
  Change line edited during the build needs no Deviations entry under this rule.
- `piv-commit:28-29` writes the quote only "if this branch's plan has a report there", and only for divergences the
  report lists. An edit made elsewhere, or one the report does not list, carries no quote.
- **What the fix newly permits**: a reviewer who finds no quote reads that as "not edited" and judges the task as it
  now reads. Three skills also use three boundaries for the same rule: "after planning" (scope pass), "after approval"
  and "once implementation starts" (planning skill).
- The plan as first committed is a primary source that does not depend on the author: `piv-implement:15-17` puts the
  plan commit on the branch before the build.
- **Fix:** at `piv-plan-implementation:172-173`, say that a task edit after implementation starts also goes under the
  report's Deviations, quoting the line as planned (finish task 8, which already carries the #343 M2 fix to this
  sentence). M1's scope-pass sentence covers the edits that still carry no quote. Constraint pass: no Watch line in
  either plan forbids either edit.

### Low

- **L1. "provider seam" is split across a line break in the loop's STOP line.**
  `.claude/skills/piv-run-full-loop/SKILL.md:31-32`: line 31 ends "(a provider" and line 32 starts "seam that neither".
  `grep -c 'provider seam' .claude/skills/piv-run-full-loop/SKILL.md` -> 0. Finish task 11's review-fix line says "The
  STOP line says 'provider seam'", but no Check covers it. Tasks 13 and 14 rewrapped a line for the same reason.
  **Fix:** rewrap so the phrase sits on one line and add the grep to task 12's Check.
- **L2. The Final Summary can mark only the departures the planner labelled, and the template has no label for them.**
  `.claude/skills/piv-run-full-loop/SKILL.md:77-78`: "mark each Default that does less than, or other than, a line of
  the ticket". Section 1 (`piv-plan-implementation:21-24`) makes a departure "an Open question with the ticket's reading
  as an option", but the template's Q2 line (`:133`) is "<any other question> Default: <…>", with no slot for that
  reading. The #434 trial plan wrote "Ticket reading: … Default: …" (`email-hub-434-plan.md:247-251`) by its own
  choice. A narrowing raised as no question cannot be marked at all; round-2 L1 counted six such lines in that trial.
  **Fix:** give the Q2 line a fixed "Ticket reading: <…>" slot, so the loop marks each question whose Default differs.
- **L3. The narrowing of `(blocks)` to a provider seam is consistent but not recorded as a change in behaviour.**
  `piv-plan-implementation:130-132`, `:245-246` and `piv-run-full-loop:31-32` agree. Before the fourth commit the line
  was "only a seam that neither the ticket names nor the code has", which also covered a new internal interface, table
  or queue. The #434 trial plan's `Q1 (blocks)` (more than 4 groups once gutters are kept, `email-hub-434-plan.md:247`)
  is not a provider seam, so under the new wording it would not stop the loop. The change is a tagged review fix
  (finish task 8, review #343 round 2 M3) and is listed as untried in the PR body. **Fix:** one line in the finish
  report's Deviations naming what no longer blocks.
- **L4. The fix report says "(same text)" for a port whose wording differs on purpose.**
  `.claude/reports/pr-537-review-fixes-round-2.md:17`: "From taxi #343 round 2 (same text): … M3 `(blocks)` names a
  provider seam". Email-hub's Q1 says "an external service, or the client interface to one"; finish task 8 asks for
  "email-hub's own wording". **Fix:** "(same fixes; email-hub's own wording for M3)".
- **L5. The PR body credits round-2 M3 to the fourth commit.** PR body § Notes: "Review round 2 (…): M1 to M3 fixed in
  the fourth commit". M3 was fixed in the PR body itself; the fourth commit holds M1, M2 and the two taxi ports.
  **Fix:** "M1 and M2 fixed in the fourth commit, M3 in this body".

## Earlier findings: status

| Finding | Status | Evidence |
|---|---|---|
| H1 Trivy | **open** | re-observed red at `567f7414`, same 5 CVEs |
| Round 2 M1 loop Defaults | closed | `piv-run-full-loop:77-78`; `grep -c 'Default the build followed'` -> 1. Gap left: L2 |
| Round 2 M2 line as planned | closed as asked | `piv-review-pr:96-97`, `piv-commit:35`; greps -> 1 each. Gaps left: M1, M2 |
| Round 2 M3 trial claim | closed | PR body § Summary: "The wording before the review fixes was tried on a fresh real ticket, CE-16 (#434)"; § Validation names the later changes as untried |
| Round 2 L1 "six" unstated condition | open | PR body § Validation unchanged |
| Round 2 L2 "ten Lows reported, not fixed" | open | PR body § Notes unchanged |
| Round 2 L3 to L6 | open | reported, not fixed, per the owner's brief |
| Round 1 L1 to L8, L10 | open, as recorded in round 2 | not re-raised |
| taxi #343 round 2 H2 "Watch wins" (ported) | closed | `grep -c 'Watch line forbids' piv-implement/SKILL.md` -> 0; `piv-implement:57` is the base text again (`d9e83d7c:.claude/skills/piv-implement/SKILL.md:56`) |
| taxi #343 round 2 M3 provider seam (ported) | closed | `grep -c 'provider seam' piv-plan-implementation/SKILL.md` -> 2. Gaps left: L1, L3 |

## Fix-mechanism pass (round 3)

Round 2 raised one High, H1, and the round-2 fix report does not claim it closed, so no round-2 Critical or High was
closed by a fix. I ran the pass anyway on every fix in the fourth commit, because each changes what a later skill does:
- **"Watch wins" removed** (taxi #343 round 2 H2): it was added in `2e0e7004` and removed in `567f7414`
  (`git log -S"Watch line forbids"`), so the file is back to base. Nothing new is permitted. The rule survives where it
  was asked for: `piv-plan-implementation:240` ("**Watch is binding**") and the constraint pass,
  `piv-review-pr:110` ("each task's Watch line, which is where the template puts constraints and which is binding").
- **Final Summary lists Defaults** (round 2 M1): it does not stop the loop, as lines-plan D4 and finish task 7's Watch
  require. It permits an unlabelled departure to pass unmarked (L2).
- **Line as planned** (round 2 M2): permits the quote to stay off the branch (M1) and an unquoted edit to pass (M2).
- **Provider seam** (taxi #343 round 2 M3): permits a missing internal seam to be built from its Default (L3).
- **Fix report check**: every fixed item has a grep and its output, except round-2 M3, which is a PR-body change; I
  closed it from the live body. Re-run at `567f7414` from `.claude/skills/`: `Default the build followed` 1,
  `line as planned` 1, `quoting the line as planned` 1, `Watch line forbids` 0, `provider seam` 2. All match. The
  report's two Dependabot run ids both show `Container image scan (Trivy) failure`.

## Scope pass

| Check | Result |
|---|---|
| Fourth-commit hunks against tagged plan lines | every hunk maps: `piv-run-full-loop` STOP line and Final Summary to task 12 (review #343 round 2 H1, #537 round 2 M1, M3 wording); `piv-commit:35` to task 18 (#537 round 2 M2); `piv-review-pr:96-97` to task 16; `piv-plan-implementation` Q1 and Report to task 8 (#343 round 2 M3); `piv-implement:57` to task 20 (#343 round 2 H2); the round-2 review and fix report are review artefacts. No code no task asked for |
| Expected size | about 936 for email-hub (`derived` in rounds 1 and 2). Counted: 974 (`observed`: `git diff --stat origin/main...HEAD` gives 709 + 665 = 1,374, minus 134 + 209 + 33 + 24 = 400 for the two reviews and two fix reports). 1.04×, under 2×. No flag. Tagged review fixes are inside the 974, so the real figure is lower |
| Constraint pass | `grep -in "do not modify\|do not edit\|read-only\|no changes to\|frozen\|must not\|leave alone\|never add\|do not write"` over both plans hits lines-plan `:84` (task 4 Watch) and finish `:91` (task 7 Watch). M1's fix adds one sentence to the scope pass and M2's fix adds one clause to a sentence; neither adds a task, changes Acceptance or Expected size, or writes `(blocks)` into the section 1 rule. L2's fix touches only the Q2 line |

## Numbers pass (PR body at `567f7414`)

| Claim | Provenance | Result |
|---|---|---|
| 20 files, 709 insertions, 665 deletions | `observed`, `git diff --stat` | holds |
| 7 skills + 6 commands + rules + ledger + `CLAUDE.md` + 2 reviews + 2 fix reports | `observed`, file list | holds (7 + 6 + 1 + 1 + 1 + 2 + 2 = 20) |
| pytest 9380/0/130, vitest 780/0 at `567f7414`, window 10:22:40Z to 10:24:47Z | `observed`, record-gate | holds: log `20261218T102240Z-567f7414.log` exists, and my re-run gives the same counts |
| Round 1: 296 lines, 1 lost / 6 weakened / 4 changed | `observed` | holds (`wc -l plan-cap-round1/email-hub-434-plan-r1.md` -> 296; `email-hub-434-compare-r1.md:13-15`) |
| Round 2: 263 lines, 0 / 8 / 2 | `observed` | holds (`wc -l plan-cap-finish/email-hub-434-plan.md` -> 263) |
| "six ticket lines are still narrowed without a question" | `derived`, condition unstated | round-2 L1, open |
| "M1 to M3 fixed in the fourth commit" | — | L5 |
| "the ten Lows are reported, not fixed" | — | round-2 L2, open |
| H1: 5 HIGH in `gosu` | `observed` | holds, re-observed in run 50276344956 |

## Validation

| Check | Result |
|---|---|
| `PATH=/opt/homebrew/opt/node@22/bin:$PATH .claude/skills/piv-create-pr/scripts/record-gate.sh` (`make check-full`) at `567f7414` | exit 0, `short_gate` false, `dirty`/`dirty_after` false, `make_errors` empty. pytest 9380 passed, 0 failed, 130 skipped; vitest 780 passed, 0 failed. Window 2026-12-18T11:03:58Z to 11:06:08Z; log `.claude/state/gate/20261218T110358Z-567f7414.log`. The script restored the two `skill-versions.yaml` date lines itself; the tree was clean afterwards |
| CI gate jobs: Backend, Frontend | pass (run 50276344956) |
| CodeQL (analyze + gate), Semgrep SAST and OSS, both migration jobs, integration, E2E smoke, SDK drift, commit lint | pass |
| Container image scan (Trivy) | **fail** (H1) |
| Ready for review | fail, because of H1 |
| Code-scanning alerts on `refs/pull/537/merge` | 0 open (`gh api …/code-scanning/alerts?ref=refs/pull/537/merge&state=open` returns 0 alerts) |

**Guarantees pass: skipped.** The live `origin/main` tip `d9e83d7c` (after `git fetch origin`) equals round 2's
recorded `**Base** main @ d9e83d7c`, so the base has not moved. `mergeStateStatus` is `BLOCKED` (the Trivy check), not
`BEHIND`.

## What's good

- Every hunk of the fourth commit was tagged in the finish plan before it was made, and every grep in the fix report
  re-runs to its stated count.
- The provider-seam wording is adapted to email-hub ("an external service, or the client interface to one") rather
  than copied from taxi's `packages/shared` path, as finish task 8 asks.
- The Final Summary fix keeps D4's no-stop behaviour and still shows each Default to the owner.
- The "Watch wins" port is a removal that returns the file to base, which is what this PR's own rule asks for text no
  task requested.
- The PR body now says plainly which wording was tried and which changes came after the trial.

## Recommendation

Request changes:
1. Clear H1 on `main` in its own PR, then re-run this PR's CI.
2. Fix M1 (one sentence in the scope pass) and M2 (one clause in `piv-plan-implementation` §6), each tagged in the
   finish plan first. Staging the report instead is the owner's call (M1).
3. The Lows are optional and reported only.

Then a human reviews and merges.
