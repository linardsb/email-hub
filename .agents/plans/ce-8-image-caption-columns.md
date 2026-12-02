# Feature: image-over-caption columns render a real `<img>`, and `_outer` stops painting overlays and buttons (CE-8, #426)

The following plan should be complete, but validate documentation, codebase patterns and task sanity before you start implementing. Pay attention to the names of existing utils, types and models, and import from the right files.

Base: origin/main `34da3dc7` (observed: `git fetch` + `git log -1 origin/main`, 2026-12-02). All base `file:line` refs below were read at that head; the issue's refs (`component_matcher.py:279/282`, `component_renderer.py:1411`, `:552-570`) are from `da8dbd86` and have moved. Branch: `feat/ce-8-image-caption-columns`, cut from `origin/main` (the main checkout carries uncommitted `skill-versions.yaml` stamps; never branch from or stage them).

**One-pass confidence: 10/10.** The change was built and measured in a throwaway spike before this plan was finalised, with separated roles: one agent wrote the tests RED-first, another built the source without touching them (checksum-pinned), a third verified every gate from primary sources, and a fresh code-reviewer read the diff blind. Every behaviour, gate row, A3 figure, screenshot, mutation outcome and test count below is observed on the spike (S-table). Every risk the first draft carried was either fixed in the spike and measured, or found to predate this ticket and ledgered. The two judgement calls the spike surfaced (image width F8, A3 band trades) were ratified by the user. No step depends on an unmeasured assumption.

