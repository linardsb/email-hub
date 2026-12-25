# Plan: readable button labels for pale-primary brands without `cta_text` (#600)

Loop: **R-PIV** (bug). Root cause from the plan stage, written down and built by the build stage. Follow-up from #574 (PR #591).

## Root cause analysis

1. Labels are white on a pale button: the palette step repaints the button's `background-color: #e84e0f` (`cta` default) with the primary, but the label's `color: #ffffff` (`cta_text` default) has no client colour, so the role loop skips it (`assembler.py:218-223` at 2389ae41).
2. `#ffffff` never enters the palette step's search, so the label is not judged on its new background.
3. The sweep and `BrandRepair` call `readable_text_color(own, brand, ...)` (`assembler.py:554`, `brand.py:127`), which only chooses between own and brand (`color.py:92-97`). Both are white or pale, so the better of two unreadable colours is still white.
4. **Root cause:** the shared helper has no fallback for text whose background a repaint made unreadable, and the palette step does not judge text defaults that lack a client colour.

## Shape

One owner per fact, no new rule beside them.

| Fact | Owner | Readers |
|---|---|---|
| The colour a text takes on its final background, with a black/white fallback when a repaint made it read worse than written | `readable_text_color` (`app/shared/color.py`) | `_apply_palette_replacement`, `_brand_color_sweep` (`assembler.py`), `BrandRepair._repair_colors` (`brand.py`) |
| The backgrounds behind each text colour, as written and as shown after the stage | `text_backgrounds` (`app/shared/color.py`) | the same three |

## Changes

| File | Change |
|---|---|
| `app/shared/color.py` | `text_backgrounds` returns `(written, shown)` pairs. `readable_text_color` takes those pairs: brand if readable on shown; else the better of brand and own if it meets `min(3.0, own's contrast as written)`; else black or white, whichever reads better on shown |
| `app/shared/color.py` (round 2) | `text_backgrounds` parses elements in Outlook-only conditional comments as Outlook shows them (markers blanked, offsets kept) and counts VML `fillcolor` as a painted background, so the VML button label is judged on its repainted roundrect |
| `app/ai/agents/scaffolder/assembler.py` | `_apply_palette_replacement` maps each text default without a client colour to itself, after the role loop, so it is judged. The `rgb()` freeze applies only when the text keeps its own readable colour; a fallback is written as hex so the sweep and `BrandRepair` can move it to a readable brand colour |
| `app/qa_engine/repair/brand.py` | Type of `_replace_color`'s backgrounds parameter only |
| `.claude/docs/design-system-guide.md` | The shared-rule paragraph describes the fallback |

## Tests (each fails before the fix)

| Test | Proves |
|---|---|
| `app/shared/tests/test_color.py` (new) | The black/white fallback and the (written, shown) pairs, directly. `test_off_palette_text_stays_when_the_palette_would_hide_it` covers the bar |
| `test_assembler_precompiled.py::test_pale_primary_without_cta_text_keeps_button_labels_readable` | Every white label on a painted button reads at least 3:1 in all library templates, assembled and repaired |
| `test_constraint_injection.py` (LLM-token path) | The palette step alone fixes the label where no sweep or repair runs |
| `app/components/tests/test_component_tokens.py::test_outlook_button_label_reads_on_a_pale_primary` | The `cta-button` component's VML label ends the same readable colour as its web label |
| `test_brand_repair.py` | Text that `BrandRepair`'s repaint makes unreadable ends readable |

`test_off_palette_text_stays_when_the_palette_would_hide_it` stays untouched: it guards that template text is not rewritten.

## Not doing

- The template's own `#999999` muted text on white (below 3:1 as written) stays.
- No derived `cta_text` default in `resolve_color_map`: that would be a second owner of readability.
- Dark-mode roles and CSS, the #591 compiler, and the `if not defaults_re` early return stay as they are.

## Gates

`make check-full`, then `git diff` (lint rewrites); `make eval-golden`; restore `skill-versions.yaml` dates.
