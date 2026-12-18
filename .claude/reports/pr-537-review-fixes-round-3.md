# PR #537 review fixes, round 3

**Review**: `.claude/code-reviews/pr-537-review-round-3.md` (0 Critical, 1 High carried over, 2 Medium, 5 Low).
Round 3 is the last review round: **no review has read these fixes**. Each is tagged in taxi's
`.claude/plans/plan-cap-300-finish.md` (tasks 8 and 16) before it was made. Closing commands ran at
2026-12-18T11:15:43Z on the fixed tree, from the worktree root, against `.claude/skills/`.

## Fixed
- **M1** with no Deviations quote, the scope pass judges a task against the plan as first committed on the branch,
  so an entry `piv-commit` wrote into an untracked report is no longer the only record. This takes the review's
  recommended fix; staging the report in `piv-commit`, the owner's call, was not done.
  `grep -c 'plan as first committed' piv-review-pr/SKILL.md` -> 1; `grep -c 'line as planned'` -> 1.
- **M2** `piv-plan-implementation` now says an edit to a task's text after implementation starts goes under the
  report's Deviations, quoting the line as planned, which is what `piv-commit` and `piv-review-pr` assume.
  `grep -c "so does an edit to a task's text" piv-plan-implementation/SKILL.md` -> 1; `grep -c 'stay as approved'` -> 1.
- From taxi #343 round 3: **M1** the report matcher takes the branch from `gh pr view {N}` in the same command,
  because nothing sets `BRANCH`. With `BRANCH` unset in a fresh shell, the old glob listed 9 entries, every report;
  the new command lists none, which is correct here because this PR's reports are in taxi, and the skill falls back
  to the paths in the PR body. `grep -c 'BRANCH' piv-review-pr/SKILL.md` -> 0;
  `grep -c 'split("/") | last'` -> 1; `grep -c 'last segment'` -> 1.

## Not fixed
- **H1** Trivy, unchanged: 5 HIGH findings in the Go stdlib inside `gosu` in the `pgvector:pg16` base image. The fix
  belongs on `main` as its own branch and PR.
- **Lows** L1 to L5, reported per the owner's brief, as are round 2's L1 to L6 and round 1's open Lows.
