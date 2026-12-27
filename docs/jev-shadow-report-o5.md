# Jev section-boundary shadow report (O5)

**Issue:** #448 (CE-25). **Date:** 2026-12-27. **Model:** `jev-1.13.0` on all 94 requests (observed).
**Pre-registration:** `data/debug/jev_shadow_o5_preregistration.md`, commit `95d0fddd`. **Labels:** commit `ac997607`,
later than the pre-registration and before any Jev call. Both commits are on PR #617, which merges as one commit.
**Provenance:** the owner ran `scripts/jev_shadow_report.py --o5` and `--o5 --summary` on `c357267c` and returned the
printed output (§7). Figures tagged observed come from it unless another source is named.
**Scope:** 7 designs (cases 5, 6, 7, 8, 9, 10, reframe), text description only, shadow only. Converter output did not change.

## 1. Verdict

**Both questions fail the pre-registered rule. Do not let Jev make section-boundary calls.**

| Question | n | Today's rules | Jev | Constant answer | Verdict | Condition that failed |
|---|---|---|---|---|---|---|
| `o5_boundary_split`: does this part hold more than one section? | 38 | 32 right | 24 right | `one`: 36 right | **fail**: don't wire it in | 3 to 12 breaks at every threshold from 0.5 to 0.8, no answer at 0.9; best Wilson lower bound 0.543 against 0.80; leave-one-design-out breaks LEGO |
| `o5_boundary_pair`: does one section continue across this join? | 56 | 54 right | 53 right | `different`: 54 right | **fail**: don't wire it in | no fix at any threshold |

All figures observed. A fix is a row where Jev is right and today's rendered bands are wrong; a break is the reverse.

The pre-registered "wrong if" line, point by point:

| Wrong if | Result |
|---|---|
| Jev does not correct the rows where the rendered bands differ from the labels | Split: 4 of 6 corrected, with 12 correct rows broken. Pair: 0 of 2 corrected, 1 broken (observed) |
| Jev does no better than the constant answer | True for both: 24 against 36, and 53 against 54 (observed) |
| Jev breaks on held-out designs | Not measured: no held-out designs exist until #423 lands |

## 2. Reading the split question

**Rows today's rules get wrong** (answers observed; what each part shows is read from
the label hints and the case's `structure.json`):

| Case | Part | Shows | Rendered bands | Jev | Label |
|---|---|---|---|---|---|
| 5 maap | 2833:1641 | product cards side by side | more | more (0.57) | one |
| 5 maap | 2833:1727 | three pictures side by side | more | one (0.60), fix | one |
| 6 Starbucks | 2833:1440 | picture beside text | more | more (0.55) | one |
| 6 Starbucks | 2833:1453 | four icon links side by side | more | one (0.74), fix | one |
| 9 slate | 2833:2132 | picture, then text and button | one | more (0.87), fix | more |
| 10 mammut | 2833:1168 | picture, then the next group's heading | one | more (0.80), fix | more |

- The first four are the card rows the converter splits on purpose, to meet the committed targets of maap and Starbucks.
  They count as wrong only under the band rule of this test.
- Jev is right on both parts that do hold two sections, but it answers `more` on 16 parts and is right on 2 of them
  (derived, counted from §7). It mostly over-splits.
- 4 of the 12 breaks are footers: 2833:1475, 2833:2040, 2833:2348 and reframe 2833:1602. The definition Jev was given
  says a footer is one section (derived, counted from §7 and the label hints).
- The three breaks at 0.8 or more, all in LEGO, are the only three parts whose groups are described with different
  backgrounds. Jev answered `more` on all three (observed, states rebuilt from the committed code), although the
  definition says a card group (2833:1897, 2833:1941) and a footer (2833:2040) are each one section. This suggests, but
  does not prove, that it follows the background field.
- One break, mammut 2833:1240 (a list of links), falls under labelling rule 6, which Jev was not given. Without it there
  are still 11 breaks, so it does not change the verdict (derived).

## 3. Reading the pair question

Jev answered `different` on 55 of 56 joins (observed), which is almost the constant answer. Its three wrong rows:

