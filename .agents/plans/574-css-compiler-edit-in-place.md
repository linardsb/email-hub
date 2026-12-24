# Plan: CSS compiler edits CSS in place (#574, closes #573)

Loop: **R-PIV** (bug). Written by the plan stage, committed by the build stage. Deviations found while building are at the end.

## Root cause analysis

| | Value | Reason |
|---|---|---|
| Severity | High | All 15 library templates, no flag, on the main generation path |
| Complexity | Medium | One package plus one line in the assembler; output of every template changes |
| Confidence | High | Reproduced on 34df72ee; a scratch prototype matched the source in Chromium on 29 of 29 files |

1. Fonts, colours and sizes are lost because the `style` attribute closes early or starts with `.` (`compiler.py:254`, `:308` at 34df72ee).
2. `_process_css_block` rebuilds the whole text: it wraps, runs Lightning CSS, unwraps, splits on `;` and `:`, and joins again, although almost no declaration needs changing.
3. The rebuild has no idea of quotes, rules or nesting. The same is true of `_INLINE_STYLE_RE`, `expand_shorthands`, `parse_css_rules`, `inline_styles` and the split on `}` in `compile()`.
4. **Root cause:** the compiler re-serialises CSS it does not understand, instead of editing only the declarations that change.

Original behaviour, not a regression: 6152af73 (2026-03-17). 49b01d35 (2026-03-24) added the `.__dummy` wrapper, which is #573.

**#573 is confirmed**: every inline style in all 29 files starts with `.` at 34df72ee.

**Wider effect than the issue says.** `TemplateAssembler` applies the brand by searching for the template's default values as exact text (`assembler.py:212`, `:255`). Lightning CSS turns `#444444` into `#444` and drops font quotes, so those searches find nothing. Assembling with brand tokens at 34df72ee swaps 0 of 1 body fonts in all 15 templates and about half the colours. **So values must stay byte-for-byte as written.**

## Decisions

- **D1. Lightning CSS leaves the Python compiler.** No setting meets the acceptance (0.3.2): it emits `width<=600px`, or with older targets expands `color-scheme` into variables plus an extra `@media`; it rejects `@media screen yahoo` (accordion golden); it drops fallback pairs such as `color:red;color:rgba()`.
- **D2. Nesting and range syntax are not acceptable for the target clients, and the compiler never writes them.** Authored text passes through as written.
- **D3. Inlining must not switch off a surviving rule.** If a rule kept in `<style>` sets a property family, inlining that family elsewhere would beat it, so such declarations stay in their rule.
- **D4. Specificity is a small local function.** `cssselect` only arrives through a dev package.

## Changes

| File | Change |
|---|---|
| `app/email_engine/css_compiler/scanner.py` (new) | The only place that knows CSS text structure. Comments, quoted strings, `{{ }}`, `{% %}`, entities and `( )` contents are opaque; an unterminated one is ordinary text. Provides `statements`, `declarations`, `rewrite_declarations`, `split_top_level`, `is_balanced`, `collapse`. Linear walk, no recursion (`py/polynomial-redos`, untrusted input). |
| `compiler.py` | One pass over the document: HTML comments untouched (protects MSO), `<style>` rewritten and collapsed in place, `style` attributes rewritten in place with the author's quote. One `_transform_declaration`. An unbalanced block is left as written and gives the only warning there is. |
| `inliner.py` | `inline_styles(html) -> str` reads the document's own `<style>` elements. At-rules, nested rules, elements with other attributes than `type`, unbalanced blocks and selectors with non-structural pseudo-classes or no match stay. Declarations are written by (specificity, source order), then the element's own style last. |
| `shorthand.py` | `expand_declaration` is public to the package; tokens split with `split_top_level`; unrecognised values are not expanded; `!important` goes on every longhand. |
| `app/ai/agents/scaffolder/assembler.py` | `_apply_font_replacement` writes the client stack with `'` instead of `"`, or it would close the attribute. |
| `pyproject.toml`, `uv.lock` | `lightningcss` leaves. The sidecar's npm package stays. |
| Docs | `css_compiler/__init__.py`, `css_optimize` description, `docs/ARCHITECTURE.md`, `.claude/docs/qa-engine-guide.md`, `.claude/docs/architecture-deep-dive.md`. |

## Tests: written first, by someone other than the builder

New `test_css_scanner.py`, plus additions to `test_css_compiler.py`, `test_pipeline_equivalence.py`, `test_precompiler.py` and an assembler test:

