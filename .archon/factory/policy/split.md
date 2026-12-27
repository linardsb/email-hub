# Split

How an item that is more than one change is cut. `engineering.md` beside this file applies too.

- **No piece starts until Linards approves the cut.** On a split's first run, every member waits on that ruling: start none, and leave one ask with the proposed cut, each piece with what it delivers and what it waits on. This replaces the pack's rule that members start at once.
- When Linards approves, the split runs again with the answer and starts the members, each naming in `depends_on` what must land first. A cut Linards changed is built as changed.
- Pieces are not filed as issues (`member_issues` is `off`, and `engineering.md` forbids new issues).
- Each piece is its own pull request to `main` and lands there by itself, one after another. There is no shared landing branch: CI runs only on pull requests to `main` (`.github/workflows/ci.yml`).
