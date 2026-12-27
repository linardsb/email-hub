# Tests

What tests are held to. `engineering.md` beside this file applies too, with its "Never" list.

- Follow `piv-validate`, and `.claude/rules/testing.md` for markers, fixtures and factories.
- A bug fix (R-PIV) carries a regression test that fails before the fix. (`engineering.md`, "PIV loop" and "What a stage finds")
- Proof runs on real fixtures: golden templates, component seeds, `data/debug` cases. Never synthetic email HTML. (`CLAUDE.md`, Working principles)
