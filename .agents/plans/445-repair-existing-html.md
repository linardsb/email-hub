# Repair existing HTML without regeneration (#445)

**Loop**: PIV (feature), with a short root cause and regression tests for the size-stage bug. **Base**: `main` @ 8ef99c07.

## Goal
`POST /api/v1/qa/repair` takes a client's email HTML and returns the same code with deterministic fixes inserted. It also returns the repairs, warnings, a unified diff, and the QA audit before and after. No LLM, no database write, nothing removed.

**Root cause of the size bug.** `_NON_MSO_COMMENT_RE` (`app/qa_engine/repair/size.py:10-13`) does not treat a conditional opener as one token. It reads the `<!-->` in `<!--[if !mso]><!-->` as a new comment and deletes up to the next `-->`, which is the end of `<!--<![endif]-->`. In the `<!--[if !mso]><!-- -->` form it deletes the `<!-- -->`, so the content becomes a hidden comment. Observed on the base through `SectionAdapter`: 18 of 151 component seeds lose links, images or conditional closers (`article-2` goes from 3 links to 2).

## Operator decision (25 Dec 2026)
Fix the size-stage comment bug in this PR first; a stateless backend route in `app/qa_engine`; deterministic stages only; only stages that add or fix, never remove; a fixture test that no link, image, text or conditional is lost; the diff is the acceptance signal and scores are information only; no web-tag sanitiser; no UI.

## Out of scope
- Agent or LLM fixes on existing HTML.
- `sanitize_web_tags_for_email` on client HTML, and any frontend action.
- Persisting a repair, or linking it to a template version.
- `project_id` or a design system on the route: `BrandRepair` rewrites the client's colours, and a project id brings an access check nobody asked for.
- An MCP tool for repair, or a blueprint with another entry node.
- The `html[:8000]` truncation in `scaffolder_node.py`: tracked separately (see the issue).
- Stripping of ordinary comments for the two existing callers: section markers still go there. Only insert-only mode keeps them.
- `_balance_mso_conditionals` in `app/ai/agents/outlook_fixer/mso_repair.py`, which removes the last closer and not the orphaned one. The guard protects the new route; other callers keep the bug. Reported, not fixed.
- `_NON_MSO_OPENER_RE` and `_NON_MSO_CLOSER_RE` in `app/qa_engine/mso_parser.py`, which miss `<!--[if !mso]><!-- -->` and `<!-- <![endif]-->`. Reported, not fixed.
- The other loops over `ALL_CHECKS` (QAGateNode, `ChaosEngine._run_qa`, agent services, `scaffolder/pipeline.py`, `meta_eval.py`).
- `role="presentation"` on data tables and the assumed `lang="en"`.
- `LinkRepair` changing single quotes to double (D8).

## Expected size
About 455 lines (`expected`): code 185 (tasks 1 to 7), tests 270 (tasks 8 to 13). Docs, the plan and the generated SDK are not counted.

## Decisions
- D1: Insert-only is the contract: every character of the input is still in the output, in the same order. It answers the issue's question 2, and it means a reviewer never has to look for something missing. The diff is by line, so a line that gained an attribute still shows as one `-` and one `+`.
- D2: `RepairPipeline` enforces it at run time through its existing rollback idea. A hand-picked stage list alone fails on client HTML: an orphaned `<![endif]-->` makes `MSORepair` delete the last closer in the file (`app/ai/agents/outlook_fixer/mso_repair.py:120-129`), and the text after that block disappears.
- D3: One stage list. `_default_stages` leaves out `SizeRepair` and `DarkModeRepair` when `insert_only` is set (dark mode added in review: its meta declares dark support with no dark styles behind it). `BrandRepair` stays in the list and does nothing, because the route passes no design system.
- D4: The guard cannot see an insertion in the wrong place, so the two stages that do that on real client markup are fixed here (tasks 2 and 3).
- D5: The request is `html` only. The default QA profile applies.
- D6: No `sanitize_web_tags_for_email` and no `sanitize_html_xss` on the output. Both remove client code. The response is JSON that returns the caller's own input; nothing is stored or rendered.
- D7: Scores are information only. No code path accepts or rejects a repair on a score, and the field descriptions say so.
- D8: `LinkRepair` is unchanged. For `href=''` it writes `href="#"`, which changes the client's quotes, so in insert-only mode that stage rolls back with a warning. An existing test (`test_fixes_single_quoted_empty_href`) fixes the double-quoted output, and we do not edit it.

