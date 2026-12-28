# PR #650 review fixes, round 1

**Review**: the factory's round 1 report on PR #650, eight findings. All eight are fixed. Commands ran on 2026-12-28 on
the fixed code (`f7d79131`), from the repo root.

| Code | Fix | Closing check |
|---|---|---|
| F1 | Compiled MJML skips the web-tag clean-up at import; the contrast step stays | Import steps 6.6 and 6.7 run on all seven compiled outputs: `mj-column` classes 20, 9, 32, 16, 13, 24, 22 before and after (observed). `test_run_conversion_mjml_sanitises_only_what_mjml_did_not_compile` fails without it |
| F2 | A nested band is dissolved only when a section root is below it | One single-column `mj-section` at a time made VERTICAL, or given no auto-layout: 16 of 64 failed before, 0 of 64 after, for each (observed). The seven cases' HTML is byte-identical (`cmp`) |
| F3 | `position="head"` removed from `mj-raw` | `conversion_warnings` holds no "validation issues" line in any case; before, all seven had one (observed) |
| F4 | `test_every_style_value_of_the_tree_is_emitted`, written by a separate session | 15 values removed from `compiler.py` and `cells.py` in turn: the test fails for each (observed) |
| F5 | `test_image_source_is_looked_up_by_the_displayed_node` removed | the raw-row test and `test_convert_document_dsl.py` still cover it |
| F6 | `[differs]` parameter removed | the test above it in the file covers a fill that differs |
| F7 | Footer links' drift in the report and the ledger | Pixel columns of `reference_1x.png`: 44, 145, 238, 331. Text boxes in the pinned image: 44, 140, 230, 319 (observed) |
| F8 | Start command in the runner's docstring, `--help` and error, `make help` and the report | `MAIZZLE_BUILDER_URL` set to an unused port: the runner ends with the start command and exit code 2 (observed) |

`make dsl-spike-score` after the fixes: the same 15 scores as the report's table (observed).

## Found while fixing F1, and fixed with it

Skipping the clean-up alone would not have made the stored email match the scored one. All three are in the same import step.

- **The contrast step painted dark fills white.** Its pattern for dark text, `color:#000000`, also matched inside
  `background-color:#000000`. maap's black footer and seven dark buttons went white, with white text on them. This is
  older than this change and hits the default path too (observed on `8b0b92ec`).
- **It judged an Outlook button's label by the band behind it, not by the button's `fillcolor`.** Case 7's black label went
  white on a white fill, and case 9's went white on orange, on both paths.
- **The MJML templates write headings as `<h1>` to `<h3>`.** Without the clean-up those would stay and enlarge the text, so
  the import still drops the heading tags. The templates are unchanged.

## Retired claims

`git grep -n 'position="head"\|validation issue\|none of the seven cases has the shape\|apart from the substituted fonts\.'`
over `docs`, `.agents` and `.claude/reports`: no claim is left, only lines that say the attribute was removed, and three
older plans on other subjects. The pull request text was updated with the same changes.
