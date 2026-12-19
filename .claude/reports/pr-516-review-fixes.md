# PR #516 review fixes — round 1

Review: `.claude/code-reviews/pr-516-review.md` (head `e3b0d678`). Scope from the user: fix F1 and F2.

## Triage

| Finding | Call | Why |
|---|---|---|
| F1 (Medium) background-fill tile routes to `td` | **fixed** | real, in this PR's predicate |
| F2 (Medium) c5 tree path claimed pinned by a test that does not test it | **fixed** | real evidence gap in this PR's ledger note |
| F3 (Medium) fidelity stamp names dangling WIP `38bc7a9a` | **not fixed, not logged** | user scoped F1+F2; review marks it optional; disclosed in the PR body with the CE-3/CE-9 precedent. A process gap, not a code defect, so no ledger entry |
| F4 (Low) "short caption" docstring has no length bound | **dropped — Low** | out of the user's scope; not logged per `.claude/rules/deferred-items.md` |

No code-scanning round: the review records 0 open alerts on `refs/pull/516/merge`.

## F1 — `_is_image_caption_column` ignored `is_background`

What was wrong: `_walk_for_images` (`app/design_sync/figma/layout_analyzer.py:1658-1676`) emits an `is_background=True` placeholder for a FRAME with an image fill and recurses into its children, so a peeled text-on-image tile has one image plus 1–2 texts and passed the predicate. It routed to `td`, rendering the caption under the image instead of on it.

Fix: `app/design_sync/component_matcher.py` `_is_image_caption_column` returns `False` when `img.is_background`; docstring says "one content image (a frame's background fill is a text-on-image tile)".

Tests (`app/design_sync/tests/test_image_caption_columns.py`):
- `TestMatcherRules::test_non_caption_shapes_keep_their_slug[background-fill-under-caption]` — the review's named input: one `is_background=True` image, one caption, peeled, HERO.
- `TestMatcherRules::test_text_on_background_tile_keeps_hero_block` — the same section through `match_section` keeps `hero-block`.

RED on unfixed code: both failed, `2 failed, 65 deselected` (observed, `uv run pytest ... -k background`, before the fix). GREEN after: see closing commands.

Probe scope: the review's input is a layout section built from a real `_walk_for_images` frame. I probed with an `EmailSection` holding the placeholder that function emits, not with a Figma node tree; no corpus case has this shape (review: "No corpus case has it").

New failure mode of the mechanism (Medium, not required, noted): a column whose only image is a background fill now never takes the CE-8 route, even if a design places the caption below the frame rather than over it. That shape would keep `hero-block`, which is the pre-CE-8 behaviour, not a new regression.

Output identity: `uv run pytest app/design_sync/tests/test_snapshot_regression.py -q -rs` → `38 passed, 12 skipped, 2 xfailed` (observed). All 12 skips are listed: 5 missing bgcolor-continuity expectations, 5 missing bgcolor-correction expectations, 2 absent reference HTMLs (`test_reference_bgcolors`); none is an `expected.html` comparison. `TestSnapshotRegression::test_snapshot_matches -rA` → 7 passed, cases 5, 6, 7, 8, 9, 10, reframe (observed). That test compares normalised HTML (`_normalize_html`), so the claim is "matches `expected.html`", not raw-byte equality. `git status --porcelain data/ email-templates/` empty (observed).

A3 and per-section fidelity: unchanged (derived: identical converter output on all seven cases gives identical renders and scores). `app/design_sync/fidelity_gate.py` `check` compares scores against the baseline; the stamp's `commit` is metadata (`current_commit()`), not a source hash, so the `38bc7a9a` stamp needs no restamp for this commit.

## F2 — c5 whole-case tree path not pinned

What was wrong: the ledger note on `ce-9-tree-path-corpus-compile-fallback` said `test_c5_caption_cells_compile_on_the_tree_path` pins the c5 tree-path closure. That test compiles only the two caption cells via `build_email_tree`, and its docstring said the whole-case compile falls back (stale).

Fix:
- New test `test_c5_whole_case_tree_path_does_not_fall_back`: `DesignConverterService().convert_document(document, output_format="tree")` on case 5 with `tree_bridge_enabled=True`, `section_cache_enabled=False`; asserts `result.tree is not None` and both caption images (`2833:1645`, `2833:1652`) reach the HTML as `<img>`. Pattern from `test_bridge_roundtrip.py:610-628`.
- Docstring of `test_c5_caption_cells_compile_on_the_tree_path` now points to the new test.
- Ledger note now names the new test and records that the first draft named the cell-only test.