## Deferred Items Touching This Plan
None matched: a grep of each changed file name gave 0 hits. `phase-53f-brandrepair-footer-gaps` names `repair/brand.py`, which is not changed.

## Tasks

| # | File | Change |
|---|---|---|
| 1 | `app/qa_engine/repair/size.py` | Match a conditional opener first, with a comment that directly follows it, and keep it. Strip only other comments. A standalone `<!-->` is a complete empty comment. The closer written `<!-- <![endif]-->` is kept. |
| 2 | `app/qa_engine/repair/accessibility.py` | The four tag patterns read quoted attribute values whole, through one shared fragment. Attributes are inserted into the matched tag, never by rebuilding it. |
| 3 | `app/qa_engine/repair/structure.py` | A doctype counts wherever it stands. A missing `<html>` goes in after whatever doctype is there. |
| 4 | `app/qa_engine/repair/pipeline.py` | Keyword-only `insert_only`: leaves `SizeRepair` and `DarkModeRepair` out, and rolls back a stage whose output does not contain its input in order. The stage's own warnings are kept, its repairs dropped, and `"<stage>: rolled back (would remove input markup)"` added. |
| 5 | `app/qa_engine/schemas.py` | `QAReport`, `QARepairRequest`, `QARepairResponse`. |
| 6 | `app/qa_engine/service.py` | Move the check loop of `run_checks` into `_audit`. Add `repair_html`: audit, repair, audit, diff. No row, notification or progress entry. Never log the HTML. |
| 7 | `app/qa_engine/routes.py` | `POST /repair`, auth, 30/minute, 500,000 characters, after `/run`. |
| 8 to 13 | tests | See below. |
| 14 | `cms/packages/sdk/`, `app/qa_engine/CLAUDE.md` | `make sdk-snapshot && make sdk-local`; a few lines on `/repair`. |

## Corrections made while building
- Root cause: counting text that a browser would hide as a comment, 21 seeds lose content on the base, not 18 (observed, T2). The other three are `carousel`, `carousel-animated` and `table`.
- T11: `BodySizeLimitMiddleware` (`app/core/middleware.py`) answers 413 above 102,400 bytes on every route, `/qa/run` included, so the 500,000-character limit cannot be reached over HTTP. T11 checks it on the schema. The middleware is not changed.
- Task 14: the SDK snapshot is generated with the feature flags of CI's `sdk-check` job (`CREDENTIALS__ENABLED=true`). Without them, `make sdk-snapshot` drops the credentials routes.
- Task 1: the planned pattern dropped the old `(?!\[if\s)` guard, so an opener written `<!--[if mso] >` would have fallen through and lost its block. The opener now allows the space and the guard is back.
- Task 2: the planned `_IMG_RE` was quadratic on `<img` followed by a long run of spaces (2.0 s at 20,000 characters, observed), and the route accepts 500,000. The pattern now ends in a plain `>`, and the trailing ` /` is split off in code.
- Task 2: the planned fragment opened a quoted value at any quote. HTML opens one only after `=`, so a stray quote (`width="600""`) would have swallowed the tags after it. The fragment follows HTML.
- Task 2: Liquid tags outside quotes (`<table {% if n > 1 %}...>`) are read whole too. An insertion inside one broke the template.
- Task 3: a doctype or `<html>` inside a comment does not count, or the skeleton would land in that comment.
- Task 2: tags written inside ordinary comments are left alone; the markup in conditional blocks is still repaired.
- Task 2: the replacements wrote the tag name in lowercase, so one `<TABLE>` would have rolled back the whole stage in insert-only mode. The matched tag is now kept as written.

