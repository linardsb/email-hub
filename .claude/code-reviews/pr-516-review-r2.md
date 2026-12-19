**Verdict: Approve. No Critical, High or Medium findings; four Lows, all optional.** Recorded as a comment because GitHub blocks a formal self-approval.

# PR #516 review, round 2: CE-8 image-over-caption columns; `_outer` kept off overlays and buttons

**Head** `00d6e561` · **Base** `main` @ `34da3dc7db1417dabc7c35e73785b9979887e4a9` · round 2 · live `origin/main` tip = `34da3dc7` (observed, `git rev-parse origin/main` after `git fetch origin`), the same base round 1 recorded, so the guarantees pass does not apply.

Prior round: `.claude/code-reviews/pr-516-review.md` (head `e3b0d678`). Fix report: `.claude/reports/pr-516-review-fixes.md`. Implementation report: `.claude/reports/ce-8-image-caption-columns-report.md`. Its documented deviations are not flagged here.

## Summary

Round 1's F1 and F2 are closed. In `00d6e561`, `_is_image_caption_column` declines a background-fill image, and a new test runs c5's whole-case tree path. A fresh `code-reviewer` pass over the full diff found nothing above Low. Validation is green, and every figure in the PR body that this round touched matches a re-run.

## Fix-mechanism pass (round-1 findings)

| Round-1 finding | Closing evidence in the fix report | What the fix newly permits | Result |
|---|---|---|---|
| F1: background-fill tile routed to `td` | RED-first run (`2 failed, 65 deselected`), green after, seven-case snapshot match | A peeled text-on-image tile now keeps `hero-block`, a background-image seed sized for 600px inside a narrow peel cell. That shape is the symptom the new ledger entry `ce-8-peel-member-bg-image-seed-other-shapes` already carries ("any other peel member … keeps that slug"). A tile whose caption sits *below* a background frame also keeps `hero-block`, which is the pre-CE-8 behaviour; the fix report records this. | closed; no new defect |
| F2: c5 tree path not pinned | mutation probe (route off → `slot 'hero_image' not defined`, observed by the fixer) | The new test uses the same settings monkeypatch as `test_bridge_roundtrip.py:617-619`, so it does not leak state into other tests. It is guarded by `skipif` on `data/debug/5`, which is tracked in git, and it ran in this round's gate (`PASSED`, observed). | closed |

F3 (stamp names WIP `38bc7a9a`) and F4 ("short caption" docstring) were left out of scope by the user. They are not re-raised.

## Issues

### Low

**F5 · `app/design_sync/component_matcher.py:1527-1531` (`_image_precedes_captions`): an empty `content_order` makes the column decline.**
`ContentGroup.content_order` is documented as empty on groups built before the field existed, and its docstring says "callers fall back to category order" (`app/design_sync/figma/layout_analyzer.py:197-200`). When a caption shares the image's group, the code requires `img.node_id in order` and declines, so such a column stays on `hero-block`, where the image is not visible. This is reachable only from older persisted documents; the corpus cases all carry `content_order`.
Fix: treat `order == ()` as images-first, matching the function's own no-groups branch.

**F6 · `app/design_sync/tests/test_image_caption_columns.py:279-280`: the test name claims more than it asserts.**
`test_non_caption_shapes_keep_their_slug` asserts only `_is_image_caption_column(section) is False`. For the `icon-size` case the slug does not stay, because CE-9's `_is_icon_label_tile` sends it to `td` first.
Fix: rename the test to `test_non_caption_shapes_fail_the_predicate`.

**F7 · `.agents/deferred-items.json:1545` (`ce-8-peel-member-bg-image-seed-other-shapes`) and `component_matcher.py:256-258`: the ledger and the VLM guard comment are each wrong about one path.**
The ledger summary says a peel member that "_match_by_type **or the VLM**" sends to a background-image seed keeps it. The VLM guard (`if new_slug in _BG_IMAGE_SLUGS and section.peel_row_id is not None: return match`) makes that impossible for the VLM. The guard's comment, "a background-image seed never fits one column of a peeled row", now contradicts `00d6e561`, which keeps a peeled text-on-image tile on `hero-block` on purpose (`test_text_on_background_tile_keeps_hero_block`).
Fix: drop "or the VLM" from the ledger summary, and reword the guard comment to say that the VLM may not move a peel member *onto* a background-image seed.

