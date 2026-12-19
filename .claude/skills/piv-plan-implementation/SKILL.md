---
name: piv-plan-implementation
description: Writes a short implementation plan (300 lines at most) for one ticket, with one task block per file, one tests table and an expected change size. Accepts a GitHub issue (#N or URL, fetched via the gh CLI) or a free-form feature request. Use when you have a ticket or feature and need a plan before writing any code.
argument-hint: "[GitHub issue #N/URL, or a free-form feature description]"
---

# Plan one ticket

**Input**: $ARGUMENTS

Write a plan a person can read in one sitting and an agent can build from. Goal: the fewest lines of code and tests
that meet the ticket, with every test able to fail. Write no code in this phase.

## 1. Resolve the input

- **An issue** (`#N` or an issue URL): `gh issue view <N> --comments`, then follow its links to the epic issue and the
  epic's architecture doc (under `docs/` or `.agents/plans/`). Never plan from the bare number.
- **A free-form description**: plan from it. Ask only what the code and the docs cannot answer.
- **Inherit, don't re-decide**: the epic's architecture doc is already decided (stack, data model, seams, security
  boundaries). If the ticket must break one of its decisions, say so under Open questions.
  The ticket's words bind the same way: where the plan does less than, or other than, a line of the ticket (a narrower
  rule, a filter, another file or layer), that is an Open question with the ticket's reading as an option, never a
  Decision. A question the ticket already asks is carried with its default and with what the ticket says happens
  otherwise.

## 2. Research

- **Locate** with the `Explore` agent (several in parallel, one per area): where X lives, what calls it, which tests
  cover it. Ask for `file:line` entries with one line each, never file contents.
- Open every `file:line` the plan cites yourself, on the base the work starts from (normally `git fetch`, then
  `git show origin/main:<path>`), and fix any that moved. Take a call's parameter names and paths from that code.
- External behaviour: the installed version's official docs, or a test that was run. No blogs, no trends.
- Look for code to reuse or delete before planning new code. Email HTML for tests and examples comes from the golden
  templates, the component seeds or `data/debug`, never written by hand.
- **Grep the deferred-items ledger** (mandatory, `.claude/rules/deferred-items.md`): match each entry in
  `.agents/deferred-items.json` by `phase` against this ticket, and by `code_refs` against every file in Tasks, once
  that list exists. Run `grep -nF '<path/to/file.py>' .agents/deferred-items.json` once per file, and read the titles
  for the same subject. Each `status: deferred` match becomes a row in the plan's Deferred Items table. The ledger's
  line numbers go stale.
- Run through section 7 before writing: each lesson there is a mistake an earlier plan made.

## 3. Size it, then split or write

Hard cap: **300 lines, wrapped at 120 characters** (table rows up to 250). Most plans need 150 to 300; a small ticket
needs fewer, and no plan is padded. A ticket is one thin end-to-end change that one fresh session can build. Estimate
before writing: about 8 lines per file with a real edit, 4 per test file or one-line edit, 20 to 40 for a list of steps
a person performs, and 100 to 125 for the rest.

If the estimate or the draft passes the cap, **stop, write no plan**, and put a split proposal in the report. A draft
that is a few lines over may first lose its repeated facts, once. The proposal, itself 300 lines at most, holds:
- one short entry per ticket, in build order: what it delivers, its size in changed lines, its estimated plan lines
- a table that puts every requirement of the original ticket in exactly one ticket. The gate, the ticket's standing
  rules and its "must not change" lines go to every ticket they touch; a criterion only true at the end goes to the last
- the decisions and findings the plans will need, above all what must stay although it looks removable
- the open questions, as in the template

Each ticket is useful alone, none ships before its safety check, and each corrects the docs it makes false. Check the
proposal against the ticket with section 6's lines on requirements, filters, sources and other callers. Never meet the
cap by cutting a requirement or joining lines.

- **Each fact appears once**, except expected values in the Tests table. Cite code by `file:line`; do not copy it in.
- **Literal contracts stay in the task that builds them**: signatures, output strings, config keys, status codes. Long
  literal text (a prompt, a doc section) is written by its task straight into its file; the plan says what it must do.
- **Design decisions** take one line each, with the reason. Longer reasoning (options, rejected approaches) goes in the
  epic's architecture doc if there is one, and the line links to it.
- **No unrequested code**: no option, abstraction, fallback or defensive check that no acceptance line needs.

## 4. Template

Write to `.agents/plans/{kebab-case-descriptive-name}.md`. Leave out a section that would be empty, except the Deferred
Items table: without it the ledger reads as never checked.

