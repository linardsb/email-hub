# CE-23 (#442): converter output size and lint, report-only

Short plan. The full plan, with the options weighed and the probe figures, is the factory plan for #442. This file records what was decided and what changes.

## Decisions (Linards, 2026-12-20)

- **D1** Read the existing Gmail limit in `app/qa_engine/file_size_analyzer.py`. Every other copy of the limit stays as it is.
- **D2** Lint uses the existing QA checks `css_support` and `html_validation`. No external tool (`email-lint`, `html-validate` are not added).
- **D3** Over the limit above 104,448 bytes; warning above 88,780 bytes. Same lines as QA today.

## What changes

| File | Change |
|---|---|
| `app/qa_engine/file_size_analyzer.py` | `GMAIL_CLIP_BYTES`, `GMAIL_WARN_BYTES`, `GmailClipState`, `gmail_clip_state()` next to `_CLIENT_THRESHOLDS`; "over" reuses `_evaluate_thresholds` |
| `app/design_sync/tests/regression_runner.py` | `LintResult`, `run_output_checks()`; `CaseMetrics` gains `html_bytes`, `size_state`, `size_limit_bytes`, `lint`; `_cli_report` prints them |
| `app/design_sync/tests/test_regression_runner_output_checks.py` | New tests: boundaries, equality with `deliverability._GMAIL_CLIP_SIZE` and with its html_hygiene size lines, per-case fields, report-only, `report.json` keys |
| `docs/architecture/dsl-compiler.md`, `.agents/plans/dsl-epic-slices.md` | Kill test 2: byte lines and mammut's observed size; HQ3 row and DSL-1 size budget name the 88,780-byte warning line |

## Not doing

- Unifying the other Gmail limit copies (QA deliverability, `defaults.yaml`, Tolgee, golden evals, chaos, property testing, client matrix).
- Failing any build on size or lint; changing `overall_score`.
- Adding size or lint to the fidelity gate baseline.
- Fixing what the checks find (for example the missing `<title>`).

## Gate

New test file and `test_converter_data_regression.py -k "StructuralDiff or MetricsReport"` green; `make check-full` green; `make converter-data-regression-report` output on the head quoted in the PR (observed).
