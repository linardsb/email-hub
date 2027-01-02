# Per-section fidelity gate (CE-1, #419)

A CI check that fails when any section of any converter case renders measurably worse than its committed baseline. Code: `app/design_sync/fidelity_gate.py`; CLI: `scripts/fidelity-gate.py`; baseline: `data/debug/fidelity_baseline.json`.

## What it measures

1. **Convert** each case in `data/debug/<case>/` (`structure.json` + `tokens.json`, committed) with the default render path.
2. **Render** the HTML in Chromium at the case's root frame width (600px for cases 5, 7, 8, 10; 640px for 6, 9 and reframe), `device_scale_factor=1`, with every non-`file://` request blocked and asset srcs pointed at the committed `data/debug/<case>/assets/<node>.png`.
3. **Cut the render by section markers.** The converter wraps every flat section in `<!-- section:section_<i> --> … <!-- /section:section_<i> -->`. The render box of a section is the DOM `Range` between those two comments. `ConversionResult.section_node_ids[i]` names the Figma node the marker `section_i` wraps.
4. **Cut the design reference by the section's Figma box**: `data/debug/<case>/reference_1x.png` is the design export resized to the root frame's width, and the crop is the section's `x, y, width, height` minus the root frame's `x, y` (both from `structure.json`, so a newly detected or lost section cannot move the other crops). A section partly outside the root frame raises `GateError`: its design crop would be clipped but its render crop would not, so a perfect render would score low. One pixel is allowed for rounding. A section wholly outside is listed under `skipped`.
5. **Score** each pair with the colour-aware metric used by A3 (`visual_scorer._color_similarity`: 1 − mean CIEDE2000 ΔE / 100), after resizing the render crop to the design crop's size.

Scores are keyed by Figma node id, so a grouping change that renumbers markers does not move a baseline onto a different section. A section lost or added fails the gate until it is re-stamped. Layout sections that carry no marker (band-grouping spacers, two mammut dividers) are listed under `unmarked` in the baseline, and `test_unmarked_set_matches_baseline` fails when that set changes.

**Not comparable with A3.** A3 (`scripts/score-fidelity-cases.py`) scores full-resolution references with bands at design-y fractions. The gate uses 1x references and render-measured boxes. Never mix the two sets of numbers.

## Pinned environment

Check and re-stamp both run in `mcr.microsoft.com/playwright/python:v<version>-noble`, where `<version>` is the Playwright version locked in `uv.lock` (the Makefile reads it). The image ships the Chromium build that Playwright release drives, so a Playwright bump changes the image too; if rendering changed, the gate fails on that PR and the bump re-stamps. The baseline records the image and Playwright version it was stamped with.

- `make fidelity-gate`: the check. Runs as a step of the CI `backend` job and as a prerequisite of `make check-full`. Writes `.tmpscratch/fidelity-gate/scores.json` (uploaded by CI as the `fidelity-gate-scores` artifact).
- `make fidelity-restamp REASON="..."`: rewrites the baseline. `CASES="5 6"` limits it to some cases; `FROM=path/scores.json` stamps from a scores file written by another pinned run (e.g. a CI artifact) instead of rendering locally. A blank reason and any run outside the pinned image are refused.
- The pytest test `test_fidelity_gate_holds_baseline` (marker `fidelity_gate`) is skipped everywhere except inside the image.
- `make fidelity-gate` also runs `test_render_has_no_sideways_scroll`: every gated case's full-page render must be exactly as wide as its root frame. A wider one means the email scrolls sideways at its own width, which section scores alone do not fail on.

## The rule

A section **fails** when `baseline − now > margin`, or when it is lost (absent now, or now skipped) or new. A section that rises by more than the margin is reported as `improved` and passes; lock the gain in with a re-stamp.