```markdown
# <feature> (#<N>)

**Epic**: <link> · **Base**: <branch @ sha, and what must merge first> · **Builds on**: <plan paths>

## Goal
<The problem and the approach, 10 lines at most.>

## Out of scope
- <what a reader might assume is included, or existing behaviour to leave alone>

## Expected size
<About 80 lines across 3 files (`expected`): code 50, tests 30. Lines added plus removed; docs, plans, reports and
generated files not counted.>

## Decisions
- D1: <outcome and its reason in one line> (<link to the longer reasoning, if any>)

## Read first
- `app/{feature}/service.py:15-45`: <why; only what no task cites, and names assumed from unmerged work>

## Deferred Items Touching This Plan
<Write "none matched" under the header when empty. close: a task here retires the entry (Close step of
`.claude/skills/deferred-items/SKILL.md`); avoid: the plan steers clear of it; carry forward: accepted.>

| id | match (phase / code_ref) | decision (close / avoid / carry forward) | why |
|---|---|---|---|

## Tasks
<One block per changed file, in build order, never two for one file. A test file's block gives its size, Watch and
Check; its content is the Tests section. Generated files are named in the block of the task that generates them. A step
a person performs is numbered inside the task that needs it.>

### 1. `app/{feature}/service.py` (change, about 30 lines)
- **Change**: <what, with the literal contracts>
- **Copy**: `path/to/pattern.py:40-60`
- **Watch**: <a known trap or a file that must not change; or leave out>
- **Check**: `<command>` -> <expected result> (AC1)

## Tests
**Seams**: <each public boundary the tests call>
**Set-up**: <fixtures to reuse and what to stub, by `file:line`>

| # | Seam | Behaviour | Expected value | Source of the value |
|---|---|---|---|---|
| T1 | `POST /api/v1/<resource>` | a required field is missing | 422 | AC2 |

## Acceptance
- [ ] AC1: <measurable result, and the command, file or numbered manual steps that show it>
- [ ] `make check-full` is green <plus `make ci-fe` for `cms/`, and the eval gate for agents or judges>

## Coverage
| Task | Guard or behaviour, a few words | Needed by AC | Pinned by test or command |
|---|---|---|---|
| 2 | blank id is refused | AC3 | T4 |

## Open questions
- Q1 (blocks): <only a provider seam (an external service, or the client interface to one, that the code does not have
  yet) that the ticket does not name; a Default does not answer it, and `piv-run-full-loop` stops here> Default: <what
  the plan assumes>
- Q2: <any other question> Default: <what the plan assumes; the build follows it until the owner answers>
```

## 5. Tests rules

- Test only at a public boundary (a route, a service or converter entry point, a screen, a command), never a
  private helper. Use the fewest seams that cover the acceptance list.
- One table line per behaviour; cases that differ only in input share a line that names each input. No test code in
  the plan.
- The expected value is a literal, a worked example or a line of the spec, never worked out the way the code does it.
- **Every test fails if the code it guards is deleted.** If you cannot name the code whose deletion breaks it, drop the
  line. Drop tests of constants, types, mocks, or that a file contains some text, unless an AC names the value and no
  other check reads it. A "must not happen" rule with no code to delete becomes an acceptance line with a command.
- The tests are written from the plan, not from the finished code.

## 6. Before handing over

- `wc -l` is 300 or fewer, and no fact or check appears twice; an AC may point to a task's Check ("task 3 check").
- Every requirement and AC of the ticket has a place in the plan: go through the ticket line by line.
- No filter, entry check or default drops a case the ticket asks for, or lets in one it excludes. Try each one against
  the ticket's own examples and failure lines.
- A change to how one caller reads or measures something names every other caller that does the same, and says what
  happens there.
- Every input a task needs (a name, an id, a file, a licence) has a source: a cited line, an earlier task, or a numbered
  step that asks the person who has it.
- Every Check can pass. Where it reads existing behaviour, the expected result is `observed` on the base or stated as
  "the same as a run on the base"; where this task adds the behaviour, it is `expected`.
- Every task names an AC, and every AC has a task.
- The Coverage table has one row per guard or defensive check a task asks for (an input check, a caught error, a
  fallback), and one per behaviour a task or AC names (an order, which value wins, an output shape, an error path).
  Cells hold IDs, not restated text. A guard row needs both cells; a behaviour row needs the last. An empty "Needed by"
  cell removes the guard (section 3); an empty "Pinned by" cell adds a test line (section 5) or a manual step, which is
  the only option on a surface with no test runner. No handover with a required cell empty.
- The Deferred Items table is there, with one decision per row.
- Each task's check fails if any behaviour the task adds is removed.
- The plan's size equals the sum of its code and test tasks. `piv-review-pr` flags a change over twice that size, and
  code no task asked for.

After approval, a change **edits the plan text in place**; git holds the history. No amendments log, no appended update
sections. Once implementation starts, Acceptance and Expected size stay as approved: a change to either goes under the
report's Deviations, and so does an edit to a task's text, quoting the line as planned. The cap applies at handover; a
later edit may pass it.

## 7. Repo lessons

Instructions to you, the planner. Apply the ones the ticket touches; do not copy them into the plan.

**Facts**
- A fact about existing code is read out of the source, decorators included, and cited `file:line`, never from a
  comment, a sibling plan or memory. A status code comes from the route decorator's `status_code=`.
- A pattern the plan proposes is checked the same way against the config that lints it: `[tool.ruff.lint]` in
  `pyproject.toml` and strict mypy and pyright (`make types`); `cms/apps/web/eslint.config.mjs` and
  `.claude/rules/frontend.md` for the frontend (`setState` in an effect is forbidden).