1. #573: no `style` value starts with `.`; the first declaration survives.
2. Quotes: `"...'Segoe UI'..."`, `'..."Segoe UI"...'`, `&quot;Segoe UI&quot;`, and `;` inside a quoted name.
3. `:root`, `.btn:hover` and `[data-ogsc] .x` survive both methods.
4. `@media (prefers-color-scheme: dark) { .a {...} .b { font-size: 30px } }`: both rules stay inside, `.b` gets no inline 30px.
5. `!important`, `calc()`, `linear-gradient()` and a `url(data:...;...)` value survive.
6. An MSO block with `style=` and `display:flex` inside is byte-identical.
7. `{% if x %}border-bottom: 1px solid #eee;{% endif %}` in a `style` attribute keeps both tags.
8. Removal and conversion in a rule, inside `@media` and inline, with `!important` kept, using real ontology ids (`outlook_2019_win`, `gmail_web`).
9. Inlining: a later rule wins a tie, higher specificity wins, existing inline wins, and both D3 `.btn` cases (normal and `!important`).
10. An unbalanced block is unchanged and gives one warning.
11. Corpus, 15 library and 14 golden files, both methods: no warnings, equal brace counts, equal `@media` count, counted inside `<style>` elements only.
12. Corpus, `optimize_css()`: every `style` attribute equals the source when nothing was removed or converted; a second run changes nothing.
13. Through the real registry and `TemplateAssembler`, for all 15: brand colours and body font appear as often as when assembling from `template.html`. A brand font with `"` leaves the attribute intact.

Tests of deleted functions move, they are not dropped:

| At 34df72ee in `TestInliner` | Becomes |
|---|---|
| `test_extract_styles_*` (3) | the same assertions on `optimize_css()` |
| `test_parse_css_rules_*` (2), `test_inline_styles_at_rules_in_parse` | the same assertions on `scanner.statements` |
| `test_inline_styles_*` (basic, merges, precedence) | the same documents and assertions, with the rules in a `<style>` |

## Browser proof: once, not in the default test run

Compare all computed styles per element with the installed Playwright over the 29 files at 800px light, 800px dark and 375px light. Stub images with a fixed PNG. Compare `optimize_css()` with the source, and `compile()` with `sanitize_html_xss(str(BeautifulSoup(source)))`.

## Gates

`make check-full`, then `git diff`; `make eval-golden`; `make eval-check`; `make bench`.

## Not doing

`app/templates/upload/font_optimizer.py:20` (same quote regex); #575; default target ids missing from the ontology; `conversions.py` rules; `sanitize_html_xss`; the Node sidecar's `optimizeCss`; other `split(";")` parsers outside this package; duplicate `class` attributes; a browser test in the default pytest run.

## Risks

- **Visible change in generated emails:** client colours and fonts now reach library templates where they silently did not.
- Golden files are up to about 5% larger than Lightning's output (`derived` from prototype sizes).

## Deviations found while building

- **D3 also covers `!important`.** The plan guarded only against kept rules without `!important`. An inlined `!important` beats a kept `!important` too: `.btn{background:#00f !important}` with a dark-mode `@media{.btn{background:#f00 !important}}` would never go dark. Normal and important declarations are now guarded separately.
- **A selector that matches nothing only guards when it could still apply.** `td, th {...}` in a document without `th` would otherwise keep its declarations out of every `td`. `[data-ogsc] .x` still guards, because its last part matches an element.
- **A `<style>` with template code (`{{`, `{%`, `<%`, `%%`) is kept whole.** A rule inside `{% if %}` must not be inlined for everyone.
- **`collapse` keeps a newline as a newline.** A stray quote ends at its line; joining lines would let it swallow later rules.
- **`test_precompiler.py` needed no addition.** The assembler test covers the precompiled templates through the real registry.
- **Known limit, as planned:** rules in an MSO comment's `<style>` do not guard, so in Outlook an inlined declaration beats them. Every library template sets a fallback font there, so guarding would stop fonts from being inlined at all.
- **`_apply_palette_replacement` decides by CSS property when roles share a default.** Keeping `#ffffff` as written let `background` reach button text in all 15 library templates. `background` now never colours text, `cta_text` only colours text, and one pass keeps a role from recolouring another role's result.
- **Tests dropped after the test check** because another test already fails with them, or because they could not fail: the three moved `extract_styles` tests, one own-style precedence case, the selector-list position test and the second-run corpus test.
- **A brand colour is only written onto text it can be read in.** Once brand colours reached the library templates, a dark brand's white headings and a three-colour brand's white footer landed on a page that stays white. `readable_text_color()` in `app/shared/color.py` keeps the template's colour below 3:1 on the background painted behind the text, taken as the last colour step leaves it. The palette replacement, the sweep and `BrandRepair` all use it: `BrandRepair` runs later and would move `#999999` to white again. The sweep no longer adds white and black to the brand's palette: `BrandRepair` does not, so it repainted panels after their text was judged.
- **A text that refused the brand's colour is out of reach for later steps.** With a pale primary the palette replacement kept `#e84e0f`, and then the sweep gave it the brand's text colour, which `.dark-bg` gets as well: invisible in dark mode. The kept colour is now written as `rgb()`, which the sweep and `BrandRepair` do not match. A `data-` marker does not work: the sanitizer between the two removes it. Where the template's colour is unreadable too, on a panel in the brand's colour, the sweep may still pick a brand colour that can be read.
- **Four pale panels got `class="dark-bg"`** in `announcement_company.html` and `announcement_product.html`. The #573 fault had dropped their background, which hid that their text turns light in dark mode and they do not. The compiler is unchanged.