**Held-out cases** (CE-5, #423) are designs no fix is tuned on, marked `held_out: true` in `data/debug/<case>/manifest.yaml`. The stamp copies the flag into the baseline, and `test_held_out_matches_case_manifest` fails if the two differ. The same rule applies to them: a held-out drop fails the gate. The report lists them after the other cases, under `-- held-out cases --`, and prints a `tuned:` and a `held-out:` verdict line above the overall one. `scripts/score-fidelity-cases.py` (A3) groups them the same way. With no held-out case the report has neither the header nor the two extra lines. None is committed yet: the candidate files wait for a licence check (#423).

**Margin: 0.005** (decided at planning, before any implementation proof ran).

- 0.005 is a mean CIEDE2000 change of 0.5 per pixel over the section (derived: score = 1 − mean ΔE / 100), below the 2.3 just-noticeable difference.
- Same-host spread is 0.0000 (observed, below), so the margin only has to absorb cross-host variation.
- It is about half the smallest real regression seen in the spike (0.0106, mammut social with #409 reverted). Disclosure: the value was chosen after that signal was observed.

## Baseline at stamp (observed, `make fidelity-restamp REASON="CE-1 initial baseline"`, 2026-09-30, Playwright 1.63.0 image)

| case | design | frame | sections | min | median | unmarked |
|---|---|---|---|---|---|---|
| 5 | maap-kask | 600 | 15 | 0.6556 | 0.9875 | 0 |
| 6 | starbucks-pumpkin-spice | 640 | 9 | 0.5660 | 0.9675 | 0 |
| 7 | lego-insiders-halloween | 600 | 16 | 0.8207 | 0.9257 | 5 spacers |
| 8 | performance-reimagined | 600 | 11 | 0.8839 | 0.9252 | 0 |
| 9 | slate-newsletter | 640 | 10 | 0.3147 | 0.9445 | 1 spacer |
| 10 | mammut-duvet-day | 600 | 15 | 0.0020 | 0.9125 | 2 dividers |
| reframe | reframe-2025 | 640 | 16 | 0.7959 | 0.9026 | 0 |

The reframe row comes from the CE-3 stamp (`make fidelity-restamp CASES="reframe"`, 2026-10-02, observed); its median is derived as the mean of the two middle scores, (0.8970 + 0.9081) / 2 = 0.90255.

Low values are real converter defects, not crop errors: mammut's dark footer and 40px black bands render white (crop pairs checked with `scripts/fidelity-gate.py check --dump-crops`). The Lego reference is 40px taller than the section extent (3223 vs 3183); the trailing frame area is never scored.

## Spread

| run | where | head | sections | max abs delta vs baseline |
|---|---|---|---|---|
| 1 | local Docker (linux/amd64), `make fidelity-gate` | `d3040239` | 76 | 0.0000 (observed) |
| 2 | same, second run | `d3040239` | 76 | 0.0000 (observed) |
| CI 1 | GitHub `ubuntu-24.04` runner, PR #446 run 36763777392 (`fidelity-gate-scores` artifact) | `6ed747e6` (merge ref `a3d2f9c`) | 76 | 0.0000, no lost or new section (observed) |
| CI 2 | same runner, PR #446 run 36768480060 attempt 1 (after rebase onto #447) | `17665639` | 76 | 0.0000 (observed) |
| CI 3 | same run, attempt 2 (backend job re-run, same head) | `17665639` | 76 | 0.0000 vs baseline and vs attempt 1 (observed; done check (a)) |

**Cross-host rule.** If the CI-vs-local max per-section delta is ≤ 0.0025 (half the margin), the local stamp stays. If larger, the baseline is re-stamped from the CI artifact (`make fidelity-restamp REASON="CE-1 stamp from CI run <id>" FROM=<artifact>/scores.json`), and CI-vs-CI spread (two runs on one head) is the figure that matters; local `make fidelity-gate` is then a preview. **In force: the local stamp** (CI-vs-local max delta 0.0000 ≤ 0.0025, observed on run 36763777392).

## Proofs

### (b) Sensitivity: #409 reverted

Worktree at `d3040239` with `git revert -n 789b712f` (all 17 code and data paths of #409, not only `_fills_social`; `.agents/deferred-items.json` restored to HEAD to clear the conflict), checked against the committed baseline in the pinned image (observed):

| case | node | baseline | now | delta | status |
|---|---|---|---|---|---|
| 10 | `2833:1270` (mammut social) | 0.0454 | 0.0343 | −0.0111 | **drop → FAIL** |
| 6 | `2833:1470` | 0.9629 | 0.9711 | +0.0082 | improved |
| 8 | `2833:2348` | 0.9130 | 0.9480 | +0.0350 | improved |
| 9 | `2833:2149` | 0.9445 | 0.9499 | +0.0054 | improved |

No section was lost or new; every other section was within the margin. The gate fails on a real drop, not a re-keying. Starbucks does not fall below baseline with the revert (it scores higher), so only the mammut half of the ticket's "Starbucks or mammut" expectation holds.

### (c) Stability: a height-only change

Worktree at `d3040239` with `_SMALL_DECORATION_MAX_PX = 0.0` (`app/design_sync/figma/layout_analyzer.py`), which stops the small-decoration icon cap and changes section heights. "Unchanged" = byte-identical marker HTML between HEAD and the mutation (observed):

| case | changed sections (gate delta) | unchanged | gate max abs delta, unchanged | A3 design-y band max abs delta, same unchanged sections |
|---|---|---|---|---|
| 5 | 0 | 15 | 0.0000 | 0.0000 |
| 6 | 0 | 9 | 0.0000 | 0.0000 |
| 7 | 5 (−0.0015 … +0.0014) | 11 | 0.0000 | 0.1462 |
| 8 | 1 (`2833:2258` −0.1510) | 10 | 0.0000 | 0.1329 |
| 9 | 2 (−0.0027, −0.0011) | 8 | 0.0000 | 0.0185 |
| 10 | 3 (−0.0886, −0.0892, −0.0794) | 12 | 0.0000 | 0.1916 |

All 65 unchanged sections stay at 0.0000 on the gate while the A3 bands over the same sections swing by up to 0.19 (A3 measured with `score_case_fidelity` against the same 1x reference, same image). The gate registers height changes only in the sections that changed.

## Re-stamping

`make fidelity-restamp REASON="<why>"` is legitimate when:

- a section improved and the gain should be locked in;
- an intended converter change moves a section's score, lost or added sections included (state the ticket and the reason for each moved section in the PR);
- a new case is added (see below), or the Playwright version changes.

Each stamp appends `{date, commit, reason, cases}` to `stamps`. `commit` is the host HEAD when the stamp ran; a stamp made on a branch commit that is later squashed names a pre-squash SHA.

**CE-3 stamps (#421, 2026-10-02, branch commit `98355b2f`).** Three stamps, all taken from one pinned-image check run (`FROM=`), so each reason quotes that run's deltas (observed):

1. Case 5: maap re-synced from its raw Figma snapshot (strokes, text-align, style-run links). Six sections moved, all inside the 0.005 margin: `2833:1629` −0.0013, `2833:1643` −0.0028, `2833:1650` +0.0009, `2833:1655` +0.0014, `2833:1687` +0.0043, `2833:1738` +0.0022. Per-section causes are in `.claude/reports/ce-3-corpus-refresh-report.md`.
2. Cases 6, 8, 9, 10: #450 (CE-2) moved four footer sections and never re-stamped: 6 `2833:1475` −0.0011, 8 `2833:2348` −0.0005, 9 `2833:2149` −0.0004, 10 `2833:1270` +0.0001. CE-3 does not change these cases' inputs; the stamp gives later tickets a baseline equal to `main`.
3. Reframe added as a case (16 sections, row above).

**CE-7 stamp (#425, 2026-10-04, branch commit `6c5c6f18`).** Cases 6, 7, 10; deltas from the pinned-image check run on that commit (observed, identical to the planning spike). Design fonts now carry a category fallback stack, and the image has none of Roboto, Noto Sans or Geist Mono, so these cells move from the browser default serif to Liberation Sans or Mono:

- 7 `2833:1942` −0.0059 (beyond the 0.005 margin, ratified at planning): the 30px Noto Sans heading renders in Liberation Sans instead of Liberation Serif; the design reference is a sans.
- In margin: 6 `2833:1430` +0.0004; 7 `2833:1870` −0.0024, `2833:1882` −0.0034, `2833:1898` −0.0011; 10 `2833:1141` −0.0007, `2833:1176` +0.0001, `2833:1197` +0.0003, `2833:1227` −0.0004.

**#566 stamp (2026-12-23, branch commit `577d9d7e`).** Cases 5 and 7. Column buttons take the design's horizontal place instead of the seed's centring. The check passed on the old baseline before the stamp, and the stamp takes its scores from that run (`FROM=`). Observed, against the old baseline:

- 5 `2833:1697` 0.7645 to 0.8429; 5 `2833:1710` 0.6600 to 0.9497.
- 7 `2833:1904` 0.8207 to 0.8425; 7 `2833:1924` 0.8545 to 0.9079. Of these, +0.0013 and +0.0300 come from CE-16 (#434), which was not re-stamped.
- In margin: 7 `2833:1946`, `2833:1969`, `2833:1992`, `2833:2015` −0.0001 to −0.0003 from this change; 7 `2833:2057` −0.0003 and `2833:2067` +0.0001 from before it.

CE-16's gains on case 10 (`2833:1176` +0.0161, `2833:1197` +0.0075) are still not stamped.

**#598 stamp (2026-12-24, branch commit `45553391`).** Case 5 only, from the check run on that commit (`FROM=`), which passed on the old baseline. Stacked links with icons render as one table row per link instead of one hidden centred row. Observed: 5 `2833:1660` 0.8871 to 0.9886; every other case 5 section +0.0000. Case 10's CE-16 gains above are still not stamped.

**#431 stamp (2026-12-31, branch commit `7286a1c8`).** Cases 6, 9 and reframe. Design text styles now reach event-card and col-icon cells; event-card takes the band colour; col-icon takes the section's colour and padding. The check run on that commit failed on one section, reframe `2833:1566`, a drop Linards accepted on 31 Dec 2026 (the reframe card's #F1F4F9 fill, which would carry the now design-styled text, belongs to #438).

- **No `FROM=`.** The baseline still named the Playwright 1.63.0 image: #625 moved `uv.lock` to 1.66.1 without a stamp, and `restamp --from` refuses a scores file from another image. The stamp rendered the three cases again in the 1.66.1 image; its scores equal the check run's for all three (observed). The baseline's `environment` is now 1.66.1.
- **Cases 5, 7, 8 and 10 keep their scores.** In the 1.66.1 check run, 5 and 7 equal the baseline exactly, 8 differs by +0.0001 on one section, and 10 differs only by the CE-16 gains named above, still not stamped (observed).
- **Every section that moves** in the three re-stamped cases (observed; "main" is the gate on `c8677753` in the same image):

| Case | Section | Stamped | `main` | New | Why |
|---|---|---|---|---|---|
| 6 | `2833:1445` | 0.5660 | 0.5658 | 0.8527 | target: the event card takes the band colour and the design's text styles |
| 6 | `2833:1425` | 0.9910 | 0.9870 | 0.9870 | earlier change, never stamped |
| 6 | `2833:1442` | 0.8609 | 0.8610 | 0.8610 | earlier change, never stamped |
| 9 | `2833:2109` | 0.3147 | 0.3147 | 0.9442 | target: col-icon shows its band colour, padding and text style |
| 9 | `2833:2132` | 0.8738 | 0.8742 | 0.8733 | outline button gains its 2px border |
| 9 | `2833:2074` | 0.8352 | 0.9988 | 0.9988 | earlier change, never stamped |
| 9 | `2833:2079` | 0.9964 | 0.9956 | 0.9956 | earlier change, never stamped |
| 9 | `2833:2085` | 0.9095 | 0.9092 | 0.9092 | earlier change, never stamped |
| 9 | `2833:2089` | 0.9452 | 0.9447 | 0.9447 | earlier change, never stamped |
| 9 | `2833:2117` | 0.8798 | 0.8939 | 0.8939 | earlier change, never stamped |
| reframe | `2833:1566` | 0.9404 | 0.9430 | 0.9323 | accepted drop: text now design-styled on a white card; the #F1F4F9 card fill is #438 |
| reframe | `2833:1577` | 0.9399 | 0.9690 | 0.9774 | HTML unchanged; moves with the event card above it, which is 8px taller |
| reframe | `2833:1582` | 0.9381 | 0.9381 | 0.9368 | HTML unchanged, as above |
| reframe | `2833:1597` | 0.9796 | 0.9965 | 0.9900 | HTML unchanged, as above; likely the crop rounding described in `docs/o1-spike.md` |
| reframe | `2833:1492` | 0.9647 | 0.9896 | 0.9896 | earlier change, never stamped |
| reframe | `2833:1561` | 0.9765 | 0.9797 | 0.9797 | earlier change, never stamped |

The sections holding reframe's two buttons (`2833:1553`, `2833:1589`) take the design's unequal corners and move by −0.0002 each.

**#432 stamp (2027-01-01, branch commit `201bc7cf`).** Cases 5, 7, 8, 9 and reframe, from the check run on that commit (`FROM=`). Style runs (a part of a text with its own size, colour, weight or link) now render in every text slot, typed line breaks are kept in every slot, and a cell's line height fits its largest run. Against the old baseline two sections drop past the margin, both accepted by Linards on 1 Jan 2027:

- 9 `2833:2089`, slate's two info boxes: "Accept, re-stamp". The text was 12px black on a dark band, close to invisible, so it cost little against the design. Accepted at 0.9173; 0.9171 since a sized run no longer makes its line taller. The text is now 20px and light as designed, but the icon still sits above the text and the box borders are missing. Those are layout faults; #438 describes the same fault for the box below.
- 8 `2833:2322`: "Keep breaks everywhere". The heading now breaks into the design's three lines instead of two. The section's spacing already differed from the design, and the extra line shifts what the score compares below it.

Every section that moves (observed, against the old baseline):

| Case | Section | Old | New | Why |
|---|---|---|---|---|
| 8 | `2833:2278` | 0.9225 | 0.9492 | target: "sec" and "<" at 12px beside the 50px number, labels level |
| 8 | `2833:2289` | 0.8839 | 0.9164 | target: "cv/l" and "cv" at 12px |
| 8 | `2833:2322` | 0.9072 | 0.9015 | accepted drop: typed line breaks |
| 8 | `2833:2305` | 0.9252 | 0.9264 | typed line break |
| 8 | `2833:2272` | 0.9927 | 0.9928 | earlier change, never stamped |
| 9 | `2833:2089` | 0.9447 | 0.9171 | accepted drop: text readable, layout still wrong |
| 9 | `2833:2109` | 0.9442 | 0.9469 | the second part of the text in its own grey |
| 9 | `2833:2149` | 0.9441 | 0.9457 | copyright line at 14px |
| reframe | `2833:1603` | 0.7959 | 0.8110 | legal text at 13px with its typed breaks |
| reframe | `2833:1582` | 0.9368 | 0.9401 | typed line break |
| reframe | `2833:1497`, `2833:1566`, `2833:1607` | 0.9074, 0.9323, 0.8655 | 0.9072, 0.9321, 0.8651 | bold and underlined parts |
| 7 | `2833:1946`, `2833:1969`, `2833:1992`, `2833:2015` | 0.8917, 0.8723, 0.8967, 0.9024 | 0.8938, 0.8743, 0.8984, 0.9043 | product labels at 8px |
| 7 | `2833:2057` | 0.8529 | 0.8540 | email address at 14px |
| 7 | `2833:2067` | 0.9360 | 0.9329 | footer lines at 11px, one of them bold |
| 5 | `2833:1738` | 0.9644 | 0.9630 | underlined footer words, unsubscribe link at 12px |

Case 6 changes (an event-card link, a typed break) without moving a score. Case 10 changes only in the style block and the class of its unsubscribe link, and its CE-16 gains are still not stamped.

**Unfilled buttons stamp, cut from #438 (2027-01-01, branch commit `d0c3b936` merged with `main` at `f81bffda`).** Cases 5, 6 and 9, from the check run on that merge (`FROM=`). A button with no fill in the design renders transparent instead of `#0066cc` or the template's sample colour. The check passed before the stamp; the stamp locks in the three gains. No other section in these cases moves, and no section in any case drops (observed, 1.66.1 image). Case 10 still shows only the CE-16 gains named above, not stamped.

| Case | Section | Stamped | New | Why |
|---|---|---|---|---|
| 5 | `2833:1629` | 0.9099 | 0.9194 | "Discover" shows its outline on white |
| 6 | `2833:1445` | 0.8527 | 0.8852 | "Peek at what's coming" shows its outline on the red band |
| 9 | `2833:2132` | 0.8733 | 0.8794 | "SHOP NOW" shows its outline on the dark card |

**Event card stamp, cut from #438 (2027-01-01, branch commit `06abeb9c`).** Cases 5, 6, 9 and 10, from the check run on that commit (`FROM=`), which passed on the old baseline. Case 6's promo is a text section now, and a text section's button takes the side it has in the design. No section in any case drops (observed, 1.66.1 image). Cases 7, 8 and reframe do not move.

| Case | Section | Stamped | New | Why |
|---|---|---|---|---|
| 6 | `2833:1445` | 0.8852 | 0.8864 | target: a date in its copy no longer makes it an event card |
| 5 | `2833:1629` | 0.9194 | 0.9195 | "Discover" sits at the left |
| 9 | `2833:2117` | 0.8939 | 0.9180 | "WATCH THE VIDEO" sits at the left |
| 10 | `2833:1141` | 0.9062 | 0.9182 | both buttons sit at the left |
| 10 | `2833:1176` | 0.9126 | 0.9287 | CE-16 (#434), not stamped until now |
| 10 | `2833:1197` | 0.8994 | 0.9069 | CE-16 (#434), not stamped until now |

**Footer link colours stamp, cut from #438 (2027-01-02, branch commit `175b65c6`).** Cases 5 and 7, from the check run on that commit (`FROM=`). The line the converter adds to a footer ("Unsubscribe | Manage Preferences | Privacy Policy") takes the footer's own text colour instead of `#0066cc`, its separators are no longer black on black, and it has the legal lines' line height. Both moves are inside the margin. Case 5's footer falls because the design has only empty black where the line is, so text that can be read differs more from it than text that cannot. No other section in any case moves (observed, 1.66.1 image).

| Case | Section | Stamped | New | Why |
|---|---|---|---|---|
| 5 | `2833:1738` | 0.9630 | 0.9599 | target: the added line is white on black |
| 7 | `2833:2067` | 0.9329 | 0.9339 | target: the added line is black on light grey |

**Section padding stamp, cut from #438 (2027-01-02, branch commit `8e45f490`).** All seven cases, from the check run on that commit (`FROM=`), which passed on the old baseline. A section's padding now goes around all of its rows and columns instead of onto the first cell that had a padding value, and a text block's gaps between rows come from the design. Only the sections below move; every other section in every case stays at +0.0000 (observed, 1.66.1 image). The two falls are inside the margin and follow the design's numbers, measured at 600px: case 8's body now has the design's 48px sides and 24px gap under the heading, where it had 24 and 40.

| Case | Section | Stamped | New | Why |
|---|---|---|---|---|
| 5 | `2833:1629` | 0.9195 | 0.9591 | target: the label is inset 24px with 16px above it |
| 5 | `2833:1697` | 0.8429 | 0.9734 | target: the three buttons line up 24px below the section top |
| 6 | `2833:1430` | 0.9182 | 0.9400 | body and button take the section's 55px sides |
| 6 | `2833:1445` | 0.8864 | 0.9037 | the button row takes the section's 0px bottom; the gap above it stays 26px |
| 7 | `2833:1882` | 0.9367 | 0.9465 | body and button take the section's 30px sides |
| 8 | `2833:2265` | 0.8984 | 0.8958 | body takes the design's 48px sides and 24px gap |
| 8 | `2833:2305` | 0.9264 | 0.9374 | target: label 40px below the top, 8px above the heading |
| 8 | `2833:2322` | 0.9015 | 0.9223 | target: as `2833:2305` |
| 8 | `2833:2334` | 0.9715 | 0.9786 | the 32px top and bottom wrap all four columns |
| 9 | `2833:2117` | 0.9180 | 0.9503 | body and button take the section's 40px sides |
| 10 | `2833:1141` | 0.9182 | 0.9330 | body and buttons take the section's 32px sides |
| 10 | `2833:1159` | 0.9478 | 0.9570 | body takes the section's 32px sides and 40px bottom |
| 10 | `2833:1227` | 0.9319 | 0.9504 | as `2833:1141`, and the 50px bottom is under the body |
| reframe | `2833:1497` | 0.9072 | 0.9044 | the button's gap is the design's 30px |
| reframe | `2833:1607` | 0.8651 | 0.8713 | the 24px top wraps both columns |

**Case 6 button row stamp (2027-01-02, branch commit `f1eab141`).** Case 6 only. `2833:1445` goes back from 0.9037 to 0.8864, `main`'s stamp; every other section stays at +0.0000 (observed, 1.66.1 image). Its button row keeps the template's 24px bottom under the section's 0px bottom, as on `main`, by Linards's decision: with 0px the button sat on the green band below it on phones. Measured with the case's images loaded, the space under the button is 24px at 620px and below and 38px at 640 and 800px, the same as `main`. The design's 50px there is the wrapper's dropped bottom padding (`phase-53g-band-item-spacing-defaults-vs-wrapper-padding`).

## Adding a case (CE-3, CE-5)

1. Commit `data/debug/<case>/structure.json`, `tokens.json` and `manifest.yaml`. `structure.json` needs exactly one page holding one root frame, with a position and a width; anything else raises `GateError`. In the manifest, `figma_file` is the Figma file key that `scripts/export-case-assets.py` fetches assets from (without it the script uses the Email Love file). A held-out case sets `held_out: true`, and the export then refuses to run without `figma_file`.
2. Write `data/debug/<case>/reference_1x.png` at root frame width (the `scripts/prepare-fidelity-fixtures.py` recipe, which resizes a render of the whole root frame and does not crop it) and commit the referenced assets (≤ 600px wide), allowlisted per file in `.gitignore`.
3. `make fidelity-restamp REASON="add case <case>" CASES="<case>"`. Until then the check reports its sections as `new` and fails.

## Scoring another converter path (CE-27)

`app/design_sync/fidelity_runner.py` scores any path's `ConversionResult` with the gate's own renderer and scorer: `check_conversion(case, result)` returns the gate's `GateReport` for that one case against the committed baseline (`score_conversion` returns the scores alone).

- **Id rule, checked before any render:** the result's `section_node_ids` must equal the case's baseline `sections` ∪ `skipped`, with no duplicates. `unmarked` (layout sections the template path does not mark) is not part of the set.
- **`SectionIdMismatch`** (a `GateError`) lists `missing`, `extra` and `duplicates`. It means the path did not mark the analyser's sections; fix the path rather than re-stamping over it.
- **`GateError` "marked section ids not in the layout"**, also before any render: every marked id must be a `node_id` in `result.layout.sections`, or `score_rendered_case` could not crop its design box.
- A path that marks a section the template path leaves unmarked (cases 7, 9, 10 have some) fails as `extra`. Adding those sections to the gate is a re-stamp decision for that case, not something the runner allows.
- `TestRunnerReproducesGate` (`make fidelity-gate`) proves runner == gate on the template path: both score every gated case identically and hold the baseline.

## Converting one case (CE-21)

`app/design_sync/diagnose/convert.py` converts, renders and scores one case with the gate's own functions and writes the result out. It reports scores; it does not compare them with the baseline (`make fidelity-gate` does).

- `make convert-case CASE=9 SECTION=4`: in the pinned image, so the scores are comparable with the baseline.
- `uv run python -m app.design_sync.diagnose.convert data/debug/9 [--section 4] [--out DIR]`: in the local Chromium (`uv run playwright install chromium` once per Playwright version). Such scores compare only with other runs in the same environment, never with the baseline.

The case must be a directory under `data/debug/` prepared as in "Adding a case"; it does not need a baseline entry. `--section N` (the number in the marker `section_N`, from 0) keeps that section's row; the images always cover the whole design. An unknown section, or a case the gate cannot score, exits 2 with the reason.

Files, by default in `.tmpscratch/convert/<case>/`:

| File | Holds |
|---|---|
| `out.html` | the converter's output, unmodified; its image srcs are API paths, so images do not load from disk |
| `render.png` | the full-page render that was scored |
| `composite.png` | `reference_1x.png` on the left, `render.png` on the right |
| `crops/<case>/<node>.png` | design and render crop side by side, one per scored section |
| `sections.json` | `case`, `environment` (the image, or `unpinned`, and the Playwright version), `sections`, `diagnostics` |

A row in `sections` has `section`, `node_id` (Figma), `template` (matched component), `confidence` (of the match), `score` and `diagnostics`. A diagnostic is `{stage, severity, node_id, message}`. Stage `score` sits on its row: a section the gate skipped has `score: null` and the reason. Stage `convert` holds the converter's own warnings; they carry no node id, so they are all in the top-level `diagnostics` with `node_id: null`, also with `--section`. Some name a Figma layer in the message, so read them when checking one section.

`TestCliEqualsGate` (`make fidelity-gate`) proves the command's scores equal the gate's on every gated case.

**From an MCP client (CE-22).** The hub MCP server (`app/mcp/tools/design_sync.py`) runs this command as two tools: `convert_case(case, section=None)` returns the `sections.json` content plus the paths of the files above and one crop path per scored section; `score_section(case, section)` returns one row, its crop path and the environment. Each call starts the command in a child process in the server's environment and writes the same files to the same default directory, so it scores the code on disk at that moment and compares only with runs in the same `environment`. They return no image bytes. The low-slot-fill warning (logged as `design_sync.low_slot_fill_rate`) is not in the rows or diagnostics, and the dropped shadow/blur warning has no node id. A third tool, `extract_design(figma_url, node_id)`, runs `diagnose.extract` into `data/debug/<file_key[:12]>/`; it is off unless `MCP__TOOL_ALLOWLIST` names `extract_design` exactly (a pattern such as `*` never matches it), needs `write` scope (over stdio, `MCP__STDIO_SCOPE=write`) and `FIGMA_TOKEN` in the server's environment, and its output becomes a case only after the steps in "Adding a case".

## Fixture preparation

`scripts/prepare-fidelity-fixtures.py` (one-shot, needs the untracked design exports) wrote the six references and downscaled the 71 referenced assets of cases 6–10 to ≤ 600px. The full-resolution originals stay at `data/debug/<case>/assets_fullres/` (gitignored); A3 now renders the downscaled copies; for a full-resolution A3 comparison, copy the originals over `assets/` for that run and restore the committed files afterwards with `git checkout -- data/debug`.

**Exception: case 9's `2833_2078.png` is 1120px wide.** It is slate's logo on its design frame (`2833:2077`, 560x30) at double scale, because the converter shows the frame, not the bare 218x30 logo. `scripts/export-case-assets.py` renders the image id, not its frame, so running it on case 9 brings the stretched logo back. `scripts/prepare-fidelity-fixtures.py` also overwrites the picture.
