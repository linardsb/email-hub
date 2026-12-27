# Direction

What an item is judged against. The documents below hold the content; this file only says which to read.

- What the product is and who it is for: `docs/email-hub-overview.md`, then `docs/feature-scope.md`.
- What is being worked on now: the converter fidelity epic, issue #439, with its execution order and the conventions every ticket carries.
- Known open gaps: `.agents/deferred-items.json`, read as `.claude/rules/deferred-items.md` says.
- Active plans: `.agents/plans/`.
- `PRD.md` is background. Where it disagrees with `CLAUDE.md` or an open issue, they win.

An item is ready when its issue says why, what changes, and how to tell it is done. Ask, do not build, when:

- it carries the `blocked` label, or #439 lists it as needing user input that is not there;
- something it depends on has not landed;
- it has more than one reasonable reading;
- it overlaps an open deferred item or an active plan.
- it is more than one change: say how you would cut it. No piece is ordered until Linards approves the cut (`engineering.md`, "What a stage finds"; `split.md`).

For the product check only: when it notices a bug that was there before the change, it follows the section "What a stage finds" in `engineering.md` beside this file.