**F8 · `.agents/deferred-items.json:1582` (`ce-8-caption-gap-assumes-one-line`): the code ref points one line early.**
`component_matcher.py:1533 (_fills_image_caption_column)` points at the blank line above the function; its `def` is at `:1534` (observed, `sed -n 1533,1535p`).
Fix: change the ref to `:1534`.

## Validation

| Gate | Result |
|---|---|
| `make check-full` at `00d6e561` | exit 0; pytest 9380 passed, 130 skipped, 7 xfailed; fidelity gate 8 passed; vitest 780 passed; flag audit 0 errors; `.env.example` matches (observed, this review) |
| Round-1 tests in that run | `[background-fill-under-caption]`, `test_text_on_background_tile_keeps_hero_block`, `test_c5_whole_case_tree_path_does_not_fall_back`: all PASSED (observed, gate log) |
| `make lint` rewrites | none to PR files; two `skill-versions.yaml` date stamps from `make test`, restored (observed) |
| `test_image_caption_columns.py` collection | 68 tests (observed, `--collect-only`) |
| Code scanning (`code-scanning/alerts?ref=refs/pull/516/merge`) | 0 open alerts (observed) |
| CI on `00d6e561` | all 14 checks pass, including `backend`, `frontend`, `CodeQL (analyze + gate)` and `Ready for review` (observed, `gh pr checks 516`) |

## Numbers pass (figures new or changed since round 1)

| PR body figure | Re-derived | Result |
|---|---|---|
| 9380 passed / 130 skipped; vitest 780 at `00d6e561` | `make check-full`, this review | match |
| 68 tests (65 + 3) | `pytest --collect-only` → 68 | match |
| Round-1 numstat: ledger +1/−1, matcher +5/−4, tests +52/−3 | `git diff --numstat e3b0d678..00d6e561` | match |
| `test_snapshot_matches` 7 passed | covered by this round's green `make check-full` | consistent |
| "A3 and per-section fidelity unchanged" | labelled `derived` from identical output; the fidelity gate passed 8/8 in this run | correctly labelled |

The figures carried over from round 1 (per-path numstat, c5 `grep -c` table, moved fidelity rows, A3) were checked there, and no source or data file they depend on changed in `00d6e561`.

## What is done well

- The F1 fix is a single condition with a RED-first test at both levels: the predicate and `match_section`.
- The F2 test runs the whole c5 conversion through `convert_document`, and its mutation probe reproduced the original `hero_image` error. It tests the closure itself, not a part of it.
- The fix report's claim sweep lists every retired figure, along with the grep that found it.
- The reviewer confirmed the `_outer` change is safe for override order (`component_matcher.py:3262-3270` emits the solid colour before the image), for CTA slot coverage (`cta-pair` and `hero-2cta` have no `background-color`), and for `_BG_CLASSES` (no `hero-overlay` or `cta-btn`).

## Deferred items touching this diff

No change from round 1. Carry forward the four new `ce-8-*` entries (stamp `pending` after squash; fix F7 and F8 wording if taken), plus the notes on `ce-9-tree-path-corpus-compile-fallback`, `phase-53g-g9-img-not-rescaled-with-column` and `phase-53g-band-item-spacing-defaults-vs-wrapper-padding`. `phase-53f-decorative-image-flag` also applies: the predicate counts any image over 64px as content.

## Recommendation

Approve. F5 to F8 are Low and can ship as they are; F7 and F8 are two-line ledger and comment edits if the user wants them in this PR. Next: the user merges, then `deferred-items` stamps the squash SHA on the four `pending` entries.
