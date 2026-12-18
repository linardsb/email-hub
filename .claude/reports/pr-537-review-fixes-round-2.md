# PR #537 review fixes, round 2

**Review**: `.claude/code-reviews/pr-537-review-round-2.md` (0 Critical, 1 High carried over, 3 Medium, 6 Low).
Round 2 is the last review round: **no review has read these fixes**. Each is tagged in taxi's
`.claude/plans/plan-cap-300-finish.md` (tasks 8, 12, 16, 18, 20) before it was made. Closing commands ran at
2026-12-18T10:21:01Z on the fixed tree, from the worktree root, against `.claude/skills/`.

## Fixed
- **M1** the full loop's Final Summary lists every Open question with the Default the build followed and marks each
  that does less than, or other than, the ticket; it does not stop on them (taxi plan `plan-cap-300-lines.md` D4).
  `grep -c 'Default the build followed' piv-run-full-loop/SKILL.md` -> 1.
- **M2** the scope pass judges a task edited after planning against its line as planned, and `piv-commit` writes
  that Deviations entry itself. `grep -c 'line as planned' piv-review-pr/SKILL.md` -> 1;
  `grep -c 'quoting the line as planned' piv-commit/SKILL.md` -> 1.
- **M3** the PR body says the wording before the review fixes was tried, and names every later change to the planning
  skill as untried.
- From taxi #343 round 2 (same text): H2 "Watch wins" removed from `piv-implement`
  (`grep -c 'Watch line forbids' piv-implement/SKILL.md` -> 0); M3 `(blocks)` names a provider seam
  (`grep -c 'provider seam' piv-plan-implementation/SKILL.md` -> 2).

## Not fixed
- **H1** Trivy, unchanged: 5 HIGH findings in the Go stdlib inside `gosu` in the `pgvector:pg16` base image; the fix
  belongs on `main`. The same job fails on Dependabot runs 50269068734 and 50269436770.
- **Lows** L1 to L6, reported per the owner's brief.