Mutation probe: with `_is_image_caption_column` forced to `return False` (CE-8 route off), the new test failed with `AssertionError: c5 tree path fell back to the legacy renderer`, and the log line was `tree_bridge.compile_fallback ... slot 'hero_image' not defined for component 'hero-block'` (observed) — the original c5 error named in the ledger summary. Source restored from a scratch copy; `grep -c MUTATION` → 0 (observed).

## Closing commands (fixed tree, 2026-12-02T13:03:39Z)

- `uv run pytest ...::TestMatcherRules ...::test_c5_whole_case_tree_path_does_not_fall_back ...::test_c5_caption_cells_compile_on_the_tree_path -q` → `13 passed` (observed).
- `uv run pytest app/design_sync/tests/test_image_caption_columns.py -q` → `68 passed` (observed).
- `python3 -m json.tool .agents/deferred-items.json` → parses (observed).

## Validation

`observed` — `make check-full`, at `00d6e561`, exit 0 (record-gate block, verbatim; `make_errors` empty, `short_gate` false):

```
pytest:  9380 passed, 0 failed, 130 skipped
vitest:  780 passed, 0 failed
window:  2026-12-02T13:05:36Z -> 2026-12-02T13:07:50Z
```

Log: `.claude/state/gate/20261202T130536Z-00d6e561.log`. Tree unchanged after the run apart from the two untracked PIV artefacts.

Earlier run, `observed` — `.claude/skills/piv-create-pr/scripts/record-gate.sh` (`make check-full`) on the working tree over `e3b0d678` (uncommitted fixes), exit 0, `make_errors` empty, `short_gate` false:

```
pytest:  9380 passed, 0 failed, 130 skipped
vitest:  780 passed, 0 failed
window:  2026-12-02T13:00:56Z -> 2026-12-02T13:03:28Z
```

Log: `.claude/state/gate/20261202T130056Z-e3b0d678.log`. Lint rewrote nothing; the two `skill-versions.yaml` date stamps were restored by the script. Superseded by the committed-head run above.

## Claim sweep (retired values and nouns)

Counts move: test file 65 → 68 (derived: +1 param, +2 tests = 3; `--collect-only` → `68 tests collected`, observed); `make test` 9377 → 9380 (derived: +3; observed above).

| grep | Plan `.agents/plans/ce-8-image-caption-columns.md` | Report `.claude/reports/ce-8-image-caption-columns-report.md` | PR body |
|---|---|---|---|
| `grep -nE "\b65\b"` | 63, 155, 184, 250, 338, 339 — all tied to round-3/4 head `56a27c38` or the implementation; kept as history | 21, 24, 121 — tied to `e3b0d678`; kept | 48 kept as the `e3b0d678` figure, new 68-test line added above it under the `00d6e561` block; 69 is the plan-delta explanation, kept |
| `grep -n 9377` | 339 (history) | 63, 121 (tied to `e3b0d678`) | 42 — kept under "Earlier run … `e3b0d678`"; the `00d6e561` block (9380) now leads the Validation section |
| `grep -n test_c5_caption_cells_compile` | none | none | none |
| `grep -n "tree path"` | 194, 305 (AC 3 wording, still true) | 80, 83 (`tree_present=True`, still true) | none |

The ledger note was the only copy of the "pinned by" claim; corrected above.

## Commit and PR

- Commit `00d6e561` `fix(design-sync): keep background-fill tiles off the CE-8 caption route`: `.agents/deferred-items.json`, `app/design_sync/component_matcher.py`, `app/design_sync/tests/test_image_caption_columns.py`. This report and the review stay untracked (archived after merge, as for #409/#410).
- Pushed; `gh pr view 516 --json headRefOid` → `00d6e561…` (observed). PR body updated: commit list, round-1 numstat (`git diff --numstat e3b0d678..00d6e561`: ledger +1/−1, matcher +5/−4, tests +52/−3, observed), `00d6e561` validation block, snapshot and fidelity lines, and a "Review round 1" note.
- Process note: this round touched `app/design_sync/**` without loading the `converter-fix` skill. Its evidence is covered above (RED-first tests, `expected.html` match on all seven cases, A3 derived unchanged, no restamp needed), but it was assembled by hand rather than by the skill.
