# Rulings

Questions Linards has already answered. Read this before asking. One entry per ruling: the question, the answer, and the document it rests on.

- **Who may merge?** Only Linards decides a merge. The factory's land stage may merge after Linards's recorded land answer for that change. (`engineering.md`, Merging)
- **May the factory take a pull request out of draft?** No. Only CI's `ready` job does. (`host.md`)
- **May a change edit the CI workflows, the Claude hooks or their settings?** No. (`engineering.md`, Never)
- **Must stages use the repo's PIV skills?** Yes: R-PIV for bugs, PIV for features and tickets, with the steps the factory owns skipped. (`engineering.md`, PIV loop; Linards, 21 Dec 2026)
- **May a cms lockfile update refresh `.secrets.baseline`?** Yes, but only its `cms/pnpm-lock.yaml` section, for the lockfile's package checksums. The rest of the file stays under the "Never" rule. (Linards, 27 Dec 2026, on #624)
