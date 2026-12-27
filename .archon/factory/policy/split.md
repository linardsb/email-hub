# Split

How an item that is more than one change is cut. `engineering.md` beside this file applies too: the factory orders no pieces by itself.

- An item that is more than one change stops and asks Linards. Propose the cut in the ask: each piece, what it delivers and what it waits on.
- Only once Linards approves the cut are the pieces built. Pieces are not filed as issues (`member_issues` is `off`, and `engineering.md` forbids new issues).
- Each piece is its own pull request to `main` and lands there by itself, one after another. There is no shared landing branch: CI runs only on pull requests to `main` (`.github/workflows/ci.yml`).
