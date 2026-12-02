# Implementation Report — CE-8 image-over-caption columns render `<img>`; `_outer` stops painting overlays and buttons

**Plan**: `.agents/plans/ce-8-image-caption-columns.md`   **Branch**: `feat/ce-8-image-caption-columns`   **Status**: COMPLETE (pending `piv-validate` on the committed head)

## Summary

A peeled row column holding one content image above a short caption (maap's helmets, case 5) matched `hero-block`. That seed paints the image as a CSS background under a white overlay, so the image did not show. Such columns now route to a `td` cell with a real `<img>` (Outlook `width="272"`) and the caption at the design gap (12px). In the legacy `_outer` branch, on seeds without an `_outer` class, the section colour no longer lands on an overlay cell or CTA chrome. It lands on the outer table instead. This is a port of the spike at `.tmpscratch/ce8-spike` `56a27c38`. Both sources are byte-identical to the spike, and every measured figure below matches it.

## Tasks completed

- T1: branch from `34da3dc7` (= `origin/main`, observed `git log -1 --format=%h origin/main`); CE-5 #423 `OPEN` (`gh issue view 423`), so the held-out check is N/A.
- T2: tests → `app/design_sync/tests/test_image_caption_columns.py` (CREATE, from `spike.diff`)
- T3: route, predicate, fill, VLM guard → `app/design_sync/component_matcher.py` (UPDATE); `_first_bg_is_overlay_or_cta`, `_upsert_first_table_bg_color`, new `_outer` `elif` → `app/design_sync/component_renderer.py` (UPDATE)
- T4: baselines → `data/debug/5/expected.html`, `data/debug/reframe/expected.html` (UPDATE, regenerated)
- T7: case 5 re-stamp → `data/debug/fidelity_baseline.json` (UPDATE)
- T8: ledger → `.agents/deferred-items.json` (UPDATE)
- T9: this report

## Tests added

`test_image_caption_columns.py`, 65 tests. File sha256 `f447185b…077a` = `.tmpscratch/ce8/tests3.sha256` (observed, `shasum -a 256`).

- **RED (T2, base + stubs):** 32 failed / 33 passed / 0 errors (observed, `uv run pytest app/design_sync/tests/test_image_caption_columns.py -rA`). The failing ids match `.tmpscratch/ce8/r4_red_final.txt` exactly, normalised to test ids, empty `diff`. Every failure is an assertion.
- **GREEN (T3):** 65 passed. Sibling suites `test_icon_label_columns`, `test_component_matcher`, `test_component_renderer`, `test_vml_button_paths`, `test_cta_fidelity`, `test_vlm_classifier` and `test_social_section_content`: 446 passed (observed).

### Mutations (T6; observed: `PYTHONPATH=. uv run python .tmpscratch/ce8/r2_mutate.py port_`; raw output in `.tmpscratch/ce8/port_mutations.md`)

15 of 15 mutations caught. Each row's failing set is identical to the spike's final round, `.tmpscratch/ce8/r4_mutations.md`, compared set by set by script. After the run, both sources `cmp` identical to `56a27c38`.

| Mut | Change | RED (observed) | Stays green (observed, by design) |
|---|---|---|---|
| M1 | drop the `match_section` route | 7: routing ×2, c5 invariants ×2, RouteScope ×2, c5 tree compile | `TestOuterTarget`, `TestCellHtml` |
| M2 | drop the order check | 1: `[caption-before-image]` | routing |
| M3 | `outlook_width=False` | 1: cell HTML | corpus invariants |
| M4 | gap forced to 0 | 2: gap from geometry, cell HTML | corpus invariants |
| M5 | drop the VLM guard | 1: VLM guard | corpus invariants |
| M6 | `slot_type="text"` | 2: tree keeps img, c5 tree compile | default-path tests |
| M7 | drop the overlay arm | 5: overlay ×2, rendered ×3 | positive controls |
| M8 | drop the CTA arm | 16 | positive controls |
| M9 | skip arm on every first match | 8: surface controls, `d2_seeds` | none |
| M10 | `return found == text_ids` → `True` | 1: `[caption-in-no-group]` (run over the new file + `test_icon_label_columns.py`, 103 tests) | `[image-in-no-group]` |
| M11 | drop the surface-table exemption | 2: `d2_seeds`, surface table holding CTA | none |
| M12 | CTA slot pattern → `data-slot="cta_` | 4: product-grid ×3, `d2_seeds` | none |
| M13 | drop the bg-slug condition | 4: RouteScope `[content]`/`[header]`, CE-9 `[image-too-big]`/`[height-only-too-big]` | none |
| M14 | no groups → decline | 1: `test_no_content_groups_routes_image_first` | none |
| M15 | ignore shared-group `content_order` | 1: `test_same_group_caption_first_declines` | none |

## Validation results

All observed on this branch unless tagged. The gate logs are in `.tmpscratch/ce8/port_gate_*.txt`, run by `.tmpscratch/ce8/port_gates.sh` on the uncommitted port (same tree as `38bc7a9a` minus the stamp).

| Gate | Result |
|---|---|
| `uv run ruff format --check` (3 files) / `ruff check --no-fix app/` | clean |
| `make types` | 0 errors (1488 warnings, pre-existing) |
| `make lint-numeric` | exit 0 |
| `make golden-conformance` | 26 passed, 9 skipped |
| `make snapshot-test` | 38 passed, 12 skipped, 2 xfailed |
| ladder (`test_converter_data_regression.py -k ladder`) | 7 passed; `ladder_snapshot.json` diff vs `origin/main` empty |
| `make converter-data-regression` | 125 passed, 48 skipped, 4 xfailed |
| `TestCommittedFixtures` + `test_jev_shadow_state.py` + `test_content_checks.py` | 82 passed |
| `app/design_sync/tests/ app/components/tests/` | 3861 passed, 127 skipped, 7 xfailed |
| `make test` | 9377 passed, 130 skipped, 7 xfailed; `skill-versions.yaml` restored after |
| `make security-check migration-lint validate-overlays flag-audit check-env-drift` | exit 0 (flag-audit 0 errors, 26 pre-existing warnings) |
| `scripts/fidelity-gate.py check` (pinned image, WIP head `38bc7a9a`, before stamp) | PASS, margin 0.005 |
| `make fidelity-restamp CASES="5"` | stamped `commit: 38bc7a9a`; `fidelity_baseline.json` +11/−3, case 5 rows `2833:1643`, `2833:1650`, `2833:1697` only, no reframe rows |
| `make fidelity-gate` (after stamp) | 8 passed |
| `make check-full` | expected: runs in `piv-validate` on the committed head |

### Byte audit (T4)

Captures went to `.tmpscratch/ce8/cap_port/`, compared with `diff --ignore-all-space` against the committed baselines (observed):

- Cases 6–10: 0 changed lines.
- Case 5: 48 lines, in section_2 and section_4.
- Reframe: 4 lines, at lines 462 and 595.

All seven captures are byte-identical to the spike's `cap_head2/`, and the new c5 and reframe `expected.html` equal the spike's. Case 5 counts, base → head: `width="272"` 0 → 2, `padding:12px 0 0` 0 → 2, `Component: hero-block` 2 → 0. `v:rect` in the c5 peel-row block 4 → 0 (observed, `grep -c` over lines 150–240); no `v:rect` remains in the file.

### `_outer` reach and tree path (T5; observed: `.tmpscratch/ce8/outer_reach.py`, `tree_probe_final.py`)

- Skip arm fired 0× on cases 5–10 and 2× on reframe, both on `cta-button` (`.tmpscratch/ce8/port_outer_reach.txt`).
- Case 5 compiles on the tree path: `tree_present=True`, no fallback.
- Reframe falls back on `Unsafe URL scheme in button href: '#'`, as on base.

### CE-1 gate rows (pinned image; `.tmpscratch/ce8/port_after_run.txt` vs base `.tmpscratch/ce8/base_run.txt` at `34da3dc7`)

All 92 rows are identical to the spike's `r2_after_run.txt` (observed: `diff` of the row lines). Moved rows:

| Case | Node | Marker | Base | Head | Delta |
|---|---|---|---|---|---|
| 5 | 2833:1643 | section_2 | 0.6528 | 0.9639 | +0.3111 |
| 5 | 2833:1650 | section_4 | 0.8291 | 0.9831 | +0.1540 |
| 5 | 2833:1697 | section_9 | 0.7644 | 0.7645 | +0.0001 |

Every other row in all 7 cases is +0.0000, and reframe is flat.

### A3, case 5 (pinned image `scripts/score-fidelity-cases.py`; old `.tmpscratch/fidelity/` moved to `.tmpscratch/fidelity.pre-ce8-port/` first)

| | full | min | median |
|---|---|---|---|
| Before (observed, `base_run.txt` at `34da3dc7`) | 0.866 | 0.664 | 0.885 |
| After (observed, `.tmpscratch/fidelity/scores.json`) | 0.8614 | 0.6718 | 0.8734 |

The per-band list equals the spike's `r2_A_scores.json` exactly. The band trades are the ones the user ratified as D5: bands below the row shift down about 32px. Cases 6–10 and reframe have no reference PNG on this machine (observed, scorer output), so non-target A3 is covered by byte identity plus the per-section gate.

### Screenshots (T9; observed: `pinned.sh . "uv run python .tmpscratch/ce8/r2_shots.py data/debug/5/expected.html PORT"`)

Outputs are in `.tmpscratch/ce8shots/r2_PORT_c5_{600,375}_{full,peelrow}.png`.

- **600px:** two helmets side by side, each with its caption under it. Images are 296×395.0 and 295×393.7; the peel row is 421.0px tall. The peel-row PNG is byte-identical to the spike's `r2_A_c5_600_peelrow.png`.
- **375px:** the columns stack, each image 375×500.5; `scrollWidth` is 375.

## Deviations from the plan

1. **T1:** `/preflight-check` was not re-run. The base equals the plan's base (`34da3dc7`), the ledger was unchanged at that head, and the plan's "Deferred Items Touching This Plan" table was produced by the same grep on the same day.
2. **T1:** branch cut with `git checkout -b` from local `main` at `34da3dc7` (= `origin/main`), not with `git switch -c … origin/main`. Before cutting it, the two `skill-versions.yaml` date stamps were restored; they were `make test` artefacts.
3. **T4:** the captures were made with `_run_conversion` from `test_snapshot_regression.py` (`.tmpscratch/ce8/cap_port.py`), not with `scripts/snapshot-capture.py`. This is the same function the snapshot test compares with, used for all seven cases including reframe. The output is byte-identical to the spike's captures.
4. **T7:** the pre-stamp gate ran as `scripts/fidelity-gate.py check` in the pinned image, which prints the 92-row table, instead of `make fidelity-gate` (pytest). The table was needed to diff every row against S8. `make fidelity-gate` ran after the stamp.
5. **Order:** T8 (ledger) and the T9 screenshots ran before T7, while the T4 gates were running. Neither touches the sources or the stamp. The ledger edit went into the WIP commit `38bc7a9a` that the stamp names. The screenshots went to `.tmpscratch/ce8shots/`, as the script writes them, not to `.tmpscratch/ce8/`.
6. **Counts differ from the plan's S7:** `make test` 9377 vs 9375 and the design_sync + components suite 3861 vs 3859. The +2 is derived: S7 ran the round-2 test file (63 tests), and the final file has 65 (S20), so 65 − 63 = 2. The observed figures are the ones recorded above.
7. **Mutation command:** run with `PYTHONPATH=.` (the scripts import `app`; plain `uv run python <script>` from a `.tmpscratch` path does not put the repo root on `sys.path` here).

## Ledger (T8)

- Notes:
  - `ce-9-tree-path-corpus-compile-fallback`: c5 leg closed by observation. The entry stays `deferred` for 6, 9 and reframe.
  - `phase-53g-band-item-spacing-defaults-vs-wrapper-padding`: 296 vs 272 width, row about 32px taller.
  - `phase-53g-g9-img-not-rescaled-with-column`: stamped `width="272"` is smaller than the cell.
- New, each with `introduced_commit: "pending"`:
  - `ce-8-peel-member-bg-image-seed-other-shapes` (speculative)
  - `ce-8-full-width-image-600-ghost-in-peel-cell` (known-bug: `data/debug/5/expected.html:512`)
  - `ce-8-caption-gap-assumes-one-line` (speculative)
  - `ce-8-pruned-cta-cell-takes-section-colour` (speculative)
- The round-trip check `json.dumps(…, indent=2, ensure_ascii=False) + '\n' == file` passes, and the `check json` pre-commit hook passed.

## Issues encountered

- `.tmpscratch` scripts need `PYTHONPATH=.` to import `app` (see deviation 7).
- No migration. `uv run alembic heads` was not run because the ticket has no schema change.
- Reframe behaviour change, intended: the outer `mj-wrapper` table of each of the two `cta-button` sections gains `background-color:#FFFFFF` and `bgcolor`. The button itself is left untouched, where on base it was painted `#FFFFFF` and later restored by `_cta` (spike S4; the 4-line diff observed here).
