# PR #537 review fixes, round 1

**Review**: `.claude/code-reviews/pr-537-review.md` (0 Critical, 2 High, 1 Medium, 10 Low) · **Also applied here**:
taxi PR #343's M1 to M5, which name the same skill text in this repo. The plans live in taxi; each fix is tagged in
taxi's `.claude/plans/plan-cap-300-finish.md` (tasks 8, 12, 14, 16, 18, 20) before it was made. Closing commands ran
at 2026-12-18T09:59:46Z on the fixed tree, from the worktree root, against `.claude/skills/`.

## Fixed
- **H2** removal, as `piv-fix-review-findings` step 2 says for text no task asked for: "add no test the table does
  not list" and "Take expected values from the table" in `piv-implement`, and the "task points at another file" rule
  in `piv-review-pr`. `grep -c 'add no test\|Take expected values' piv-implement/SKILL.md` -> 0;
  `grep -c 'points at another file' piv-review-pr/SKILL.md` -> 0. The branch-segment report matcher stays: it was
  already in this skill at `d9e83d7c`.
- **M1** the PR body now gives the comparers' counts for both rounds (round 1: 1 lost, 6 weakened, 4 changed;
  round 2: 0 lost, 8 weakened, 2 changed), says each round is one run, and no longer credits the change between
  rounds to the second commit. Its R6/R7 quote is cut to "the column-width part of R7" (L9).
- From #343: **M1** one meaning for `(blocks)` (`grep -c 'mark no other question so'
  piv-plan-implementation/SKILL.md` -> 1; `grep -c 'a Default does not answer it' piv-run-full-loop/SKILL.md` -> 1),
  **not tried on a ticket**; **M2** Acceptance and Expected size stay as approved once implementation starts
  (`grep -c 'stay as approved' piv-plan-implementation/SKILL.md` -> 1); **M3** `grep -c 'no task asked for'
  piv-fix-review-findings/SKILL.md` -> 1 (was 0); **M4** `grep -c 'leave alone' piv-review-pr/SKILL.md` -> 1;
  **M5** `grep -c 'with the line as planned' piv-commit/SKILL.md` -> 1.

## Not fixed
- **H1** the required `Container image scan (Trivy)` check: 5 HIGH findings in `gosu` (Go stdlib) inside the
  `pgvector:pg16` base image, not in `.trivyignore`. A Markdown-only PR cannot cause it; the fix is on `main`
  (a dated `.trivyignore` entry or an image bump) and suppressing HIGH CVEs is the owner's call. No tracker issue was
  opened: the brief asks for red checks to be reported. The PR stays a draft until it clears.
- **Lows** L1 to L10, reported per the owner's brief and not appended to any epic ticket. L9 was fixed in passing
  with M1; L10 is the same fault as #343 M2 and is fixed in taxi's plan.

## Validation
The gate at the fixed head and CI are in the PR body after the push.