- Every figure this plan states carries its provenance: `observed` (name the run), `derived` (show the arithmetic and
  its condition) or `expected`. A copied figure is derived again.
- A set that must match an enum is a checked mapping, not a prose list: a `dict[MyEnum, X]` with a test that
  `set(mapping) == set(MyEnum)`, or a `match` that ends in `assert_never()`.
- An ordering or timing question (who connects first, which response wins, what a late arrival overwrites) is answered
  with the worst case, not the typical one.

**Plan Inputs** (check each against the tree before relying on it)
- **Vertical slice**: a backend feature lives in `app/{feature}/` (`routes.py`, `service.py`, `repository.py`,
  `schemas.py`, `models.py`, `exceptions.py`, `tests/`; `app/approval/` is an example) and its router is registered in
  `app/main.py`. Layer rules: `.claude/rules/backend.md`.
- **Email HTML**: table layout only (CLAUDE.md, Ground rules). `sanitize_web_tags_for_email()` in
  `app/design_sync/sanitizers.py` strips `<p>` and `<h1>` to `<h6>`, so an assertion on them is wrong.
  `TemplateAssembler` is the only HTML writer in structured-output mode.
- **Settings and env vars**: nested Pydantic settings in `app/core/config/`, `__` delimiter. A new field has a task that
  regenerates `.env.example` (`make .env.example`), or `make check-env-drift` fails.
- **Feature flags**: a new flag has a task that registers it in `feature-flags.yaml` (name, owner, created, and
  `removal_date` or `permanent_reason`), or `make flag-audit` fails.
- **Agents and judges**: a change under `app/ai/agents/` or the judges adds the eval gate: `make eval-check`,
  `make eval-golden` or `make eval-calibration-gate`. The tolerance is 3pp per agent (`AGENT_REGRESSION_TOLERANCE`).
- **Converter**: a change under `app/design_sync/`, `email-templates/components/` or `data/debug/` names its target and
  non-target cases, its render path (default, or tree-bridge behind `DESIGN_SYNC__TREE_BRIDGE_ENABLED`, off by default)
  and the baselines it should move. Its tasks follow `.claude/skills/converter-fix/SKILL.md`.
- **Checks per task** do not rewrite files: `uv run ruff format --check <paths>`, `uv run ruff check --no-fix <paths>`,
  `uv run pytest <paths> -m "not integration"`. An integration test needs `uv run pytest -m integration <paths>`, or
  `make test-integration` when it uses the database: without its two env vars such a test skips, and a skip is not a
  pass. `make check-full` runs neither. `make lint` rewrites files and `make test` re-stamps `date:` in
  `app/ai/agents/*/skill-versions.yaml`. The frontend gate is `make ci-fe`, because `make check-fe` hides lint failures.

**Database**, for any ticket that creates or alters a table:
- a unique index over a nullable column: do duplicate NULLs matter? (`NULLS NOT DISTINCT`, or a partial index)
- a mutable row: does `updated_at` update? (inherit `TimestampMixin` from `app.shared.models`)
- one index per known hot read of this ticket's consumers; name the ticket that owns a deferred one
- a constraint-rejection test: SQLAlchemy raises `sqlalchemy.exc.IntegrityError`, with the driver error on `.orig`
- one additive alembic revision per schema change (`make db-revision m="..."`), never an edit to an applied one, no
  drops or renames, `upgrade` only: the development database is shared. Check this by reading: CI runs `alembic
  upgrade head` and `alembic check`, and squawk is advisory because it cannot read Python migrations.

**Realtime**: a ticket that touches a WebSocket, a room join or `app/streaming/websocket/` has one integration test that
connects the client in the order the app does and asserts that an event arrives. Name that order in the test line. A
handler map in place of the socket proves the wiring, not delivery.

**Manual steps**: every step is performable with what the ticket ships and the seed provides. It reads a signal the
ticket emits, and it starts from state the seed has. If the state is missing (a record or token only another flow or an
outside account makes), a task ships the means to make it: a dev script, a seed row or a dev-only route.

**Criteria this machine cannot check** (hardware or credentials confirmed absent): name the property, then
find the cheapest oracle for IT, not for the instrument: a rendering screenshot, a QA check, a golden template, a
fixture. A real email client is an instrument; the property usually has a cheaper check. An oracle that
answers part of it closes that part and names the rest. Only when none exists, `gh issue create` and mark the AC
"owed by #N".

**Mutation claims**: when a Watch line says test A catches a mutation and test B does not, the Check
runs BOTH under that mutation and records both results.

**Watch is binding**: where a Watch line forbids the shape the Change line sketches, the Watch line wins.

## Report

The plan path, its line count, the expected size, the seams, and the questions that would change the plan. If the plan
would pass the cap: the split proposal, and no plan file. A provider seam that neither the ticket names nor the code has
is a question that changes the plan: mark it `(blocks)`, as the template's Q1 line defines; mark no other question so.
