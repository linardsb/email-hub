# O1 spike: DSL tree compiled to MJML (CE-19, #437)

Question: does compiling email HTML from the Figma node tree beat today's template filling on the per-section fidelity
gate? Spec: [`architecture/dsl-compiler.md`](architecture/dsl-compiler.md). Plan:
[`ce-19-o1-spike.md`](../.agents/plans/ce-19-o1-spike.md). The verdict decides whether CE-20 (#438) is sliced.

## Verdict: stay on templates

Condition 1 fails, so under the rule below the DSL does not win. Two of maap's 15 sections score more than 0.005 below
their baseline. Conditions 2, 3 and 4 hold.

| Condition | Result |
|---|---|
| 1 No section below baseline by more than 0.005 | **Fail**: `2833:1687` -0.0172, `2833:1693` -0.0056 (observed). Held-out half not evaluated |
| 2 maap's worst section improves by more than 0.005 | Pass: `2833:1697` 0.8429 to 0.9893, +0.1464 (observed) |
| 3 Kill tests | Pass on maap: tests 1 and 2 observed, tests 3 and 4 inferred from the markup |
| 4 No design-specific branch | Pass: none of the builder or compiler is design-specific (observed: `grep -nE "maap\|kask\|2833" app/design_sync/dsl/*.py` finds nothing, and a separate session read the three files) |

Both failures come from how the gate measures, not from a wrong layout (see "Why two sections fail"). That does not change
the verdict: the rule was fixed before the scores were read.

## Verdict rule (written before any score of the new path was read)

The DSL wins only if all of these hold. Otherwise the result is "stay on templates", naming the condition that failed.

1. No section is below its committed baseline by more than 0.005. The baseline is the template path's, in
   `data/debug/fidelity_baseline.json`.
2. maap's worst section improves by more than 0.005. The worst is `2833:1697`, baseline 0.8429.
3. All four kill tests pass.
4. The builder and the compiler have no design-specific branch.

| Kill test | Fails when |
|---|---|
| 1 Surfaces | a scored section needs a surface at depth 3 or more, or has overlapping layers (counts of FR3 and FR6 above zero) |
| 2 Size | the output is over 104,448 bytes (Gmail's 102KB clip). Above 88,780 is a warning, above 81,920 a re-plan trigger |
| 3 Outlook buttons | a button loses its radius or stroke |
| 4 New Outlook | multi-column rows stack. No render source, so this is judged from the markup and tagged inferred |

Only maap (case 5) is scored. The held-out design does not exist yet (#423 is not done), so the held-out half of condition
1 is **not evaluated**. The other six cases are compiled for counts and size only, and none is scored.

## What was already known when the rule was written

One pair of scores was read at planning, from hand-written MJML and not from this compiler, and it changed a rule of the spec:

- maap's `2833:1660` holds six rows of "text + arrow". The spec said to stack such a row vertically (FR5). Hand-written MJML
  scored 0.9448 stacked and 0.9886 side by side, against a baseline of 0.9886 (observed at planning, 2026-12-28, pinned
  image; the plan's finding F4 is the only record, no log was kept).
- FR5 was then changed to a side-by-side table row, which the spec already named as the fallback (N4). The rule keys on
  Figma structure, and the shape appears in all seven cases, 17 times (observed).
- With the original FR5 this section would be 0.0438 below its baseline (derived: 0.9886 - 0.9448), so condition 1 would
  fail and the verdict would be "stay on templates". A reader who does not accept the change should use that verdict.

The expected tree for maap was written to `app/design_sync/dsl/tests/golden/maap_body.json` and checked against
`structure.json` before the first score.

## Scores

maap against the committed template-path baseline, margin 0.005. All `observed`: `make dsl-spike-compile` on the host, then
`make dsl-spike-score` in the pinned image (`playwright/python:v1.66.1-noble`). The compile step needs the MJML sidecar:
`cd services/maizzle-builder && npm install && npm start` (port 3001, or set `MAIZZLE_BUILDER_URL`). The baseline was stamped with Playwright
1.63.0. The template path rendered in 1.66.1 gives the same 15 scores (observed).

| Section | Baseline | DSL | Change | Result |
|---|---|---|---|---|
| `2833:1624` | 0.9947 | 0.9947 | 0.0000 | pass |
| `2833:1629` | 0.9099 | 0.9706 | +0.0607 | improved |
| `2833:1643` | 0.9639 | 0.9814 | +0.0175 | improved |
| `2833:1648` | 0.9993 | 0.9993 | 0.0000 | pass |
| `2833:1650` | 0.9831 | 0.9878 | +0.0047 | pass |
| `2833:1655` | 0.9937 | 0.9968 | +0.0031 | pass |
| `2833:1660` | 0.9886 | 0.9848 | -0.0038 | pass |
| `2833:1687` | 0.9953 | 0.9781 | -0.0172 | **drop** |
| `2833:1693` | 0.9875 | 0.9819 | -0.0056 | **drop** |
| `2833:1697` | 0.8429 | 0.9893 | +0.1464 | improved |
| `2833:1710` | 0.9497 | 0.9786 | +0.0289 | improved |
| `2833:1729` | 0.9969 | 0.9969 | 0.0000 | pass |
| `2833:1732` | 0.9979 | 0.9979 | 0.0000 | pass |
| `2833:1735` | 0.9972 | 0.9972 | 0.0000 | pass |
| `2833:1738` | 0.9644 | 0.9799 | +0.0155 | improved |

- The lowest section goes from 0.8429 to 0.9706 (observed: lowest value of each column).
- Every section's rendered height equals its design height to the pixel, all 15 (observed: the runner's height table). On the template
  path, 8 of the 15 differ, by 1 to 32px (observed: boxes from a render of the default path in the same image).
- Part of the gain on `2833:1629` is a template fault: that path paints the outlined "Discover" button blue. The DSL path
  has no such default.
- The page is 2,518.5px tall against the design's 2,517.86px (observed). The hero image file accounts for 0.25px (800.5px
  tall at 600px wide, where Figma says 800.25px) and the product row for 0.39px.

**Which output was scored:** the HTML as compiled, before the import's last step, as the baseline's is. That step fixes
the contrast of dark text on dark fills. An import would store the same HTML for five of the seven cases. In case 9 it
recolours two table cells, whose text carries its own light colour. In maap it turns the footer's `#222222` "unsubscribe
here." on black to white (observed: the step run on all seven outputs). Scored as stored, `2833:1738` gets 0.9776 instead
of 0.9799, still improved, and the other 14 scores are the same (observed).

Until the review of this change, the import did not store that layout. Its web-tag clean-up turned MJML's column `<div>`s
into tables, so columns stacked, and its contrast step painted black fills white. Both are fixed.

### Scoring runs

| Run | What changed before it | Result |
|---|---|---|
| 1 | first score of this path | fail, 3 sections: `2833:1655` -0.0125, `2833:1687` -0.0174, `2833:1693` -0.0056 |
| 2 | a divider's line moved one pixel up | fail, 2 sections, as in the table |
| 3 | fixes for faults the tests found | the same scores as run 2 |
| 4 | fixes from the code review, and one unused setting removed | the same scores as run 2 |
| 5 | fixes from the pull request's checks | the same scores as run 2 |

**Run 1's drop prompted the change before run 2**, which turned `2833:1655` from a drop into a pass. It corrects a wrong
reading of Figma: the builder put a line's stroke below its y position. On all seven lines of cases 5, 8, 9 and 10, the
reference images show it above (observed: pixel rows read from each `reference_1x.png`). The rule keys on a line node,
not on a design. It changed two entries of the golden tree, after run 1, and it does not change the verdict. No other
change was made because of a score. The fixes before run 3 left case 5's scores and all seven byte counts the same, and
the fixes before runs 4 and 5 left the HTML of all seven cases byte-identical (observed: the runner's output, and `cmp`).

### Why two sections fail

- **`2833:1687`, a one-pixel divider, is a rounding effect in the gate.**
  - The 800.5px hero puts every later section on a half pixel. The gate crops with Python's `round()`, which sends 1523.5
    up to 1524 and 1940.5 down to 1940.
  - So the first divider's crop is aligned and the second, drawn by the same markup, is one row out. Cropped from 1941, the
    second scores 0.9963 and passes (observed).
- **`2833:1693`, one 14px line of text, has a baseline that rewards a wrong layout.**
  - The template renders this section 38px tall. The gate squeezes that to the design's 14px, which removes about
    62% of the text's ink (observed).
  - A blank white crop scores 0.9929, better than the template (0.9875) and the DSL (0.9819) (observed).
  - The DSL's line has the right text, size, colour and position. The image has no Courier New and substitutes Liberation
    Mono, which is visibly heavier than the design's font. The template's own text, cropped without the squeeze, scores the
    same 0.9819 (observed).
  - Rounding every crop up, which repairs `2833:1687`, leaves this section at 0.9819. So condition 1 still fails with the
    first effect removed. Cropped one row higher it scores 0.9826, just inside the margin (observed).

Neither was worked around, because the order was not to add rules to win. The gate's code and the baseline are unchanged.

## Kill tests

| Test | Result on maap | Evidence |
|---|---|---|
| 1 Surfaces | pass | FR3 and FR6 fire 0 times, on maap and on the six other cases (observed) |
| 2 Size | pass | 61,799 bytes, `ok`. mammut, compiled and not scored: 78,757, `ok` (observed) |
| 3 Outlook buttons | pass, inferred | all 8 buttons carry `v:roundrect` with `arcsize="50%"`. "Discover", the only outlined one, has `strokecolor="#000000"` and no fill (markup observed, Outlook not rendered) |
| 4 New Outlook | pass, inferred | the widths of all 4 multi-column rows are repeated in the body (markup observed, Outlook not rendered). It holds on the compiled HTML and on what an import stores: all 20 column `<div>`s keep their class through the import's last step (observed) |

Classic Outlook ignores a radius on sections and columns. maap has no such surface.

## All seven cases: compile, counts and size

All compile and none is scored except maap. Column widths add up to their section in every case (the compiler raises an
error otherwise). All figures observed: `make dsl-spike-compile`.

| Case | Sections | Leaves | Raw rows (FR5) | Hoisted frames (FR2) | Paint dropped | Button icons dropped | Bytes | Size line | Default HTML path, bytes |
|---|---|---|---|---|---|---|---|---|---|
| 5 (maap) | 15 | 31 | 6 | 24 | 0 | 0 | 61,799 | ok | 58,731 |
| 6 | 9 | 19 | 1 | 19 | 3 | 0 | 35,122 | ok | 31,127 |
| 7 | 21 | 54 | 4 | 50 | 1 | 0 | 97,378 | **warn** | 87,109 |
| 8 | 11 | 31 | 1 | 31 | 0 | 0 | 55,916 | ok | 40,935 |
| 9 | 11 | 20 | 4 | 26 | 3 | 2 | 46,030 | ok | 38,945 |
| 10 (mammut) | 17 | 48 | 1 | 39 | 0 | 0 | 78,757 | ok | 56,199 |
| reframe | 16 | 33 | 1 | 32 | 0 | 3 | 70,652 | ok | 59,167 |

- **Size is the weak point.** The output is larger than today's in every case, by 5% (maap) to 40% (mammut) (derived from
  the two byte columns). Case 7 is 7,070 bytes under Gmail's clip limit (derived: 104,448 - 97,378).
- FR1, FR3, FR4 and FR6 never fire. The 18 raw rows are the 17 counted at planning plus one column in case 9 that is itself
  a row.
- **How much avoids MJML's own elements:** 14 of maap's 31 leaves go through `mj-raw`, the 6 raw rows and the 8 buttons
  (derived). `mj-button` has no Outlook VML.
- **Surfaces (route used).** Bands use `mj-wrapper` in every case, and cases 5, 6, 8, 9 and 10 have no other surface. A
  card on a band uses `mj-section`, 7 times in case 7 and 5 in reframe. A card that is a section's only column uses
  `mj-column`, twice, in reframe. No case has a card in a multi-column row, so that route is covered by a unit test only.
- **Not carried:** strokes on columns (6, 7, 9) and on a section (9), and icons inside buttons (9, reframe). Each gives a
  warning.
- **Three cases cannot be scored yet.** The DSL path marks every section. The baseline leaves out spacers and dividers that
  the template path absorbs: 5 in case 7, 1 in case 9 and 2 in case 10 (observed). `check_conversion` refuses a different
  set of ids, so a corpus-wide run needs a rule for these first. Cases 5, 6, 8 and reframe match exactly.
- **Fixtures:** in cases 6 (two images), 7 and 10 the import exports a frame around the image, while the committed asset is
  the image alone. Those four would render at the wrong shape from the fixtures. maap has none.

## Section boundaries

Boundaries are the analyser's and were held fixed, so an error there is not the DSL's. On maap the 15 ids match the
baseline exactly. Six of them are columns of a row and not rows (`2833:1643`, `1648`, `1650`, `1729`, `1732`, `1735`), so
the gate scores columns separately there. No drop comes from a boundary. No open ticket owns boundaries: #436 and #448 are
closed, and neither supports a model making the call.

## Re-plan triggers

| Code | Trigger | State |
|---|---|---|
| T-A | FR5 on a section that drops | **Fired at planning** (0.0438 below, stacked; 6 rows, all in `2833:1660`). The spec is amended. With the raw row, `2833:1660` is -0.0038, inside the margin |
| T-B | FR3 or FR6 on a spike design | not fired: 0 and 0 |
| T-C | held-out fails while maap passes | not evaluated: no held-out design |
| T-D | the builder needs data only on `EmailSection` | not fired: it reads `node_id` and `section_type` only |
| T-E | a spike design over 81,920 bytes | not fired: maap 61,799. Case 7, which is not a spike design, would fire it at 97,378 |
| T-F | a node type outside the nine | not fired. Two optional fields were added: `width` on columns, `padding` on leaves |
| T-G | Outlook renders contradict kill test 4 | not evaluated: no render source |

## Comparison with the hand build

At 600px wide, maap's DSL output was viewed beside the design and the hand build,
`email-templates/training_HTML/for_converter_engine/maap/manual_component_build.html`. By eye, the DSL output matches the
design apart from the substituted fonts and the spacing of the footer links. Those are separated by non-breaking and
plain spaces, and HTML joins neighbouring plain spaces into one. The links start at x = 44, 145, 238 and 331 in the design
and at 44, 140, 230 and 319 in the DSL render, so "Strava" sits 12px to the left (observed: `reference_1x.png`, and a
render in the pinned image). The template output holds the same mix of spaces (`data/debug/5/expected.html`), so this is not
a loss against today's path. The hand build does not follow the design's spacing: with its images loaded from
`data/debug/5/assets/` it is 2,358px tall against 2,518px (observed), so it says little about fidelity.

## Default path

The new flag is `DESIGN_SYNC__DSL_COMPILER_ENABLED`, off by default, with removal date 2027-03-28. With it off, the
converter's default HTML is byte-identical to `main` at `8b0b92ec` for all seven cases. The template MJML differs by one
attribute, `position="head"` on `mj-raw`, which MJML rejects and which raised a warning on every conversion (observed:
`diff -r` of both outputs). What an import stores does change, because of the two import fixes above: on the default path,
seven of maap's buttons and its footer keep their dark fill, and one Outlook button label each in cases 7 and 9 stays black
(observed: the old and new contrast step on all seven outputs). The full-corpus A3 scores read the converter's
HTML, so they cannot move (derived). A3 after the change, on the default path: maap 0.927 full
image, 0.773 lowest section, 0.888 median (observed: `scripts/score-fidelity-cases.py`). The other six have no local
reference image, and no separate "before" run was made.

## Recommendation for #438

1. **Do not slice the DSL epic on this result.** The rule says stay on templates, which is the "G1 lose" branch of
   [`dsl-epic-slices.md`](../.agents/plans/dsl-epic-slices.md).
2. **Do not read it as "the DSL renders worse" either.** It lifts five sections by more than the margin, the worst from
   0.8429 to 0.9893, and matches all 15 section heights.
3. **Before that branch is carried out, consider repairing the gate, as its own change.** This departs from the slices
   plan, which on a loss releases #426, #430, #431 and #435 at once (only #431 is still open, observed 2026-12-28), so it is
   the owner's decision. The repair has two
   parts, and rounding alone is not enough:
   - Round half pixels up. `2833:1687` then scores 0.9963, and `2833:1629` falls to 0.9607, still above its baseline.
   - Stop a section with the wrong height, or a blank one, from beating a correct one. `2833:1693` stays at 0.9819;
     only its baseline can move.

   Both need a baseline re-stamp with a stated reason. Then score this compiler again, unchanged, under the same rule.
4. **If it then wins, size comes first**, before any other slice: case 7 is close to Gmail's limit. The shapes the DSL path
   does not carry yet are in `.agents/deferred-items.json` under `ce-19-`.
5. A win on maap alone would support starting with the corpus-wide slice (DSL-1). It would not support making the DSL the
   default, which needs the held-out design (#423) and Outlook renders (#422).
6. If the gate is not going to be repaired, remove `app/design_sync/dsl/builder.py`, `cells.py`, `compiler.py` and the flag
   by the removal date, and release #431.
