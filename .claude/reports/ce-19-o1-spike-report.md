# Implementation Report — CE-19 O1 spike: DSL tree compiled to MJML (#437)

**Plan**: `.agents/plans/ce-19-o1-spike.md`   **Status**: COMPLETE

## Summary

A tree builder reads the Figma node tree below the analyser's section roots, and a pure compiler turns the typed tree into
MJML. Both sit behind `DESIGN_SYNC__DSL_COMPILER_ENABLED` (off by default). `scripts/dsl-spike.py` compiles all seven cases
and scores maap through the per-section fidelity gate. **Verdict: stay on templates** (`docs/o1-spike.md`).

## Tasks completed

| Task | Files |
|---|---|
| 1 spec and slices | `docs/architecture/dsl-compiler.md`, `.agents/plans/dsl-epic-slices.md` |
| 2 schema fields | `data/schemas/email-design-document-v2.json`, `app/design_sync/dsl/nodes.py` |
| 3, 4, 8, 9 shared helpers | `figma/layout_analyzer.py`, `component_matcher.py`, `mjml_template_engine.py`, `assets.py`, `import_service.py` |
| 5, 6, 7 cells, builder, compiler | `app/design_sync/dsl/cells.py`, `builder.py`, `compiler.py` (new) |
| 10, 11, 12 opt-in body, branch, flag | `email_design_document.py`, `converter_service.py`, `app/core/config/design_sync.py`, `feature-flags.yaml`, `.env.example` |
| 13 runner | `scripts/dsl-spike.py`, `Makefile` (`dsl-spike-compile`, `dsl-spike-score`) |
| 14 report | `docs/o1-spike.md` |

## Tests added

T1 to T18 of the plan, written by a separate session that worked from the spec. They found four faults in the builder and
the cells, all fixed in the code. A code review then found more, for shapes no case has: the contained ones are fixed with
tests, the rest are in the ledger. The golden tree was checked against `structure.json` by another separate session before
the first score: 657 field comparisons, 0 mismatches (reported by that session, no log kept).

| File | New tests |
|---|---|
| `app/design_sync/dsl/tests/test_builder.py` | 80 |
| `app/design_sync/dsl/tests/test_compiler.py` | 73 |
| `app/design_sync/tests/test_convert_document_dsl.py` | 6 |
| `app/design_sync/tests/test_import_service.py` | 2 |
| `app/design_sync/tests/test_column_text_styling.py` | 1 |
| `services/maizzle-builder/mjml-compile.test.js` | 1 |

## Validation results

- `make check-full`: the result is in the pull request, stamped with the commit it ran on.

- Default HTML and template MJML, all seven cases, against `8b0b92ec`: byte-identical (observed: `diff -r`).
- `make fidelity-gate`: 22 passed, no re-stamp (observed).
- `npm test` in `services/maizzle-builder`: 54 passed (observed).
- A3 (`scripts/score-fidelity-cases.py`): maap 0.927 full image, 0.773 lowest section, 0.888 median (observed, after the
  change). The other six cases have no local reference image, so A3 cannot score them here. "Before" was not run
  separately: the scored HTML is byte-identical, so it cannot differ (derived).

## Deviations from the plan

- **Size.** 3,883 changed lines against the plan's 1,900: 1,904 of code, schema and config, and 1,979 of tests against 800
  (observed: `git diff --numstat`). The two reviews account for part of both. Docs, plan and golden are not counted.
- **The golden tree changed after the first score**, for its two dividers only (`padding` 2/0/0/0 to 1/0/1/0). The builder
  had a line's stroke below its y position, and Figma draws it above. `docs/o1-spike.md` logs all four runs.
- **One unused setting removed.** `test_design_sync_field_count_bounded` caps `DesignSyncConfig` at 60 fields and the new
  flag made 61. The cap was not raised. `regression_strict` was removed instead: no code or test reads it (observed:
  `git grep`), and `tech-debt-19-design-sync-flag-cull-deeper` listed it for retirement until this change.
- **B1 to B6** in the plan: padding on `raw`, side insets from geometry, two more warning codes, two more inputs.
- **`dsl.surface_widened`** is a warning code the plan does not list. It marks a painted frame narrower than its
  parent, whose side space MJML paints too. No case raises it.
- **Tree warnings are logged and counted, not stored** in the document, so a conversion's `warnings` list holds the
  compiler's only. The spike runner reports both.
- Skipped, because the factory owns them: branch creation, `piv-commit`, `piv-create-pr`, `piv-review-pr`.

## Issues encountered

- **The gate can move a section by more than its margin with no visible change** (ledger:
  `ce-19-fidelity-gate-crop-rounding`). Both sections that fail condition 1 are affected.
- **Every MJML conversion reports one validation issue** on both MJML paths: the shared shell writes
  `mj-raw position="head"`, and MJML 4.18.0 accepts only `file-start`. It predates this change and the template path's
  output must stay the same here, so it is not fixed.
- **Double spaces collapse.** maap's footer separates its links with non-breaking and plain spaces, and HTML joins the
  plain ones, so later links sit a few pixels left. Not corrected.
- **A painted column inside a painted card on a painted band loses its fill** (FR3 counts the band as a surface). MJML could
  carry it. No case has the shape; the spec should settle it if the DSL goes ahead.

## Ledger (`.agents/deferred-items.json`)

- Added `ce-19-fidelity-gate-crop-rounding`, `ce-19-dsl-path-container-strokes-and-button-icons` and
  `ce-19-dsl-path-shapes-not-carried`.
- Carried forward: `ce-26-whole-file-documents-exceed-v1-caps`, `ce-17-stacked-image-alignment-not-recorded`,
  `ce-10-cta-icon-not-rendered`, `tech-debt-19-design-sync-flag-cull-deeper`.
