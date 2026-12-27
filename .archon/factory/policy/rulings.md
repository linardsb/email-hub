# Rulings

Questions Linards has already answered. Read this before asking. One entry per ruling: the question, the answer, and the document it rests on.

- **Who may merge?** Only the land stage. A change that `land.md` allows lands without asking Linards; every other merge needs Linards's recorded land answer for that change. (`engineering.md`, Merging)
- **Which changes may land without asking?** Those `land.md` allows: targeting `main`, checks green, a head the factory's checks read, out of draft, no protected path, and clearly one kind (docs only, tests only, small fix, dependency bump). Anything else asks. (`land.md`; Linards, 27 Dec 2026)
- **A land stage stopped only because GitHub refused the merge with HTTP 405 (branch behind `main`): what is the answer?** `send-back`, with "Merge `main` into this branch and change nothing else." (`attend.md`; Linards, 24 Dec 2026)
- **May the backlog drain order issues by itself?** No. It asks Linards before it orders anything. (`drain.md`; Linards, 27 Dec 2026)
- **May the factory take a pull request out of draft?** No. Only CI's `ready` job does. (`host.md`)
- **May a change edit the CI workflows, the Claude hooks or their settings?** No. (`engineering.md`, Never)
- **Must stages use the repo's PIV skills?** Yes: R-PIV for bugs, PIV for features and tickets, with the steps the factory owns skipped. (`engineering.md`, PIV loop; Linards, 21 Dec 2026)
- **May a cms lockfile update refresh `.secrets.baseline`?** Yes, but only its `cms/pnpm-lock.yaml` section, for the lockfile's package checksums. The rest of the file stays under the "Never" rule. (Linards, 27 Dec 2026, on #624)