**Reference implementation:** `.tmpscratch/ce8/spike.diff` (gitignored, main checkout; binary-safe; written in S20). Worktree `.tmpscratch/ce8-spike` (detached; WIP commits `73a0dae4` → `f5e8ee7e` → `122c3652` → `56a27c38`, on `34da3dc7`; its `.venv` is an untracked symlink, never commit it). Artefacts in `.tmpscratch/ce8/` (ART): `base_run.txt` (base gate rows + base A3 c5), `cap_base/`, `cap_head2/`, `r2_byte_audit.txt`, `r2_after_run.txt`, `r2_mutations.md`, `r2_A_*`/`r2_B_*` (screenshots, scores), `r2_tree.txt`, `r2_outer_reach.txt`, `r2_gate_*.txt`, `r2_cf_*.txt`, `pinned.sh`, `r2_mutate.py`, `r2_shots.py`, `outer_reach.py`, `tests_frozen3.py`. Three paths in the diff are **reference only, never applied**: `data/debug/5/expected.html` and `data/debug/reframe/expected.html` (T4 regenerates them; the diff copy is the comparison target) and anything under `data/debug/fidelity_baseline.json` (the spike's restamps were rehearsals and reverted; T7 is the only stamp).

## Decisions ratified by the user (2026-12-02, planning chat)

| # | Decision | Effect |
|---|---|---|
| D1 | Route to `td` + column row builders | No new seed, manifest row or conformance surface; `attr` fill (CE-9 precedent) |
| D2 | `_outer` fix covers both wrong shapes | Overlay under a `background-image` table, and CTA chrome. Renderer rule, no seed edit |
| D3 | Plan first, then (on "increase confidence to 10") a measured spike | This plan is a port of that spike |
| D4 | **F8 = variant A**: column-filling image keeps `width:100%` (fills the 296/295px peel cell on web), `width="272"` for Outlook | Gate s2/s4 0.9639/0.9831 vs B 0.8874/0.9258; matches the hand build; 375px stack fills the width (S9, S10) |
| D5 | **Case-5 A3 band trades ratified** for the re-stamp | Bands below the row shift down 32px: [5] −0.247, [6] −0.072, [9] −0.060; gains [7] +0.144, [11–13] +0.059; full 0.866 → 0.8614 (S8) |

## Evidence

### Planning probes (observed 2026-12-02 at `34da3dc7`; method `load_structure_from_json` → `EmailDesignDocument.from_legacy` → `DesignConverterService().convert_document` with a `match_all` spy, as `scripts/snapshot-capture.py:66-71`, `DESIGN_SYNC__SECTION_CACHE_ENABLED=false`)

| # | Question | Result |
|---|---|---|
| E1 | maap two-up in Figma | Peel row `2833:1641:r0`: columns `2833:1643` (Loam), `2833:1650` (Opal), each 272 × 388.61, plus a spacer column. Each = image frame `2833:1644` → IMAGE `2833:1645` 272 × 362.61, then text frame `2833:1646` → TEXT "MAAP x KASK Protone Icon Loam", Courier New 12px, line-height 13.59, `#000000`, left. No buttons |
| E2 | Types and slugs | Both typed `HERO` (0.5) → `_match_by_type` HERO arm (`component_matcher.py:290-299`) → `hero-block` 1.0 |
| E3 | Loss point | `hero-block` paints the image as CSS `background-image` + 600 × 300 `v:rect` (`hero-block.html:3,7`). The `_outer` `#FFFFFF` goes through the legacy branch (`component_renderer.py:1550-1561`) whose `_replace_first_css_prop` (`:1662-1665`) hits `.hero-overlay`'s `rgba(0,0,0,0.4)`; the white overlay covers the image |
| E4 | Peel-row cells | `render_peel_row` (`component_renderer.py:900`) ghost cells 296 / 9 / 295; the `v:rect` is 600px in a 296px cell |
| E7 | Legacy `_outer` hits over cases 5–10 | Outer table, `*-bg` class cell, or no match (RC-F2 insert). Only wrong target: `hero-block` overlay. (Reframe was missed here; see S4) |
| E8 | Seed census (no `_outer` class; first `background-color` on neither the first visible presentation table nor a `_BG_CLASSES` element) | 21 seeds; D2 shapes: overlay (`hero-block`, `video-placeholder-overlay`), CTA chrome (`cta-button`, `hero-split`, `hero-asymmetric`, `hero-asymmetric-reverse`, `hero-video`, `product-grid`, `video-placeholder-inline`) |
| E9 | Background-image seeds | `hero-block`, `hotspot`, `image-swap`, `video-placeholder-overlay`, `vml-bg` |
| E10 | Caption order | `child_content_groups` = `[('2833:1644', ('2833:1645',)), ('2833:1646', ('2833:1647',))]`, image group first |
| E11 | Geometry | Gap = 388.61 − 362.61 − 13.59 = 12.41 → 12px (derived; `_icon_label_gap`, `component_matcher.py:1421-1437`) |
| E12 | Assets | `data/debug/5/assets/2833_1645.png`, `_1652.png` tracked; 544 × 726 px (PIL) |
| E14 | Gate baseline | `2833:1643` 0.6528, `2833:1650` 0.8291 (`fidelity_baseline.json`, and `base_run.txt`) |
| E16 | Hand build | `maap/manual_component_build.html:221-247`: `column-layout-2`, `<img width:100%>` then caption |
| E17 | A3 reference PNGs | Only case 5 has `visual_design.png` on this machine (cases 6–10, reframe: "NO reference PNG", `base_run.txt`). Non-target A3 is covered by byte identity + the per-section gate (all 7 cases, `data/debug/<case>/reference_1x.png`) |
| E18 | Local Playwright | Browser missing after #515 (`BrowserType.launch: Executable doesn't exist`); every render goes through the pinned image (`.tmpscratch/ce8/pinned.sh`, mirrors `Makefile:173-178`) |

### Spike (observed 2026-12-02; worktree `.tmpscratch/ce8-spike`)

| # | What | Result |
|---|---|---|
| S1 | RED round 1 (test author, stubs only) | 16 failed on assertions, 24 passed, 0 errors (`red.txt`) |
| S2 | Fresh code-review of build round 1 (code-reviewer, blind) | High 0, Med 3, Low 3. F1 route ignored section type; F2 no-groups declined (bug class survives); F3 all-seed test used unfilled seeds; F4 colour as regex template; F5 duplicated regex; F6 landing assertions on 5/9 seeds only. All fixed in round 2 except F4's pre-existing `_upsert_style_decl` (escaped input, unchanged helper, noted) |
| S3 | RED round 2 (new tests for F1/F2/F3/F6/M11/M12) | 4 failed on assertions (`TestRouteScope`), 19 new guards green (`red2.txt`); builder round 2 → 63 passed, sha unchanged |
| S4 | Reframe (verifier round 1) | Active snapshot case; renders `cta-button` twice; the CTA-chrome arm fires 2× (0× on base). Base: `_outer` painted the button `#FFFFFF`, a later `_cta` override restored `#FFBAF3`/`#06D5FF`; head: button untouched, outer table gets `#FFFFFF`. Reframe becomes a target case (diff = intended fix) |
| S5 | Byte audit r2 (`r2_byte_audit.txt`) | Cases 6–10: 0 lines. c5: 48 lines, inside section_2 (lines 160–184) and section_4 (206–230). Reframe: 4 lines (462, 595: `<table data-component-name="mj-wrapper" … border="0">` gains `style="background-color:#FFFFFF;" bgcolor="#FFFFFF"`) |
| S6 | c5 counts before → after | `width="272"` 0→2; `padding:12px 0 0` 0→2; `Component: hero-block` 2→0; `v:rect` in the peel-row block 2→0 |
| S7 | Gates r2 (`r2_gate_*.txt`, `r2_cf_*.txt`) | `make snapshot-test` 38 passed; ladder 7 passed, `ladder_snapshot.json` diff empty; `TestCommittedFixtures` + `test_jev_shadow_state.py` + `test_content_checks.py` green; `make golden-conformance` 26 passed / 9 skipped; `make lint-numeric`, `make types` (pyright 0 errors), ruff check/format clean; design_sync + components 3859 passed; `make test` 9375 passed / 0 failed; `make fidelity-gate` 8 passed; `security-check migration-lint validate-overlays flag-audit check-env-drift` exit 0 (flag-audit 26 pre-existing warnings) |
| S8 | CE-1 gate rows, variant A (`r2_after_run.txt` vs `base_run.txt`, 92 rows) | Moved: 5 `2833:1643` s2 0.6528→0.9639; 5 `2833:1650` s4 0.8291→0.9831; 5 `2833:1697` s9 0.7644→0.7645. Every other row in all 7 cases +0.0000; reframe flat. Verdict PASS (margin 0.005). A3 c5 full 0.866→0.8614, min 0.6644→0.6718, median 0.8851→0.8734; bands [5] −0.247, [6] −0.072, [9] −0.060, [2]/[4] −0.030, [7] +0.144, [11–13] +0.059 (D5) |
| S9 | Variant B (`max-width:272px`, measured then reverted) | s2/s4/s9 0.8874/0.9258/0.7644; s5 −0.0021, s6 +0.0020; A3 full/min/median 0.8641/0.6746/0.8752; row 389px; 375px image 272 wide, left-aligned, ~103px empty. Rejected (D4) |
| S10 | Screenshots A (`r2_A_c5_{600,375}_{full,peelrow}.png`) | 600: both helmets side by side, caption under each; images 296×395.0 / 295×393.7; peel row 421.0px tall (derived ≈420.6: 394.6 + 12 + 14). 375: clean stack, 375×500.5 each; `scrollWidth` 375 |
| S11 | `_outer` reach (`r2_outer_reach.txt`) | Skip arm: 0 firings on cases 5–10, 2 on reframe (both `cta-button`) |
| S12 | Tree path (`r2_tree.txt`) | c5 head compiles, no fallback (one `<img>` each for `2833:1645`/`2833:1652`, both captions). c5 base fell back: `slot 'hero_image' not defined for component 'hero-block'`. Reframe falls back on base and head: `Unsafe URL scheme in button href: '#'` |
| S13 | Restamp rehearsal (reverted) | Stamp names the WIP head; `fidelity_baseline.json` +11/−3 (s2, s4, s9); check after passes |
| S14 | Mutations r2 + r3 (`r2_mutations.md`, S20) | See T6 table; 15 of 15 caught after round 3 |
| S15 | Adversarial checks | CTA slot pattern matches `cta_text`, `cta_url`, `primary_/secondary_cta_*`, `product_N_cta`; no false positive. Surface-table exemption affects only `announcement-bar`. Predicate True set over all seeds = the 9 D2 seeds |
| S16 | Pruned CTA (test author, r2) | When a D2 hero's button is pruned (no CTA fill), the emptied button cell still takes the section colour, as on base. Low impact; ledgered (T8) |
| S17 | Spike size | matcher +119/−2 (incl. stubs), renderer +78/−2, tests +680 (r2); `git diff --stat 34da3dc7 HEAD` |
| S20 | Round 3 (verifier, head `56a27c38`) | Test file sha256 `f447185b…077a` (`tests3.sha256`); 65 passed (`r3_green.txt`). M10 over the new file + `test_icon_label_columns.py`: 1 failed (`[caption-in-no-group]`), 102 passed; sources `cmp`-identical after (`r3_mutations.md`). `spike.diff` (`34da3dc7..56a27c38`): 5 files, +908/−34 (matcher +119, renderer +78, tests +693, c5 48 lines, reframe 4). `git apply --check --binary --exclude='data/debug/*'` on the main checkout: exit 0 |

## Feature Description

A column holding an image above a short caption (maap's helmets) renders as a background-image hero with a white overlay on top: the image is invisible and the Outlook VML is 600px wide in a 296px cell. This ticket routes such columns, when the type heuristic would pick a background-image seed, to a column cell with a real `<img>` (Outlook width stamped) and the caption at the design gap. It also stops the `_outer` section colour, on seeds without an `_outer` class, from landing on an overlay cell or CTA chrome; it lands on the outer table instead.

## User Story

As a marketer converting a Figma email
I want a row of image-with-caption columns to show the images with their captions
So that product tiles do not render as white boxes with a caption

## Problem Statement

- `_match_by_type` sends a HERO-typed peel member with an image and text to `hero-block` (E2), a background-image seed inside a 296px cell (E4).
- On seeds without `_outer`, the legacy `_outer` branch writes the first `background-color` in the block (E3), which in 9 seeds is an overlay or a button (E8). Corpus reach: c5 (via `hero-block`, removed by the route) and reframe (via `cta-button`, S4).

## Solution Statement

Port the spike. Matcher: `_BG_IMAGE_SLUGS` (checked), `_is_image_caption_column` + `_image_precedes_captions` + `_fills_image_caption_column`, `outlook_width` kwarg on `_column_image_row`, a `match_section` branch that replaces a bg-image slug, and a VLM guard. Renderer: `_first_bg_is_overlay_or_cta` + `_upsert_first_table_bg_color` and a new `elif` in the legacy `_outer` branch. Regenerate c5 and reframe, re-stamp c5 (D5), ledger.

## Out of Scope / Non-Goals

- Not changing classification, the peel, section counts or the ladder.
- Not routing a peel member with a button, two images, or three or more texts (they keep today's slug; ledger `ce-8-peel-member-bg-image-seed-other-shapes`).
- Not editing any seed. `hero-block.html:3`'s 600px `v:rect` stays for full-width heroes; it leaves column cells (S6).
- Not fixing `full-width-image`'s 600px MSO ghost in 200px peel cells (c5 idx 11–13; ledger).
- Not fixing the peel-row composer scaling 552 → 600 (the cause of the 296 vs 272 width; ledger `phase-53g-band-item-spacing-defaults-vs-wrapper-padding`).
- Not changing the 12 census seeds outside D2 (S15) or `_upsert_style_decl` (S2 F4).
- Not updating `data/debug/jev_shadow_labels.yaml` (frozen #413 measurement read only by `scripts/jev_shadow_report.py`; `test_jev_shadow_state.py` asserts texts/images, not slugs: green, S7).

## Feature Metadata

**Feature Type**: Bug Fix
**Estimated Complexity**: Low (spike-proven port)
**Primary Systems Affected**: `app/design_sync/component_matcher.py`, `app/design_sync/component_renderer.py`; c5 and reframe baselines; `fidelity_baseline.json`
**Dependencies**: none new

## Related Work

**Implements**: #426 (CE-8) · **Epic**: #439, slices `.agents/plans/converter-epic-slices.md:142-149`. CE-1 #419 and CE-3 #421 closed.

**Back-references**: `.agents/plans/ce-9-nav-columns-not-cta.md` (spike-port shape, `attr` fill, geometry gap, re-stamp ordering); `.agents/plans/ce-1-fidelity-baseline-gate.md`; `.agents/plans/ce-3-corpus-refresh.md` (reframe live case; stamp-commit precedent).

**Forward-references**: (none yet)

**Parallel tickets on the same files**: none open (`gh pr list --state open` empty, 2026-12-02).

## Risks and how each is closed

| # | Risk | Closed by | Evidence |
|---|---|---|---|
| R1 | Row taller than design shifts bands below | D4/D5 ratified; root cause is the pre-existing composer scaling (ledgered) | S8, S9, S10 |
| R2 | `_outer` rule regresses surface seeds | Arms limited to the two D2 shapes + surface-table exemption; all-seed frozen-legacy test (raw and rendered) | S5, S11, S15; M9, M11 |
| R3 | Outlook draws the 544px asset at natural width | `outlook_width=True` → `width="272"` | S6; M3 |
| R4 | Tree path strips the `<img>` | `slot_type="attr"` | S12; M6 |
| R5 | VLM picks a bg-image seed for a peel member | Guard in `match_section_with_vlm_fallback` | M5 |
| R6 | Route fires outside the bug class (CONTENT/HEADER peel columns) | Route only replaces a `_BG_IMAGE_SLUGS` slug (S2 F1) | M13 |
| R7 | Sections without content groups keep `hero-block` | No groups → images-first assumed (S2 F2); shared group read via `content_order` | M14, M15 |
| R8 | Reframe snapshot red | Reframe is a target; regenerated in T4 | S4, S5, S7 |
| R9 | Images still invisible (issue's wrong-if) | Did not occur | S10 |
| R10 | Unpinned conditions | 15/15 mutations caught after round 3 | S14, S20 |
| R11 | Local Playwright missing | All renders through `pinned.sh` / `make fidelity-*` | E18 |

## Deferred Items Touching This Plan

| id | match | decision | why |
|----|-------|----------|-----|
| `ce-9-tree-path-corpus-compile-fallback` | names `hero-block` (c5 leg) | **close the c5 leg** (note; entry stays open for 6, 9, reframe) | S12: c5 compiles on the head |
| `phase-53g-band-item-spacing-defaults-vs-wrapper-padding` | peel composer | carry forward + note | The 552 → 600 scaling is why the image renders 296 wide (S10) |
| `phase-53g-g9-img-not-rescaled-with-column` | `<img>` in a column | avoid + note | Peel cells now carry a stamped `width="272"` < cell width |
| `ce-9-peel-row-fixed-width-wrap` | `render_peel_row` | avoid | 296+9+295 = 600 (derived, E4) |
| `phase-53f-decorative-image-flag` | `_column_image_row` | avoid | Default output byte-identical (S5) |
| `phase-53g6-card-tree-path-text-only` | `td` content shape | carry forward | Unchanged |
| `phase-53g-g3-template-cta-padding-uncovered` | CTA templates | avoid | Only where the section colour lands changes |
| `phase-53-a2-advisory-section-gate`, `phase-53-d3-mammut-below-candidate-undercount` | peel | avoid | Ladder unchanged (S7) |
| `phase-53f-eyebrow-partial-padding-cell-theft`, `phase-53g-g4-general-sub-template-recursion`, `phase-53g-g5-pill-white-on-light-latent`, `phase-53g-g7-per-side-stroke-capture`, `phase-53g-g11-contentgroup-column-divider-gap`, `phase-53g-t1-social-non-icon-images-as-icons`, `phase-53g-t1-tree-path-social-label-default`, `ce-9-c6-mobile-page-overflow`, `ce-10-cta-icon-not-rendered`, `ce-10-unnamed-button-icon-not-exported` | file-level refs | avoid | Different functions |

New entries (T8): `ce-8-peel-member-bg-image-seed-other-shapes`, `ce-8-full-width-image-600-ghost-in-peel-cell`, `ce-8-caption-gap-assumes-one-line`, `ce-8-pruned-cta-cell-takes-section-colour`. Grep used (2026-12-02): `status == "deferred"` entries containing `component_matcher`, `component_renderer`, `hero-block`, `_outer`, `peel`, `data/debug/5`, `caption`, `overlay`, `td.html`.

---

## CONTEXT REFERENCES

### Relevant Codebase Files (read before implementing)

- Base: `app/design_sync/component_matcher.py:101-152` (`match_section`), `:179-254` (VLM fallback), `:272-299` (`_match_by_type`), `:767` (`_column_text_row`), `:984-1015` (`_column_image_row`), `:1352-1437` (CE-9 tile helpers); `app/design_sync/component_renderer.py:607-648` (`_BG_CLASSES`, `_OUTER_*`), `:1530-1575` (`_apply_token_overrides`), `:1814-1842` (`_insert_first_table_bg_color`).
- Spike head (where the port lands): matcher `:141-152` (route), `:256` (VLM guard), `:1006-1022` (`outlook_width`), `:1461` (`_BG_IMAGE_SLUGS`), `:1472` (`_is_image_caption_column`), `:1497` (`_image_precedes_captions`), `:1533` (`_fills_image_caption_column`); renderer `:653-659` (`_CTA_BTN_CLASS_RE`, `_CTA_SLOT_RE`, `_FIRST_VISIBLE_TABLE_RE`), `:724` (`_first_bg_is_overlay_or_cta`), `:1596` (new `elif`), `:1891` (F5 reuse), `:1893` (`_upsert_first_table_bg_color`).
- `app/design_sync/tree_bridge.py:170-208`; `app/design_sync/tests/test_icon_label_columns.py` (sibling tests); `.claude/skills/converter-fix/SKILL.md`; `docs/fidelity-gate.md`.

### New Files to Create

- `app/design_sync/tests/test_image_caption_columns.py` (65 tests, from `spike.diff`).
- `.claude/reports/ce-8-image-caption-columns-report.md` (T9).

### Patterns to Follow

- CE-9 route shape (`component_matcher.py:126-135`); `attr` fill; no new numeric literals (`_ICON_MAX_WIDTH_PX` reused).
- Checked sets: `_BG_IMAGE_SLUGS` asserted equal to seeds matching `background-image\s*:|<v:fill\b|<v:image\b` (catches `hotspot`/`image-swap` `<style>` blocks); D2 seed set asserted as the changed set of a frozen-legacy comparison over every seed without `_outer`.
- Regexes module-level; colour values into `re.sub` via function replacement.

---

## STEP-BY-STEP TASKS

### T1 SETUP branch and base

- **IMPLEMENT**: `git fetch origin && git switch -c feat/ce-8-image-caption-columns origin/main`. If `origin/main` ≠ `34da3dc7`, `git diff --stat 34da3dc7 origin/main -- app/design_sync/ app/components/ data/debug/ email-templates/components/`; stop if any path moved (spike numbers no longer base). Run `/preflight-check .agents/plans/ce-8-image-caption-columns.md`. Held-out check: `gh issue view 423 --json state`; CE-5 was open at planning (2026-12-02), so N/A; if it has landed, run the held-out per-section check before T7 and never tune on it.
- **VALIDATE**: `git log -1 --format=%h origin/main` → `34da3dc7`.
- **SATISFIES**: AC 7.

### T2 CREATE the tests and prove RED

- **IMPLEMENT**: `git apply --include='app/design_sync/tests/*' .tmpscratch/ce8/spike.diff`. Add stubs to `component_matcher.py`: `_BG_IMAGE_SLUGS` (full set, E9), `_is_image_caption_column` → `False`, `_image_precedes_captions` → `True`, `_fills_image_caption_column` → `[]`; renderer untouched.
- **VALIDATE**: `uv run pytest app/design_sync/tests/test_image_caption_columns.py -q -p no:cacheprovider -rA` → **32 failed, 33 passed**, every failure an assertion (observed on the spike with exactly these stubs, `.tmpscratch/ce8/r4_red_final.txt`): routing 4 (node tree, HERO, RouteScope no-groups, same-group image-first), TestCellHtml 4, VLM guard 1, overlay 2, CTA chrome untouched 3, `d2_seeds` 1, CTA lands on surface 4, product-grid anchor 1, TestRenderedOuter 9, c5 corpus invariants 2, c5 tree compile 1. The 33 green are regression guards (non-caption shapes, RouteScope type scope, shared-group/missing-member declines, positive controls, announcement-bar, checked set, non-target corpus invariants). Compare names with `r4_red_final.txt`. `shasum -a 256` equals `.tmpscratch/ce8/tests3.sha256`.
- **SATISFIES**: AC 1–4.

### T3 IMPLEMENT matcher and renderer

- **IMPLEMENT**: revert the stubs, then `git apply --include='app/design_sync/component_matcher.py' --include='app/design_sync/component_renderer.py' .tmpscratch/ce8/spike.diff`. Contents, for review: route in `match_section` after the CE-9 tile branch (`slug in _BG_IMAGE_SLUGS and _is_image_caption_column(section)` → `td`); predicate (peel member, no button, exactly one image with a side > `_ICON_MAX_WIDTH_PX`, 1–2 `_tile_labels` equal to all texts, `_image_precedes_captions`: no groups → True; image and every caption must be in some group; no caption group before the image's group; shared group → image id before caption ids in `content_order`); fill (`_column_image_row(..., outlook_width=True)`, captions via `_column_text_row` with `_icon_label_gap` on the first, `_wrap_column_table`, `slot_type="attr"`); VLM guard; renderer `elif prop == "background-color" and _first_bg_is_overlay_or_cta(result)` → `_upsert_first_table_bg_color` + `_replace_bg_class_color`; F5 reuse.
- **GOTCHA**: `ruff format` before `ruff check --no-fix`; never `ruff --fix` beyond `--select I`.
- **VALIDATE**: new file 65 passed; `uv run pytest app/design_sync/tests/test_icon_label_columns.py app/design_sync/tests/test_component_matcher.py app/design_sync/tests/test_component_renderer.py app/design_sync/tests/test_vml_button_paths.py app/design_sync/tests/test_cta_fidelity.py app/design_sync/tests/test_vlm_classifier.py app/design_sync/tests/test_social_section_content.py -q -p no:cacheprovider` 0 failed (S3: 446 passed); ruff, `make types` 0 errors, `make lint-numeric`; `for f in app/design_sync/component_matcher.py app/design_sync/component_renderer.py; do git -C .tmpscratch/ce8-spike show 56a27c38:$f | diff - $f; done` → empty.
- **SATISFIES**: AC 1–4.

### T4 REGENERATE and AUDIT the baselines

- **IMPLEMENT**: capture 5–10 and reframe to a fresh `.tmpscratch/ce8/cap_port/` (`DESIGN_SYNC__SECTION_CACHE_ENABLED=false uv run python scripts/snapshot-capture.py <case> --output …`; check "Output saved"; reframe via the same `from_legacy` → `convert_document` path `test_snapshot_matches` uses), `diff --ignore-all-space` vs committed; then overwrite c5 and reframe only.
- **GOTCHA**: never `make snapshot-capture`; a whitespace-only c8 diff is known churn, restore it.
- **VALIDATE**: matches S5 exactly (6–10: 0; c5 48 lines in section_2/4; reframe 4 lines at 462/595); new `data/debug/5/expected.html` and `data/debug/reframe/expected.html` equal the spike's (`git -C .tmpscratch/ce8-spike show HEAD:data/debug/5/expected.html | diff - data/debug/5/expected.html`); S6 counts; `make snapshot-test` (38 passed); ladder green and `ladder_snapshot.json` diff empty; `TestCommittedFixtures`, `test_jev_shadow_state.py`, `test_content_checks.py` green; `make golden-conformance`.
- **SATISFIES**: AC 5, 7.

### T5 VERIFY `_outer` reach and tree path

- **IMPLEMENT**: from the repo root, `uv run python .tmpscratch/ce8/outer_reach.py` (spies `_first_bg_is_overlay_or_cta`/`_upsert_first_table_bg_color` over the corpus), `uv run python .tmpscratch/ce8/tree_probe_final.py 5` and `… tree_probe_final.py reframe` (both scripts use cwd as the repo root; observed reproducing on the spike, round 4).
- **VALIDATE**: skip arm 0× on 5–10, 2× on reframe (S11); c5 tree compile, no fallback; reframe falls back on `href '#'` as on base (S12).
- **SATISFIES**: AC 3, 4.

### T6 PROVE the tests by mutation (both halves)

- **IMPLEMENT**: from the repo root, `uv run python .tmpscratch/ce8/r2_mutate.py port_` (cwd = repo under test; snapshots both sources to ART, applies M1–M15, runs the new file plus `test_icon_label_columns.py`, restores, `cmp`; observed reproducing all 15 RED sets on the spike, round 4).

| Mut | Change | RED (observed, spike) | Stays green (by design) |
|---|---|---|---|
| M1 | drop the `match_section` route | 7: routing, c5 invariants ×2, RouteScope ×2, tree compile | `TestOuterTarget` |
| M2 | drop the order check | `[caption-before-image]` | routing |
| M3 | `outlook_width=False` | cell HTML | invariants |
| M4 | gap forced to 0 | gap from geometry, cell HTML | invariants |
| M5 | drop the VLM guard | VLM guard test | corpus invariants (route never reaches the VLM) |
| M6 | `slot_type="text"` | tree keeps img, c5 tree compile | default-path tests |
| M7 | drop the overlay arm | 5 (overlay ×2, RenderedOuter) | positive controls |
| M8 | drop the CTA arm | 16 | positive controls |
| M9 | skip arm on every first match | 8 (surface controls, `d2_seeds`) | — |
| M10 | `return found == text_ids` → `True` | `test_member_missing_from_groups_declines[caption-in-no-group]` (S20) | `[image-in-no-group]` (caught earlier by the `img_i is None` check) |
| M11 | drop the surface-table exemption | `d2_seeds`, `surface_table_holding_cta_is_not_chrome` | — |
| M12 | CTA slot pattern → `data-slot="cta_` | 4 (product-grid ×3, `d2_seeds`) | — |
| M13 | drop the bg-slug condition (route any type) | RouteScope `[content]`, `[header]`, CE-9 `[image-too-big]`, `[height-only-too-big]` | — |
| M14 | no groups → decline | `test_no_content_groups_routes_image_first` | — |
| M15 | ignore shared-group `content_order` | `test_same_group_caption_first_declines` | — |

- **VALIDATE**: each row's RED set matches; both sources `cmp`-identical after; table into the report with both columns.
- **SATISFIES**: AC 8.

### T7 COMMIT WIP, run the gate, re-stamp case 5

- **IMPLEMENT**: `chore(wip):` commit of T2–T6 (the stamp records host HEAD; CE-3/CE-9 precedent, folded by `piv-commit`). `make fidelity-gate` (Colima). `.tmpscratch/ce8/pinned.sh . "uv run python scripts/score-fidelity-cases.py"` (move `.tmpscratch/fidelity/` aside first). Then `make fidelity-restamp CASES="5" REASON="CE-8 #426: image-over-caption columns render <img> cells (user-ratified A3 band trades, 2026-12-02): 2833:1643 0.6528->0.9639, 2833:1650 0.8291->0.9831, 2833:1697 0.7644->0.7645; other case-5 sections +0.0000"` with this run's figures if any differ; `make fidelity-gate` again.
- **GOTCHA**: if any gate row differs from S8 by more than the margin, stop (the port is not the spike). Reframe rows are flat (S8): no reframe stamp.
- **VALIDATE**: gate rows = S8; A3 c5 = S8 (0.8614 / 0.6718 / 0.8734); `git diff --stat -- data/debug/fidelity_baseline.json` ≈ +11/−3 (S13); gate passes after.
- **SATISFIES**: AC 6.

### T8 UPDATE the ledger

- **IMPLEMENT** (`deferred-items` skill): note + c5-leg close on `ce-9-tree-path-corpus-compile-fallback`; notes on `phase-53g-band-item-spacing-defaults-vs-wrapper-padding` (296 vs 272, S10) and `phase-53g-g9-img-not-rescaled-with-column`; new: `ce-8-peel-member-bg-image-seed-other-shapes` (speculative), `ce-8-full-width-image-600-ghost-in-peel-cell` (known-bug, c5 idx 11–13), `ce-8-caption-gap-assumes-one-line` (speculative, (lines − 1) × line-height overstated), `ce-8-pruned-cta-cell-takes-section-colour` (speculative, S16). `introduced_commit: "pending"`.
- **VALIDATE**: `python3 -c "import json;d=open('.agents/deferred-items.json').read();assert json.dumps(json.loads(d),indent=2,ensure_ascii=False)+'\n'==d"`.
- **SATISFIES**: AC 9.

### T9 VISUAL check, report, gate, hand off

- **IMPLEMENT**: from the repo root, `.tmpscratch/ce8/pinned.sh . "uv run python .tmpscratch/ce8/r2_shots.py data/debug/5/expected.html PORT"` (the main checkout mounts `.tmpscratch/ce8/` into the image; observed on the spike with the script copied under its own `.tmpscratch/`, round 4) → 600/375 screenshots; report `.claude/reports/ce-8-image-caption-columns-report.md` (figures re-derived on the branch, tagged observed with commands; RED lists, mutation table, byte audit, gate rows, A3, screenshots, tree, D4/D5, divergences, ledger ids). `piv-commit` (`fix(design-sync): route image-over-caption columns to img cells; keep _outer off overlays and buttons (CE-8)`), `piv-validate` (`make check-full` on the committed head), `piv-create-pr` (draft; body states D4/D5 and the reframe change).
- **VALIDATE**: screenshots match S10 (600: two helmets + captions, row 421px; 375: stack, `scrollWidth` 375); `make check-full` green (S7 ran every target except `lint`, run as non-rewriting ruff, and `check-fe`, no `cms/` change); `git diff --stat origin/main...HEAD` lists exactly: `.agents/deferred-items.json`, `.agents/plans/ce-8-image-caption-columns.md`, `.claude/reports/ce-8-image-caption-columns-report.md`, `app/design_sync/component_matcher.py`, `app/design_sync/component_renderer.py`, `app/design_sync/tests/test_image_caption_columns.py`, `data/debug/5/expected.html`, `data/debug/reframe/expected.html`, `data/debug/fidelity_baseline.json`.
- **SATISFIES**: AC 7.

---

## TESTING STRATEGY

### Unit Tests

`test_image_caption_columns.py` (65): routing (node tree, HERO, RouteScope: type scope, no groups, shared group, missing members), non-caption shapes (8 params), cell HTML, gap, tree `HtmlSlot`, VLM guard, `_BG_IMAGE_SLUGS` checked set, `TestOuterTarget` (overlay ×2, CTA chrome ×3 + landing ×4, surface controls ×3, all-seed frozen-legacy set, announcement-bar, product-grid), `TestRenderedOuter` (9 D2 + 3 controls through `render_section`).

### Integration Tests

Node tree through `analyze_layout` + `match_all`; corpus invariants over 5–10 + reframe; c5 through `build_email_tree` + `TreeCompiler`; `make snapshot-test`, `make converter-data-regression`, `make fidelity-gate`.

### Edge Cases

| Edge case | Verified by |
|---|---|
| CONTENT/HEADER-typed caption column | RouteScope `[content]`/`[header]` (M13) |
| No content groups | `test_no_content_groups_routes_image_first` (M14) |
| Image and caption in one group, either order | shared-group tests (M15) |
| Caption or image missing from groups | `test_member_missing_from_groups_declines` (M10) |
| Small icon (CE-9 wins), button, two images, three texts, blank/placeholder, caption first, not peel | non-caption params |
| VLM picks `hero-block` | VLM test (M5) |
| Surface table holding a CTA (`announcement-bar`) | M11 test |
| `product_N_cta` anchors | M12 tests |
| Filled (rendered) seeds | `TestRenderedOuter` |
| Caption wrapping two lines | Not handled; ledger `ce-8-caption-gap-assumes-one-line` |
| Pruned CTA in a D2 hero | Legacy behaviour; ledger (S16) |

---

## VALIDATION COMMANDS

### Level 1: Syntax & Style

- `uv run ruff format --check app/design_sync/component_matcher.py app/design_sync/component_renderer.py app/design_sync/tests/test_image_caption_columns.py`; `uv run ruff check --no-fix app/design_sync/`
- `make types`, `make lint-numeric`, `make golden-conformance`

### Level 2: Unit Tests

- `uv run pytest app/design_sync/tests/test_image_caption_columns.py app/design_sync/tests/test_icon_label_columns.py -q -p no:cacheprovider`
- `uv run pytest app/design_sync/tests/ app/components/tests/ -q -p no:cacheprovider` (S7: 3859 passed; without the section-cache env var)

### Level 3: Integration / gates

- `make snapshot-test`, `make converter-data-regression`, `make fidelity-gate`
- `make test` (S7: 9375 passed); restore `app/ai/agents/*/skill-versions.yaml` before staging
- `make check-full` via `piv-validate`. No eval gate.

### Level 4: Manual Validation

1. Open the T9 600px peel-row screenshot: two helmets side by side, caption under each, left-aligned Courier 12px.
2. Open `.tmpscratch/fidelity/case5_side_by_side.png` against `maap/manual_component_build.html:221-247`: image then caption per column.
3. 375px screenshot: two stacked full-width images with captions; no horizontal scroll.
4. `grep -n "v:rect" data/debug/5/expected.html`: none inside `data-peel-row="2833:1641:r0"`.

---

## ACCEPTANCE CRITERIA

- [ ] AC 1: RED-first node-tree test routes every image+caption column to an `<img>` cell, none to a bg-image seed.
- [ ] AC 2: Invariant over every live case: no peel member matches a `_BG_IMAGE_SLUGS` slug; VLM cannot violate it.
- [ ] AC 3: Every image node in a peel-row column reaches the HTML as `<img>`; c5 compiles on the tree path.
- [ ] AC 4: `_outer` lands on the outer table for the 9 D2 seeds (raw and rendered), unchanged for every other seed.
- [ ] AC 5: Cases 6–10 byte-identical; c5 diff in sections 2/4 only; reframe diff = the two `cta-button` outer tables.
- [ ] AC 6: Gate passes on base and head; c5 re-stamped with D5's ratified trades named; A3 c5 before/after reported.
- [ ] AC 7: Ladder unchanged; `make check-full` green on the committed head.
- [ ] AC 8: Mutation table M1–M15 in the report, both columns observed.
- [ ] AC 9: Ledger notes, the c5-leg close and four new entries.

---

## COMPLETION CHECKLIST

- [ ] T1–T9 in order, each VALIDATE run and recorded
- [ ] Report figures re-derived on the branch, not copied from this plan
- [ ] Draft PR open; CI watched; only the user merges
- [ ] After merge: `git worktree remove .tmpscratch/ce8-spike` (check `git -C .tmpscratch/ce8-spike status --short` shows only `.venv` before `--force`)

---

## OPEN QUESTIONS / ASSUMPTIONS

None open. D1–D5 ratified 2026-12-02. The one stop rule left to the implementer is T7's: a gate row that differs from S8 beyond the margin means the port diverged from the spike.

## NOTES

- Rejected: `image-block` (600px MSO wrapper), un-peeling to `column-layout-2` (moves the ladder: c5 13 → 11, derived 13 − 3 + 1), changing the HERO arm only (misses other types the fallback may assign), seed `_outer` classes (nine seed edits), variant B (S9, D4).
- Why the gate jumps while A3 trades: the per-section gate crops each section's own box, so the visible helmet lifts s2/s4 sharply; A3 bands are fixed-height strips of the whole page, so a 32px taller row shifts the content of every band below it (S8, S10).
- Role separation (owner rule): tests by one agent, build by another (checksum-pinned tests), verification and review by two more; the orchestrator wrote this plan from their primary artefacts.

## AMENDMENTS

- 2026-12-02 — planning chat: user ratified D1–D3.
- 2026-12-02 — advisor pass on the first draft: all-seed `_outer` test, web-vs-Outlook width, tree-compile expectation, base-relative greps, held-out N/A (CE-5 #423 open), Jev labels note.
- 2026-12-02 — round 4 (verifier): final 65-test file RED split on base + T2 stubs = 32 failed / 33 passed, assertions only (T2); mutate, outer-reach, tree-probe and shots scripts made repo-root-relative and reproduced (T5, T6, T9); T3 diff check made executable; T1 held-out re-check restored.
- 2026-12-02 — implementation (report `.claude/reports/ce-8-image-caption-columns-report.md`, Deviations 1–7), superseding these T-lines: T1 `/preflight-check` not re-run (same base `34da3dc7`, same ledger) and branch cut with `git checkout -b` from local `main` = `origin/main`; T4 captures via `_run_conversion` from `test_snapshot_regression.py` (`.tmpscratch/ce8/cap_port.py`) for all seven cases instead of `scripts/snapshot-capture.py`, byte-identical to the spike; T5/T6 scripts run with `PYTHONPATH=.`; T7 pre-stamp gate run as `scripts/fidelity-gate.py check` in the pinned image (92-row table diffed against S8) with `make fidelity-gate` after the stamp; T8 and the T9 screenshots ran before T7, screenshots land in `.tmpscratch/ce8shots/`. Branch counts: `make test` 9377, design_sync + components 3861 (S7's 9375/3859 ran the 63-test round-2 file; the final file has 65). The stamp names WIP commit `38bc7a9a`, folded into the ticket commit (CE-3/CE-9 precedent).
- 2026-12-02 — user asked for 10/10 with every risk addressed. Built and measured the spike (S1–S17): reframe found as a live `_outer` target (S4); review F1/F2 changed the route to replace only bg-image slugs and to accept no-groups sections; M10 survivor closed in round 3; F8 measured as variants A/B and the user chose A and ratified the c5 A3 band trades (D4, D5). Plan rewritten as a port of the spike.