| Case | Join | Jev | Label | What Jev was told about the background |
|---|---|---|---|---|
| 9 slate | 2833:2074, 2833:2079 (logo strip, picture) | different (0.83) | same | `different`, which is misleading |
| 10 mammut | 2833:1168, 2833:1175 (heading, product cards) | different (0.83) | same | `same` |
| reframe | 2833:1582, 2833:1589 (text, detached button) | same (0.54), break | different | `same`, which is misleading |

**A known limit of the input decides how far this verdict reaches.** The field `lower_background` compares the fills of
the two frames, not the surfaces that meet at the join. The two differ in 8 of 56 pairs, 6 in reframe and 2 in LEGO
(counted in the branch review of PR #617, not re-run here). The reframe row above is one of the 6: the text sits in
its own box and the button is outside it, which the state does not say. The slate row is a separate case: a white fill
sits behind a picture that covers it. This was found after the labels were committed and before the run. The input was
left alone, because changing it then would have tuned the question to the labels.

**The one pair break also falls under a rule Jev was not given.** Labelling rule 8 makes a button outside the box above
it a section of its own. The definition Jev received has only the opposite case, a button on the same background, which
belongs to the text above. The pre-registration disclosed that rules 6 to 8 are for the labellers only.

If Jev had answered those two joins correctly, it would have had 1 fix, 0 breaks and 55 of 56 right (Wilson lower
bound 0.906), which passes the rule and beats the constant by one row (derived). So the pair result fails this
question as it was asked. It does not show that Jev cannot answer a better-described one, and with 2 rows to fix the
seven designs could give only weak evidence either way.

## 4. Section counts

| Case | Implied by the labels | `target_sections` | Rendered |
|---|---|---|---|
| 5 maap | 9 | 13 | 13 |
| 6 Starbucks | 5 | 9 | 9 |
| 7 LEGO | 8 | 8 | 8 |
| 8 performance | 10 | 10 | 10 |
| 9 slate | 8 | 8 | 8 |
| 10 mammut | 12 | 12 | 12 |
| reframe | 11 | 12 | 11 |

Implied and target counts observed (§7); rendered counts observed in `data/debug/ladder_snapshot.json`.

- **maap and Starbucks:** the converter renders each column of a side-by-side row as its own band, and the band rule
  counts the row as one section. That is 4 bands more in each design (derived). In maap's product row the third band is
  the empty spacer column between the two cards (observed, `ladder_snapshot.json`). The committed targets equal these
  rendered counts.
- **reframe:** the target counts "Register now" apart from its intro text. The band rule keeps a button with the text
  directly above it.
- **mammut:** the target was restated from 18 to 12 from these labels (operator's decision on #448). The other targets stay.
- **slate and mammut have the right count with two boundaries in the wrong place.** Each has one part that should be
  split and one join that should not be there, and the two cancel out (derived from the labels). A section count cannot
  show this.

## 5. Labels

- `data/debug/jev_shadow_labels_o5.yaml`, sha256 `6dd35d45faeffa7651bf70c0c576f7f46753add192a329fe990be89950e67c29`.
  The run printed the same hash as the committed file (observed).
- Two labellers worked separately, without the converter's answers or the section targets, and agreed on 94 of 94 rows.
  No third labeller was needed and no middle count was taken (observed, commit `ac997607`).
- Sources: `hand_build` 31 split and 47 pair rows; `visual` 7 and 9, all in performance, which has no hand build
  (observed, label file).

## 6. Cost and latency

- 94 requests, 94 records, 0 errors (observed).
- Input tokens: 111,491 in total (observed), 1,186 per request on average (derived).
- Cost: 111,491 × $0.042 / 1M ≈ $0.005 for all seven designs (derived; assumes the input price used in
  `docs/jev-shadow-report.md`).
- Latency per request: median 145 ms, maximum 285 ms (observed).

## 7. Printed output (observed, returned 2026-12-27)

The owner removed log lines and local paths before returning it; the line that named the trace file is left out here for
that reason. Feeding the 94 printed rows back through `--summary`
with the committed labels gives the same tables and verdicts (observed).

### `--o5`

```text
case 5: requests=14 records=14 errors=0 input_tokens=16343
case 6: requests=8 records=8 errors=0 input_tokens=9189
case 7: requests=12 records=12 errors=0 input_tokens=19071
case 8: requests=16 records=16 errors=0 input_tokens=16865
case 9: requests=11 records=11 errors=0 input_tokens=12064
case 10: requests=18 records=18 errors=0 input_tokens=21028
case reframe: requests=15 records=15 errors=0 input_tokens=16931
total: requests=94 records=94 errors=0 input_tokens=111491
model=jev-1.13.0 latency_ms median=145 max=285
```

### `--o5 --summary`

labels sha256: 6dd35d45faeffa7651bf70c0c576f7f46753add192a329fe990be89950e67c29

model: jev-1.13.0

| case | sections by label | target_sections |
|---|---|---|
| 10 | 12 | 12 |
| 5 | 9 | 13 |
| 6 | 5 | 9 |
| 7 | 8 | 8 |
| 8 | 10 | 10 |
| 9 | 8 | 8 |
| reframe | 11 | 12 |

#### o5_boundary_split (n=38)

| n | agree | disagree | heuristic acc | Jev acc | mean conf right | mean conf wrong |
|---|---|---|---|---|---|---|
| 38 | 22 | 16 | 32/38 | 24/38 | 0.70 | 0.68 |

| case | section | subject | heuristic | Jev | conf | label |
|---|---|---|---|---|---|---|
| 5 | 2833:1629 | 2833:1629 | one | one | 0.78 | one |
| 5 | 2833:1641 | 2833:1641 | more | more | 0.57 | one |
| 5 | 2833:1660 | 2833:1660 | one | one | 0.56 | one |
| 5 | 2833:1692 | 2833:1692 | one | one | 0.68 | one |
| 5 | 2833:1727 | 2833:1727 | more | one | 0.60 | one |
| 5 | 2833:1738 | 2833:1738 | one | one | 0.63 | one |
| 6 | 2833:1430 | 2833:1430 | one | one | 0.59 | one |
| 6 | 2833:1440 | 2833:1440 | more | more | 0.55 | one |
| 6 | 2833:1453 | 2833:1453 | more | one | 0.74 | one |
| 6 | 2833:1475 | 2833:1475 | one | more | 0.74 | one |
| 7 | 2833:1875 | 2833:1875 | one | more | 0.75 | one |
| 7 | 2833:1882 | 2833:1882 | one | one | 0.77 | one |
| 7 | 2833:1897 | 2833:1897 | one | more | 0.89 | one |
| 7 | 2833:1941 | 2833:1941 | one | more | 0.88 | one |
| 7 | 2833:2040 | 2833:2040 | one | more | 0.84 | one |
| 8 | 2833:2258 | 2833:2258 | one | more | 0.59 | one |
| 8 | 2833:2265 | 2833:2265 | one | one | 0.72 | one |
| 8 | 2833:2277 | 2833:2277 | one | more | 0.50 | one |
| 8 | 2833:2305 | 2833:2305 | one | one | 0.79 | one |
| 8 | 2833:2322 | 2833:2322 | one | one | 0.73 | one |
| 8 | 2833:2334 | 2833:2334 | one | one | 0.76 | one |
| 8 | 2833:2348 | 2833:2348 | one | more | 0.54 | one |
| 9 | 2833:2084 | 2833:2084 | one | more | 0.64 | one |
| 9 | 2833:2117 | 2833:2117 | one | one | 0.67 | one |
| 9 | 2833:2132 | 2833:2132 | one | more | 0.87 | more |
| 9 | 2833:2149 | 2833:2149 | one | one | 0.78 | one |
| 10 | 2833:1141 | 2833:1141 | one | one | 0.61 | one |
| 10 | 2833:1159 | 2833:1159 | one | one | 0.74 | one |
| 10 | 2833:1168 | 2833:1168 | one | more | 0.80 | more |
| 10 | 2833:1175 | 2833:1175 | one | more | 0.59 | one |
| 10 | 2833:1227 | 2833:1227 | one | one | 0.73 | one |
| 10 | 2833:1240 | 2833:1240 | one | more | 0.77 | one |
| 10 | 2833:1270 | 2833:1270 | one | one | 0.68 | one |
| reframe | 2833:1497 | 2833:1497 | one | one | 0.65 | one |
| reframe | 2833:1507 | 2833:1507 | one | one | 0.51 | one |
| reframe | 2833:1566 | 2833:1566 | one | one | 0.69 | one |
| reframe | 2833:1582 | 2833:1582 | one | one | 0.75 | one |
| reframe | 2833:1602 | 2833:1602 | one | more | 0.70 | one |

| t | fixes | breaks | n at >= t | Jev correct at >= t | Wilson 95% lower |
|---|---|---|---|---|---|
| 0.5 | 4 | 12 | 38 | 24 | 0.473 |
| 0.6 | 4 | 8 | 29 | 21 | 0.543 |
| 0.7 | 3 | 7 | 20 | 13 | 0.433 |
| 0.8 | 2 | 3 | 5 | 2 | 0.118 |
| 0.9 | 0 | 0 | 0 | 0 | 0.000 |

Leave-one-design-out (threshold picked on the other designs):

| held out | t | fixes | breaks |
|---|---|---|---|
| 10 | none | - | - |
| 5 | none | - | - |
| 6 | none | - | - |
| 7 | 0.8 | 0 | 3 |
| 8 | none | - | - |
| 9 | none | - | - |
| reframe | none | - | - |

Constant answer 'one': right 36/38, fixes 4, breaks 0, Wilson 95% lower 0.827.
Better than constant: no.

Rule result: don't wire it in (no threshold meets breaks=0, fixes>=1, n>=16, Wilson>=0.80).

#### o5_boundary_pair (n=56)

| n | agree | disagree | heuristic acc | Jev acc | mean conf right | mean conf wrong |
|---|---|---|---|---|---|---|
| 56 | 55 | 1 | 54/56 | 53/56 | 0.83 | 0.73 |

| case | section | subject | heuristic | Jev | conf | label |
|---|---|---|---|---|---|---|
| 5 | 2833:1624 | 2833:1629 | different | different | 0.85 | different |
| 5 | 2833:1629 | 2833:1641 | different | different | 0.88 | different |
| 5 | 2833:1641 | 2833:1655 | different | different | 0.78 | different |
| 5 | 2833:1655 | 2833:1660 | different | different | 0.85 | different |
| 5 | 2833:1660 | 2833:1687 | different | different | 0.80 | different |
| 5 | 2833:1687 | 2833:1692 | different | different | 0.83 | different |
| 5 | 2833:1692 | 2833:1727 | different | different | 0.86 | different |
| 5 | 2833:1727 | 2833:1738 | different | different | 0.86 | different |
| 6 | 2833:1425 | 2833:1430 | different | different | 0.86 | different |
| 6 | 2833:1430 | 2833:1440 | different | different | 0.84 | different |
| 6 | 2833:1440 | 2833:1453 | different | different | 0.88 | different |
| 6 | 2833:1453 | 2833:1475 | different | different | 0.83 | different |
| 7 | 2833:1870 | 2833:1875 | different | different | 0.87 | different |
| 7 | 2833:1875 | 2833:1882 | different | different | 0.82 | different |
| 7 | 2833:1882 | 2833:1892 | different | different | 0.87 | different |
| 7 | 2833:1892 | 2833:1897 | different | different | 0.86 | different |
| 7 | 2833:1897 | 2833:1941 | different | different | 0.87 | different |
| 7 | 2833:1941 | 2833:2035 | different | different | 0.85 | different |
| 7 | 2833:2035 | 2833:2040 | different | different | 0.82 | different |
| 8 | 2833:2258 | 2833:2265 | different | different | 0.76 | different |
| 8 | 2833:2265 | 2833:2272 | different | different | 0.80 | different |
| 8 | 2833:2272 | 2833:2277 | different | different | 0.85 | different |
| 8 | 2833:2277 | 2833:2300 | different | different | 0.85 | different |
| 8 | 2833:2300 | 2833:2305 | different | different | 0.83 | different |
| 8 | 2833:2305 | 2833:2317 | different | different | 0.84 | different |
| 8 | 2833:2317 | 2833:2322 | different | different | 0.78 | different |
| 8 | 2833:2322 | 2833:2334 | different | different | 0.87 | different |
| 8 | 2833:2334 | 2833:2348 | different | different | 0.86 | different |
| 9 | 2833:2074 | 2833:2079 | different | different | 0.83 | same |
| 9 | 2833:2079 | 2833:2084 | different | different | 0.86 | different |
| 9 | 2833:2084 | 2833:2117 | different | different | 0.66 | different |
| 9 | 2833:2117 | 2833:2127 | different | different | 0.79 | different |
| 9 | 2833:2127 | 2833:2132 | different | different | 0.80 | different |
| 9 | 2833:2132 | 2833:2144 | different | different | 0.82 | different |
| 9 | 2833:2144 | 2833:2149 | different | different | 0.83 | different |
| 10 | 2833:1136 | 2833:1141 | different | different | 0.85 | different |
| 10 | 2833:1141 | 2833:1154 | different | different | 0.89 | different |
| 10 | 2833:1154 | 2833:1159 | different | different | 0.85 | different |
| 10 | 2833:1159 | 2833:1168 | different | different | 0.86 | different |
| 10 | 2833:1168 | 2833:1175 | different | different | 0.83 | same |
| 10 | 2833:1175 | 2833:1218 | different | different | 0.85 | different |
| 10 | 2833:1218 | 2833:1222 | different | different | 0.81 | different |
| 10 | 2833:1222 | 2833:1227 | different | different | 0.85 | different |
| 10 | 2833:1227 | 2833:1236 | different | different | 0.82 | different |
| 10 | 2833:1236 | 2833:1240 | different | different | 0.82 | different |
| 10 | 2833:1240 | 2833:1270 | different | different | 0.82 | different |
| reframe | 2833:1492 | 2833:1497 | different | different | 0.85 | different |
| reframe | 2833:1497 | 2833:1507 | different | different | 0.83 | different |
| reframe | 2833:1507 | 2833:1553 | different | different | 0.83 | different |
| reframe | 2833:1553 | 2833:1561 | different | different | 0.66 | different |
| reframe | 2833:1561 | 2833:1566 | different | different | 0.83 | different |
| reframe | 2833:1566 | 2833:1577 | different | different | 0.81 | different |
| reframe | 2833:1577 | 2833:1582 | different | different | 0.85 | different |
| reframe | 2833:1582 | 2833:1589 | different | same | 0.54 | different |
| reframe | 2833:1589 | 2833:1597 | different | different | 0.71 | different |
| reframe | 2833:1597 | 2833:1602 | different | different | 0.86 | different |

| t | fixes | breaks | n at >= t | Jev correct at >= t | Wilson 95% lower |
|---|---|---|---|---|---|
| 0.5 | 0 | 1 | 56 | 53 | 0.854 |
| 0.6 | 0 | 0 | 55 | 53 | 0.877 |
| 0.7 | 0 | 0 | 53 | 51 | 0.872 |
| 0.8 | 0 | 0 | 48 | 46 | 0.860 |
| 0.9 | 0 | 0 | 0 | 0 | 0.000 |

Leave-one-design-out (threshold picked on the other designs):

| held out | t | fixes | breaks |
|---|---|---|---|
| 10 | none | - | - |
| 5 | none | - | - |
| 6 | none | - | - |
| 7 | none | - | - |
| 8 | none | - | - |
| 9 | none | - | - |
| reframe | none | - | - |

Constant answer 'different': right 54/56, fixes 0, breaks 0, Wilson 95% lower 0.879.
Better than constant: no.

Rule result: don't wire it in (no threshold meets breaks=0, fixes>=1, n>=16, Wilson>=0.80).
