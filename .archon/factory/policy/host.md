# Host

How to read GitHub for a change in this repo. `engineering.md` beside this file applies here too.

- **Do not take the pull request out of draft.** CI runs in full on drafts, and only its `ready` job ("Ready for review" in `.github/workflows/ci.yml`) takes a pull request out of draft, once every gate is green on that head. This replaces the pack's instruction to do it first. Do not put one back in draft either.
- Every check starts by itself on a push. Start none by hand, and never start a deploy or another `workflow_dispatch` workflow.
- The required checks are the ones branch protection on `main` lists. Semgrep is advisory: report what it finds, but it does not block.
- "Ready for review" goes red when another gate is red. Report the gate that failed, not this one. When it is red alone, its log says why; a missing token is a question for Linards, not work for the builder.
- Never merge from this stage. A change that `land.md` allows lands without asking Linards; every other merge needs Linards's recorded land answer for that change.
- This repo is public: no secrets, personal data or private paths in anything you post. No AI attribution.
