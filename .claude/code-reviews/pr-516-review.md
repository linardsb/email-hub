**Verdict: Approve, with three Mediums worth fixing before merge.** Recorded as a comment because GitHub blocks a formal self-approval.

# PR #516 review — CE-8 image-over-caption columns; `_outer` off overlays and buttons

**Head** `e3b0d678` · **Base** `main` @ `34da3dc7db1417dabc7c35e73785b9979887e4a9` · round 1 · live `origin/main` tip = `34da3dc7` (observed, `git rev-parse origin/main` after fetch), so the guarantees pass does not apply.

Implementation report: `.claude/reports/ce-8-image-caption-columns-report.md`. Its 7 deviations are documented and are not flagged here.

## Summary

The change does what the title says. Peeled row columns holding one image over a caption now route to a `td` cell with a real `<img>` instead of `hero-block` (which painted the image as a CSS background under an overlay). On legacy seeds without an `_outer` class, the section colour now lands on the outer table when the first `background-color` is an overlay or a button. Validation is green and every figure in the PR body that I re-derived matches. No Critical or High issues. Three Medium findings: one predicate over-match and two evidence gaps.

## Issues

### Medium

**F1 · `app/design_sync/component_matcher.py:1472-1492` (`_is_image_caption_column`) — a tile whose caption sits on top of a background-image frame routes to `td` and renders the caption below the image.**
The predicate never checks `img.is_background`. `_walk_for_images` (`app/design_sync/figma/layout_analyzer.py:1657-1676`) emits an `is_background=True` placeholder for a FRAME with an image fill and then recurses into its children (verified), so a peeled overlay tile comes out as exactly one image plus 1–2 texts. With no content groups, `_image_precedes_captions` returns True; with groups, the frame comes before its children in `content_order`. The design is a text-on-image tile; the output is an image with the text in its own row underneath and a taller cell. `hero-block` is the seed that matches that shape. No corpus case has it, so the gates do not catch it.
Fix: `if img.is_background: return False` in `_is_image_caption_column`, plus an `is_background` param in `test_non_caption_shapes_keep_their_slug`. The docstring already says "one content image". This is a converter change, so confirm byte identity of all seven `expected.html` (expected: no change, c5's helmet images are not background fills).

**F2 · `app/design_sync/tests/test_image_caption_columns.py:667-693` vs ledger note on `ce-9-tree-path-corpus-compile-fallback` — the c5 tree-path closure is claimed as pinned by a test that does not test it, and the test's docstring says the opposite.**
The ledger note says `convert_document(output_format='tree')` on c5 no longer falls back and that `test_c5_caption_cells_compile_on_the_tree_path` pins it. The test compiles only the two caption-cell matches through `build_email_tree`, and its docstring says "the whole-case tree compile falls back". I ran the whole-case tree path at this head: c5 `tree_present=True`, c6 `tree_present=False` with `Unsafe URL scheme in button href: '#'` (observed, scratchpad probe mirroring `test_bridge_roundtrip.py:610`). So the ledger note is true, the docstring is stale, and a regression on the c5 tree path would not be caught.
Fix: add a c5 test that calls `DesignConverterService().convert_document(document, output_format="tree")` with `tree_bridge_enabled=True` and asserts `result.tree is not None` (pattern at `test_bridge_roundtrip.py:610-628`); correct the docstring.

**F3 · `data/debug/fidelity_baseline.json` new history row — the stamp names `38bc7a9a`, which no branch contains.**
`git branch -a --contains 38bc7a9a` prints nothing (observed); the commit exists only as a local dangling WIP object and will be garbage-collected. The PR body discloses this and cites the CE-3/CE-9 precedent, so it is documented, but anyone tracing the row's scores later cannot resolve the commit. The PR body also shows the sources are identical between `38bc7a9a` and `e3b0d678` for `app` and `data` (except the stamp).
Fix (optional given the precedent): add "folded into the CE-8 squash" to the row's `reason`, or treat the precedent as a process gap and log it once rather than per PR.

### Low

**F4 · `app/design_sync/component_matcher.py:1473` — docstring and PR title say "short caption", but no length bound exists.** Unlike CE-9's `_is_icon_label_tile`, a paragraph-length text routes too. Adding a bound would send long-text tiles back to `hero-block`, where the image does not show, so correct the docstring instead. The gap overstatement for multi-line text is already carried by `ce-8-caption-gap-assumes-one-line`.

### Rejected reviewer finding

The `code-reviewer` agent flagged the four new `introduced_commit: "pending"` values as a defect. They are not: `.claude/skills/deferred-items/SKILL.md:30,45` requires `"pending"` before the squash merge and stamps it afterwards.

## Validation

| Gate | Result |
|---|---|
| `make check-full` at `e3b0d678` | exit 0; pytest 9377 passed, 130 skipped, 7 xfailed; vitest 780 passed; golden conformance 26 passed; flag audit 0 errors (observed, this review) |
| `make lint` rewrites | none to PR files; two `skill-versions.yaml` date stamps from `make test`, restored (observed) |
| `test_image_caption_columns.py` collection | 65 tests (observed, `--collect-only`) |
| Code scanning (`code-scanning/alerts?ref=refs/pull/516/merge`) | 0 open alerts (observed) |
| CI | all checks pass except `backend` and `CodeQL (analyze + gate)`, pending at review time |

## Numbers pass

| PR body figure | Re-derived | Result |
|---|---|---|
| Per-path numstat (9 rows) | `git diff --numstat origin/main..HEAD` | match |
| c5 `width="272"` 0→2, `padding:12px 0 0` 0→2, `Component: hero-block` 2→0, `v:rect` 4→0 | `grep -c` on `origin/main` vs head | match |
| 9377 passed / 130 skipped; vitest 780 | `make check-full` this review | match |
| 65 tests | `pytest --collect-only` | match |
| Moved rows 0.6528→0.9639, 0.8291→0.9831, 0.7644→0.7645 | `fidelity_baseline.json` diff | the stamp holds these values; the scores themselves were not re-run here, and the PR body labels them as taken from the report |
| A3 case 5 0.866/0.664/0.885 → 0.8614/0.6718/0.8734 | not re-run | labelled in the PR body as report figures from `38bc7a9a`; acceptable given the identical-sources diff |
| "Cases 6–10 byte-identical" | absent from numstat | correct, labelled derived |

## What is done well

- `test_outer_rule_changes_exactly_the_d2_seeds` compares every legacy seed against a frozen copy of the base logic, so the `_outer` change is limited to the shapes it targets; `test_bg_image_set_matches_the_seeds` derives `_BG_IMAGE_SLUGS` from the seed files instead of trusting a hand list.
- The route only replaces background-image slugs, so `article-card` and `logo-header` keep their matches, and content-order checks decline when the image or a caption is missing from the groups.
- `_upsert_first_table_bg_color` handles a missing `style`, a style without a trailing semicolon, and an existing `bgcolor` without duplicating it. The new cell HTML is table-only with full inline text styles.
- The PR body tags every figure with its provenance, and 15/15 mutations caught is a real test of the tests.

## Deferred items touching this diff

New: `ce-8-peel-member-bg-image-seed-other-shapes`, `ce-8-full-width-image-600-ghost-in-peel-cell`, `ce-8-caption-gap-assumes-one-line`, `ce-8-pruned-cta-cell-takes-section-colour` (carry forward; stamp after squash). Notes edited: `ce-9-tree-path-corpus-compile-fallback` (see F2), `phase-53g-g9-img-not-rescaled-with-column`, `phase-53g-band-item-spacing-defaults-vs-wrapper-padding`.

## Recommendation

Approve. Fix F1 and F2 before merge (small, both testable); F3 and F4 are optional. Next: `piv-fix-review-findings` on this report.