## Tests
**Seams**: stage `repair()`, `RepairPipeline.run`, `RepairNode.execute`, `SectionAdapter.adapt`, `QAEngineService`, the HTTP route.
**Set-up**: fixtures are the 15 files in `app/ai/templates/library/`, the 13 in `data/debug/*/*.html`, and the 151 `COMPONENT_SEEDS`. Assert that each group is not empty. For the comparison, replace the conditional markers with nothing, parse with BeautifulSoup, and count non-empty `href`, `src`, visible words, and the conditional markers. Do not reuse the stage's own regex.

| # | Seam | Behaviour | Expected value |
|---|---|---|---|
| T1 | `SizeRepair` | content of `<!--[if !mso]><!-->`, `<!--[if !mso]><!-- -->`, an uppercase conditional, an opener written `] >`, and a block closed by `<!-- <![endif]-->` is kept; an ordinary comment next to it goes | input minus that comment |
| T2 | `RepairPipeline()` over all fixtures | no link, image, word or conditional marker lost | input counts are a subset of output counts |
| T3 | `AccessibilityRepair` | `src` and `title` holding `>` in quotes; `<img src="x" />`; uppercase tags; a stray quote | attribute lands inside the tag, after the value; `<img src="x" alt="" />`; the tag is kept as written |
| T4 | `StructureRepair` | a comment before the doctype; an XHTML doctype with no `<html>` | one doctype; one `<html>` after it |
| T5 | `RepairPipeline(insert_only=True)` over all fixtures | T2, plus every ordinary comment kept; no "rolled back" warning; input contained in output, in order | as named |
| T6 | `RepairPipeline(insert_only=True)` | `data/debug/7/expected.html` with one extra `<![endif]-->` after `<body>` | every closer still there; a warning starting `mso: rolled back`; other stages' repairs kept |
| T7 | `RepairPipeline(insert_only=True)`; `RepairNode` | a stub stage that removes text and warns; the node on `data/debug/7/expected.html` | text restored, stage's own warning kept, its repairs not listed; 30 `href=` kept |
| T8 | `service.repair_html` | a debug case that needs repairs | html contains the input in order; diff has added lines; 14 checks each side; nothing persisted, notified or tracked |
| T9 | `service.run_checks` | failing HTML after the extraction | still one `create_result`, one `create_checks`, one `qa.check_failed`, progress entry completed |
| T10 | `POST /api/v1/qa/repair`, service not mocked | a debug case | 200, repaired html, non-empty diff; the session has no `add`, `execute` or `commit` call |
| T11 | same route | no user; empty html; 500,001 characters | 401; 422; refused by the request schema |
| T12 | `SectionAdapter().adapt` | the `article-2` seed | 3 `href=`, 2 `src=`, 2 conditional markers |

## Acceptance
- [ ] AC1: no fixture loses a link, image, word or conditional through either existing caller (T1, T2, T7, T12)
- [ ] AC2: insert-only output keeps every input character in order, for every fixture and for an input that provokes a removal (T3 to T6)
- [ ] AC3: a stage that would remove markup is rolled back and named in `warnings` (T6, T7)
- [ ] AC4: the route returns html, repairs, warnings, diff and both audits with the auth, rate and size limits of `/qa/run` (T8, T10, T11)
- [ ] AC5: nothing is written or announced by a repair, and `/qa/run` behaves as before (T8, T9)
- [ ] `make check-full`, `make eval-golden`, `make ci-fe` and `make sdk-check` are green.

## Build order
Commit 1: task 1 with T1, T2, T12 and the `RepairNode` part of T7 (those tests fail before it). Commit 2: tasks 2 to 4 and their tests. Commit 3: tasks 5 to 7, 12, 13, 14.
