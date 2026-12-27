# Review

What a review is held to. `engineering.md` beside this file applies too: its "What a stage finds" decides what an older bug counts as in the first round.

- Follow `piv-review-changes`, with the steps `engineering.md` says the factory owns skipped.
- Review against `origin/main...HEAD`. (`conventions.md`, `## review`)
- Weight load-bearing code: email HTML shape (table-only, no `<p>` or `<h*>`), `TemplateAssembler` as the single HTML writer, per-agent sanitization, auth and BOLA checks, migrations, and converter A3 changes on cases the item does not target. (`conventions.md`, `## review`)
- A figure in the pull request's description carries its `observed`, `derived` or `expected` tag. (`CLAUDE.md`, Ground rules, "Claims")
