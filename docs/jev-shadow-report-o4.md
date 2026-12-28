# Jev text and surface roles, and the O3 re-run: shadow report (O4)

**Issue:** #433 (CE-15). **Date:** 2026-12-28. **Model:** `jev-1.13.0` (observed).
**Pre-registration:** `data/debug/jev_shadow_o4_preregistration.md`, commit `66b4e9c6`. **Labels:** commit `090dcd6d`,
later than the pre-registration and before any Jev call. Both commits are on PR #644, which merges as one commit.
**Provenance:** the owner ran `scripts/jev_shadow_report.py --o4 --cases 5,6,7,9,10,reframe` and then `--o4 --summary` on
`d8599ef5`, and returned the printed summary (§8). The lines the run itself printed were not kept (§7). Figures tagged
observed come from the summary unless another source is named.
**Scope:** 6 designs (cases 5, 6, 7, 9, 10, reframe), text description only, shadow only. Converter output did not change.

## 1. Verdict

**All three points fail the pre-registered rule. Do not let Jev pick slots, text roles or surface roles.**

| Point | n | Today's rules | Jev | Verdict | Condition that failed |
|---|---|---|---|---|---|
| `o3_slot`: which node fills this slot? | 40 | 39 right | 38 right | **fail**: don't wire it in | no fix at any threshold |
| `o4_text_role`: heading, body, label or legal? | 107 | 46 right | 74 right | **fail**: don't wire it in | leave-one-design-out: the threshold picked on the other five designs (0.5) breaks one row of slate |
| `o4_surface_role`: band, card, button or none? | 80 | 59 right | 37 right | **fail**: don't wire it in | 10 to 27 breaks at every threshold; best Wilson lower bound 0.514 against 0.80 |

All figures observed. A fix is a row where Jev is right and today's rules are wrong; a break is the reverse.

The pre-registered "wrong if" lines:

| Wrong if | Result |
|---|---|
| O3: Jev is right on fewer than 36 of the 40 slots | Not met: 38 of 40 (observed). The point still fails the rule |
| `o4_text_role`: the threshold picked on the other designs causes a break on a held-out one | **Met:** slate, 1 break at 0.5 (observed) |

New held-out designs: **not measured**. None existed when the test was fixed, and #423 is still open.

## 2. Reading the slot question (O3)

- **This sample could hardly pass.** Today's rules differ from the label on one row only, Starbucks' `date` slot, which is
  labelled empty. So one fix was possible. The question's own example of an empty slot is "a `date` slot when no node gives
  a date", which nearly gives that answer. A pass would not have been evidence to wire Jev in.
- **That one label is open to dispute.** The paragraph that the converter and Jev (0.86) both put there says "Our holiday
  menu returns on November 6". With the paragraph as the label there would be nothing to fix, and the point would still
  fail (derived).
- **Both misses are about leaving a slot empty,** not about which node to take: the Starbucks row, and
  reframe's `description` slot, which it wanted empty (0.60) although the label is the "Time: 9:30am – 6:30pm ET" line.
  That second row is the one break.
- **7 of the 40 slots have a single candidate** (observed, plan functions), so Jev was asked only whether to leave them
  empty. It was right on all 7. On the 33 slots with a choice it was right on 31 (derived).
- **Against the first run:** 9 of 20 then, 38 of 40 now (observed). The samples differ: the first was picked mostly from
  disagreements. 9 slots are in both, with the same labels; Jev was right on 6 of them then and on 7 now (derived from
  `docs/jev-shadow-report.md`, `data/debug/jev_shadow_labels.yaml` and §8). This does not show how much the new design of
  the question helped.

## 3. Reading the text question

| Label | Rows | Today's rules right | Jev right |
|---|---|---|---|
| heading | 30 | 17 | 25 |
| body | 29 | 29 | 27 |
| label_eyebrow | 34 | 0 | 8 |
| legal | 14 | 0 | 14 |

Derived, counted from §8. The converter has no `label_eyebrow` or `legal` answer, so it misses those 48 rows by
construction. 22 of Jev's 30 fixes are on them.

- **One row decides the verdict.** Slate's "The task: Test the Slate's limit…" (2833:2116) is labelled body, and Jev calls
  it a heading at 0.65. Without that break the rule would give "wire in at t=0.9" (derived, `report_rule` on the same rows).
  The leave-one-design-out step takes the lowest threshold with a fix and no break, here 0.5, and does not look at accuracy.
  At 0.9, where the table meets the other conditions, there are 19 fixes and no break (observed).
- **That is not a pass.** The rule was fixed before the labels and is not changed after the answers. Choosing 0.9 now, or
  only the `legal` option because all 14 are right, would fit the test to these six designs. Either needs a new
  pre-registration and designs that are not in this test (#423).
- **Labels are the weak option:** 8 of 34 right. Jev calls maap's six menu lines and mammut's three category names
  headings, LEGO's eight piece and point counts body, and mammut's six arrow links, such as "SHOP NOW →", body. The
  pre-registration said that links, item names and numbered titles may be the least settled rows.
- **reframe's five "Reason 1" to "Reason 5" lines** are labelled heading. Jev calls them labels, and the converter calls
  them body, so they count as neither fix nor break.
- **The second break** (slate 2833:2096, 0.45) is below every threshold, so it plays no part in the verdict.

## 4. Reading the surface question

Jev answers `card_surface` on 48 of 80 frames. 14 of those are cards, and all 14 cards are found. The other 34 are 14
bands, 11 buttons and 9 frames labelled `none` (derived, counted from §8). The converter already finds 12 of the 14 cards,
and from the fact the state gives Jev: an inset fill on a different background. So Jev agreeing on those 12 is not
independent evidence, as the pre-registration says.

**The 21 frames today's rules get wrong, by group**, as the pre-registration asks:

| Group | Rows | Fixed by Jev | Fixed at 0.5 or more |
|---|---|---|---|
| Frame covered by one picture (label `none`) | 8 | 3 | 0 |
| Frame that holds only a rule line (label `none`) | 4 | 4 | 4 |
| Other section frame labelled `none` (holds a picture or two that do not cover it) | 5 | 0 | 0 |
| LEGO category tag taken for a button (label `none`) | 2 | 0 | 0 |
| Inset card the converter does not read (label `card_surface`, reframe) | 2 | 2 | 2 |
| **Total** | **21** | **9** | **6** |

Derived from §8 and the O4 state of each frame. The first two groups are the ones the pre-registration called close to
built in: the state gives the fact in a field, and a one-line rule could read it. They hold 7 of the 9 fixes. The two
reframe cards (2833:1568, 2833:1584, both 1.00) are the only fixes on a real card. The state gives their facts too: inset,
on a different background.

**The 31 breaks** (derived), all of them answered `card_surface`:

| Frame | Breaks |
|---|---|
| Section band | 14 of the 20 labelled bands |
| Button | 11 of the 21 labelled buttons: maap's 7 city names, and all 4 buttons that also hold an image |
| maap menu cell | 6 |

**The description may explain some of the breaks, not all of them** (derived from the states):

- **Bands.** All 20 labelled bands reach Jev with their background given as `unknown`, because nothing coloured sits behind
  them. No field says that they are on the page itself. But the state still separates them from cards: every band is edge
  to edge, and every card is inset on a different background.
- **maap's 6 menu cells.** Their background was given as the same as the one behind. The card option asks for a different
  one, and Jev still answered card at 0.85 to 0.91.
- **Buttons.** Nothing marks a frame as a button, on purpose, because that mark would be the converter's own answer. Jev got
  the 10 buttons right that name an action and hold no image. The 11 it missed also differ in other ways: maap's 7 sit on no
  filled frame, and 3 of the 4 with an image are wide.

The point fails as it was asked. A better description would be a new test.

## 5. What this means for #439

- The converter keeps its own heading and card rules. This test gives no ground for a Jev role picker in the judgment half
  of R4.
- What the labels show about today's rules holds without Jev: 13 of 30 headings are read as body, and 2 reframe cards are
  not read as cards (derived, counted from §8).
- The verdicts hold for these six designs. About 90% of their layer names are `mj-*` (brief, not re-run), and the O3 state
  sends layer names and the number of headings the converter found, so the O3 figures may not transfer to other files. The
  O4 state sends neither.

## 6. Labels

- `data/debug/jev_shadow_labels_o4.yaml`, sha256 `305fab6dfaac53ca9a07c1eebecaadc53e13dd5453f38dc5254080d9c87f6b57`. The
  summary printed the same hash as the committed file (observed).
- Two labellers worked separately, without the converter's answers, and agreed on 219 of 227 rows. A third, equally blind,
  settled the other 8 by majority, so on no row did all three differ. This is recorded in the message of commit `090dcd6d`;
  the separate label sets are not in the repo.
- The 8 are LEGO's piece and point counts, labelled `label_eyebrow`. Jev and the converter both call them body, so the
  other label would add no fix and no break. The verdict stays the same (derived, `report_rule` on the changed rows).
- Sources: `visual` 39, 96 and 76 rows, `hand_build` 1, 11 and 4 (slots, texts, surfaces; observed, label file).

## 7. Requests, cost and latency

- **Requests:** 101 (observed, `--o4 --dry-run`). **Every one was answered** (derived): all 227 labelled rows have a Jev
  answer, or the summary would have refused, and each of the 101 requests carries at least one of those rows. A failed
  request leaves its rows without an answer. The summary reads the latest record of each row, so it cannot show whether an
  earlier attempt failed.
- **Cost and latency: not reported.** The totals the run printed were not kept. Tokens and latency per request
  are also in the owner's local `traces/jev_shadow.jsonl`, which git ignores and which was not returned.
- **The branch moved after the run:** `main` was merged into it, and the script's failure handling changed. All
  101 requests are byte-identical before and after (observed, sha256 of every state and question on both commits).

## 8. Printed output (observed, returned 2026-12-28)

Only the heading levels and one blank line were changed, and the owner's introductory note is left out. Feeding
the 227 printed rows back through `--o4 --summary` with the committed labels gives the same tables and verdicts (observed).

labels sha256: 305fab6dfaac53ca9a07c1eebecaadc53e13dd5453f38dc5254080d9c87f6b57

model: jev-1.13.0

### o3_slot (n=40)

| n | agree | disagree | heuristic acc | Jev acc | mean conf right | mean conf wrong |
|---|---|---|---|---|---|---|
| 40 | 39 | 1 | 39/40 | 38/40 | 0.87 | 0.73 |

| case | section | subject | heuristic | Jev | conf | label |
|---|---|---|---|---|---|---|
| 5 | 2833:1629 | heading | 2833:1635 | 2833:1635 | 0.92 | 2833:1635 |
| 5 | 2833:1629 | body | 2833:1637 | 2833:1637 | 0.95 | 2833:1637 |
| 5 | 2833:1693 | body | 2833:1696 | 2833:1696 | 0.86 | 2833:1696 |
| 6 | 2833:1430 | heading | 2833:1434 | 2833:1434 | 0.94 | 2833:1434 |
| 6 | 2833:1430 | body | 2833:1436 | 2833:1436 | 0.95 | 2833:1436 |
| 6 | 2833:1445 | event_name | 2833:1447 | 2833:1447 | 0.60 | 2833:1447 |
| 6 | 2833:1445 | date | 2833:1449 | 2833:1449 | 0.86 | none_of_the_above |
| 6 | 2833:1445 | cta_text | 2833:1451 | 2833:1451 | 0.81 | 2833:1451 |
| 7 | 2833:1870 | body | 2833:1874 | 2833:1874 | 0.79 | 2833:1874 |
| 7 | 2833:1882 | heading | 2833:1886 | 2833:1886 | 0.95 | 2833:1886 |
| 7 | 2833:1882 | body | 2833:1888 | 2833:1888 | 0.96 | 2833:1888 |
| 7 | 2833:1898 | heading | 2833:1901 | 2833:1901 | 0.95 | 2833:1901 |
| 7 | 2833:1898 | body | 2833:1903 | 2833:1903 | 0.94 | 2833:1903 |
| 7 | 2833:1942 | heading | 2833:1945 | 2833:1945 | 0.91 | 2833:1945 |
| 7 | 2833:2041 | col_2 | 2833:2047 | 2833:2047 | 0.71 | 2833:2047 |
| 7 | 2833:2041 | col_4 | 2833:2053 | 2833:2053 | 0.76 | 2833:2053 |
| 7 | 2833:2057 | content | 2833:2062 | 2833:2062 | 0.81 | 2833:2062 |
| 9 | 2833:2085 | heading | 2833:2088 | 2833:2088 | 0.89 | 2833:2088 |
| 9 | 2833:2089 | col_1 | 2833:2096 | 2833:2096 | 0.65 | 2833:2096 |
| 9 | 2833:2089 | col_3 | 2833:2105 | 2833:2105 | 0.75 | 2833:2105 |
| 9 | 2833:2109 | heading_1 | 2833:2116 | 2833:2116 | 0.64 | 2833:2116 |
| 9 | 2833:2117 | body | 2833:2121 | 2833:2121 | 0.93 | 2833:2121 |
| 9 | 2833:2132 | heading | 2833:2138 | 2833:2138 | 0.90 | 2833:2138 |
| 9 | 2833:2132 | cta_text | 2833:2140 | 2833:2140 | 0.64 | 2833:2140 |
| 10 | 2833:1141 | heading | 2833:1145 | 2833:1145 | 0.94 | 2833:1145 |
| 10 | 2833:1141 | body | 2833:1147 | 2833:1147 | 0.96 | 2833:1147 |
| 10 | 2833:1159 | heading | 2833:1163 | 2833:1163 | 0.95 | 2833:1163 |
| 10 | 2833:1168 | heading | 2833:1174 | 2833:1174 | 0.92 | 2833:1174 |
| 10 | 2833:1227 | heading | 2833:1231 | 2833:1231 | 0.95 | 2833:1231 |
| 10 | 2833:1241 | col_1 | 2833:1244 | 2833:1244 | 0.87 | 2833:1244 |
| 10 | 2833:1252 | col_1 | 2833:1255 | 2833:1255 | 0.86 | 2833:1255 |
| 10 | 2833:1263 | col_1 | 2833:1266 | 2833:1266 | 0.81 | 2833:1266 |
| reframe | 2833:1497 | body | 2833:1501 | 2833:1501 | 0.93 | 2833:1501 |
| reframe | 2833:1553 | cta_text | 2833:1557 | 2833:1557 | 0.96 | 2833:1557 |
| reframe | 2833:1566 | event_name | 2833:1570 | 2833:1570 | 0.96 | 2833:1570 |
| reframe | 2833:1566 | date | 2833:1572 | 2833:1572 | 0.97 | 2833:1572 |
| reframe | 2833:1566 | location | 2833:1576 | 2833:1576 | 0.97 | 2833:1576 |
| reframe | 2833:1566 | description | 2833:1574 | none_of_the_above | 0.60 | 2833:1574 |
| reframe | 2833:1589 | cta_text | 2833:1593 | 2833:1593 | 0.96 | 2833:1593 |
| reframe | 2833:1603 | body | 2833:1606 | 2833:1606 | 0.95 | 2833:1606 |

| t | fixes | breaks | n at >= t | Jev correct at >= t | Wilson 95% lower |
|---|---|---|---|---|---|
| 0.5 | 0 | 1 | 40 | 38 | 0.835 |
| 0.6 | 0 | 1 | 40 | 38 | 0.835 |
| 0.7 | 0 | 0 | 35 | 34 | 0.855 |
| 0.8 | 0 | 0 | 31 | 30 | 0.838 |
| 0.9 | 0 | 0 | 23 | 23 | 0.857 |

Leave-one-design-out (threshold picked on the other designs):

| held out | t | fixes | breaks |
|---|---|---|---|
| 10 | none | - | - |
| 5 | none | - | - |
| 6 | none | - | - |
| 7 | none | - | - |
| 9 | none | - | - |
| reframe | none | - | - |

Rule result: don't wire it in (no threshold meets breaks=0, fixes>=1, n>=16, Wilson>=0.80).

### o4_text_role (n=107)

| n | agree | disagree | heuristic acc | Jev acc | mean conf right | mean conf wrong |
|---|---|---|---|---|---|---|
| 107 | 69 | 38 | 46/107 | 74/107 | 0.89 | 0.66 |

| case | section | subject | heuristic | Jev | conf | label |
|---|---|---|---|---|---|---|
| 5 | 2833:1629 | 2833:1633 | body | label_eyebrow | 1.00 | label_eyebrow |
| 5 | 2833:1629 | 2833:1635 | heading | heading | 0.99 | heading |
| 5 | 2833:1629 | 2833:1637 | body | body | 1.00 | body |
| 5 | 2833:1643 | 2833:1647 | body | label_eyebrow | 0.28 | label_eyebrow |
| 5 | 2833:1650 | 2833:1654 | body | label_eyebrow | 0.33 | label_eyebrow |
| 5 | 2833:1660 | 2833:1665 | heading | heading | 0.63 | label_eyebrow |
| 5 | 2833:1660 | 2833:1669 | heading | heading | 0.84 | label_eyebrow |
| 5 | 2833:1660 | 2833:1673 | heading | heading | 0.72 | label_eyebrow |
| 5 | 2833:1660 | 2833:1677 | heading | heading | 0.71 | label_eyebrow |
| 5 | 2833:1660 | 2833:1681 | heading | heading | 0.68 | label_eyebrow |
| 5 | 2833:1660 | 2833:1685 | heading | heading | 0.72 | label_eyebrow |
| 5 | 2833:1693 | 2833:1696 | body | label_eyebrow | 0.60 | label_eyebrow |
| 5 | 2833:1738 | 2833:1742 | body | body | 0.33 | label_eyebrow |
| 5 | 2833:1738 | 2833:1744 | body | legal | 1.00 | legal |
| 6 | 2833:1430 | 2833:1434 | heading | heading | 1.00 | heading |
| 6 | 2833:1430 | 2833:1436 | body | body | 1.00 | body |
| 6 | 2833:1445 | 2833:1447 | heading | heading | 1.00 | heading |
| 6 | 2833:1445 | 2833:1449 | body | body | 1.00 | body |
| 6 | 2833:1455 | 2833:1459 | body | label_eyebrow | 0.80 | label_eyebrow |
| 6 | 2833:1460 | 2833:1464 | body | label_eyebrow | 0.52 | label_eyebrow |
| 6 | 2833:1465 | 2833:1469 | body | label_eyebrow | 0.55 | label_eyebrow |
| 6 | 2833:1470 | 2833:1474 | body | label_eyebrow | 0.37 | label_eyebrow |
| 6 | 2833:1475 | 2833:1488 | body | legal | 1.00 | legal |
| 7 | 2833:1870 | 2833:1874 | body | legal | 0.40 | legal |
| 7 | 2833:1882 | 2833:1886 | heading | heading | 1.00 | heading |
| 7 | 2833:1882 | 2833:1888 | body | body | 1.00 | body |
| 7 | 2833:1898 | 2833:1901 | heading | heading | 0.85 | heading |
| 7 | 2833:1898 | 2833:1903 | body | body | 1.00 | body |
| 7 | 2833:1904 | 2833:1915 | body | heading | 0.96 | heading |
| 7 | 2833:1904 | 2833:1917 | body | body | 1.00 | body |
| 7 | 2833:1924 | 2833:1935 | body | heading | 1.00 | heading |
| 7 | 2833:1924 | 2833:1937 | body | body | 1.00 | body |
| 7 | 2833:1942 | 2833:1945 | heading | heading | 0.84 | heading |
| 7 | 2833:1946 | 2833:1949 | heading | heading | 0.99 | heading |
| 7 | 2833:1946 | 2833:1955 | body | body | 0.75 | label_eyebrow |
| 7 | 2833:1946 | 2833:1959 | body | body | 0.89 | label_eyebrow |
| 7 | 2833:1969 | 2833:1975 | heading | heading | 0.99 | heading |
| 7 | 2833:1969 | 2833:1981 | body | body | 0.73 | label_eyebrow |
| 7 | 2833:1969 | 2833:1985 | body | body | 0.81 | label_eyebrow |
| 7 | 2833:1992 | 2833:1995 | heading | heading | 0.99 | heading |
| 7 | 2833:1992 | 2833:2001 | body | body | 0.63 | label_eyebrow |
| 7 | 2833:1992 | 2833:2005 | body | body | 0.80 | label_eyebrow |
| 7 | 2833:2015 | 2833:2021 | heading | heading | 0.99 | heading |
| 7 | 2833:2015 | 2833:2027 | body | body | 0.77 | label_eyebrow |
| 7 | 2833:2015 | 2833:2031 | body | body | 0.83 | label_eyebrow |
| 7 | 2833:2041 | 2833:2047 | body | heading | 0.27 | label_eyebrow |
| 7 | 2833:2041 | 2833:2053 | body | body | 0.60 | label_eyebrow |
| 7 | 2833:2057 | 2833:2062 | body | body | 0.28 | body |
| 7 | 2833:2067 | 2833:2070 | body | legal | 1.00 | legal |
| 7 | 2833:2067 | 2833:2072 | body | legal | 1.00 | legal |
| 9 | 2833:2085 | 2833:2088 | heading | heading | 0.93 | heading |
| 9 | 2833:2089 | 2833:2096 | body | label_eyebrow | 0.45 | body |
| 9 | 2833:2089 | 2833:2105 | body | body | 0.47 | body |
| 9 | 2833:2109 | 2833:2116 | body | heading | 0.65 | body |
| 9 | 2833:2117 | 2833:2121 | body | body | 0.97 | body |
| 9 | 2833:2132 | 2833:2138 | heading | heading | 1.00 | heading |
| 9 | 2833:2149 | 2833:2153 | body | heading | 0.60 | heading |
| 9 | 2833:2149 | 2833:2166 | body | legal | 1.00 | legal |
| 9 | 2833:2149 | 2833:2168 | body | legal | 1.00 | legal |
| 9 | 2833:2149 | 2833:2170 | body | legal | 1.00 | legal |
| 10 | 2833:1141 | 2833:1145 | heading | heading | 1.00 | heading |
| 10 | 2833:1141 | 2833:1147 | body | body | 1.00 | body |
| 10 | 2833:1159 | 2833:1163 | heading | heading | 1.00 | heading |
| 10 | 2833:1159 | 2833:1165 | body | body | 1.00 | body |
| 10 | 2833:1159 | 2833:1167 | body | body | 0.51 | label_eyebrow |
| 10 | 2833:1168 | 2833:1174 | heading | heading | 1.00 | heading |
| 10 | 2833:1176 | 2833:1181 | body | heading | 0.99 | heading |
| 10 | 2833:1176 | 2833:1183 | body | body | 0.99 | body |
| 10 | 2833:1176 | 2833:1185 | body | body | 0.68 | label_eyebrow |
| 10 | 2833:1176 | 2833:1192 | body | heading | 1.00 | heading |
| 10 | 2833:1176 | 2833:1194 | body | body | 0.99 | body |
| 10 | 2833:1176 | 2833:1196 | body | body | 0.57 | label_eyebrow |
| 10 | 2833:1197 | 2833:1202 | body | heading | 0.97 | heading |
| 10 | 2833:1197 | 2833:1204 | body | body | 1.00 | body |
| 10 | 2833:1197 | 2833:1206 | body | body | 0.61 | label_eyebrow |
| 10 | 2833:1197 | 2833:1213 | body | heading | 0.99 | heading |
| 10 | 2833:1197 | 2833:1215 | body | body | 1.00 | body |
| 10 | 2833:1197 | 2833:1217 | body | body | 0.57 | label_eyebrow |
| 10 | 2833:1227 | 2833:1231 | heading | heading | 1.00 | heading |
| 10 | 2833:1227 | 2833:1233 | body | body | 1.00 | body |
| 10 | 2833:1227 | 2833:1235 | body | body | 0.57 | label_eyebrow |
| 10 | 2833:1241 | 2833:1244 | heading | heading | 0.92 | label_eyebrow |
| 10 | 2833:1252 | 2833:1255 | heading | heading | 0.96 | label_eyebrow |
| 10 | 2833:1263 | 2833:1266 | heading | heading | 0.96 | label_eyebrow |
| 10 | 2833:1270 | 2833:1287 | body | legal | 1.00 | legal |
| 10 | 2833:1270 | 2833:1289 | body | legal | 0.91 | legal |
| 10 | 2833:1270 | 2833:1291 | body | legal | 1.00 | legal |
| reframe | 2833:1497 | 2833:1501 | body | body | 0.60 | body |
| reframe | 2833:1508 | 2833:1514 | body | label_eyebrow | 0.47 | heading |
| reframe | 2833:1508 | 2833:1516 | body | body | 0.99 | body |
| reframe | 2833:1517 | 2833:1523 | body | label_eyebrow | 0.37 | heading |
| reframe | 2833:1517 | 2833:1525 | body | body | 0.99 | body |
| reframe | 2833:1526 | 2833:1532 | body | label_eyebrow | 0.59 | heading |
| reframe | 2833:1526 | 2833:1534 | body | body | 0.99 | body |
| reframe | 2833:1535 | 2833:1541 | body | label_eyebrow | 0.73 | heading |
| reframe | 2833:1535 | 2833:1543 | body | body | 0.97 | body |
| reframe | 2833:1544 | 2833:1550 | body | label_eyebrow | 0.59 | heading |
| reframe | 2833:1544 | 2833:1552 | body | body | 0.99 | body |
| reframe | 2833:1566 | 2833:1570 | heading | heading | 1.00 | heading |
| reframe | 2833:1566 | 2833:1572 | body | body | 0.80 | body |
| reframe | 2833:1566 | 2833:1574 | body | body | 0.89 | body |
| reframe | 2833:1566 | 2833:1576 | body | body | 0.92 | body |
| reframe | 2833:1582 | 2833:1586 | body | heading | 1.00 | heading |
| reframe | 2833:1582 | 2833:1588 | body | body | 1.00 | body |
| reframe | 2833:1603 | 2833:1606 | body | legal | 0.75 | legal |
| reframe | 2833:1607 | 2833:1610 | body | legal | 1.00 | legal |
| reframe | 2833:1607 | 2833:1612 | body | legal | 0.79 | legal |

| t | fixes | breaks | n at >= t | Jev correct at >= t | Wilson 95% lower |
|---|---|---|---|---|---|
| 0.5 | 26 | 1 | 96 | 68 | 0.611 |
| 0.6 | 24 | 1 | 88 | 66 | 0.650 |
| 0.7 | 22 | 0 | 78 | 63 | 0.707 |
| 0.8 | 20 | 0 | 69 | 61 | 0.788 |
| 0.9 | 19 | 0 | 59 | 56 | 0.861 |

Leave-one-design-out (threshold picked on the other designs):

| held out | t | fixes | breaks |
|---|---|---|---|
| 10 | 0.7 | 7 | 0 |
| 5 | 0.7 | 2 | 0 |
| 6 | 0.7 | 2 | 0 |
| 7 | 0.7 | 4 | 0 |
| 9 | 0.5 | 4 | 1 |
| reframe | 0.7 | 4 | 0 |

Rule result: don't wire it in (leave-one-design-out break).

### o4_surface_role (n=80)

| n | agree | disagree | heuristic acc | Jev acc | mean conf right | mean conf wrong |
|---|---|---|---|---|---|---|
| 80 | 37 | 43 | 59/80 | 37/80 | 0.82 | 0.68 |

| case | section | subject | heuristic | Jev | conf | label |
|---|---|---|---|---|---|---|
| 5 | 2833:1624 | 2833:1624 | section_band | section_band | 0.65 | none |
| 5 | 2833:1629 | 2833:1629 | section_band | card_surface | 0.88 | section_band |
| 5 | 2833:1655 | 2833:1655 | section_band | none | 0.69 | none |
| 5 | 2833:1660 | 2833:1660 | section_band | card_surface | 0.43 | section_band |
| 5 | 2833:1660 | 2833:1664 | none | card_surface | 0.88 | none |
| 5 | 2833:1660 | 2833:1668 | none | card_surface | 0.89 | none |
| 5 | 2833:1660 | 2833:1672 | none | card_surface | 0.91 | none |
| 5 | 2833:1660 | 2833:1676 | none | card_surface | 0.89 | none |
| 5 | 2833:1660 | 2833:1680 | none | card_surface | 0.89 | none |
| 5 | 2833:1660 | 2833:1684 | none | card_surface | 0.85 | none |
| 5 | 2833:1687 | 2833:1687 | section_band | none | 0.65 | none |
| 5 | 2833:1697 | 2833:1700 | button_fill | card_surface | 0.92 | button_fill |
| 5 | 2833:1697 | 2833:1704 | button_fill | card_surface | 0.93 | button_fill |
| 5 | 2833:1697 | 2833:1708 | button_fill | card_surface | 0.95 | button_fill |
| 5 | 2833:1710 | 2833:1713 | button_fill | card_surface | 0.91 | button_fill |
| 5 | 2833:1710 | 2833:1717 | button_fill | card_surface | 0.93 | button_fill |
| 5 | 2833:1710 | 2833:1721 | button_fill | card_surface | 0.92 | button_fill |
| 5 | 2833:1710 | 2833:1725 | button_fill | card_surface | 0.93 | button_fill |
| 5 | 2833:1738 | 2833:1738 | section_band | card_surface | 0.51 | section_band |
| 6 | 2833:1425 | 2833:1425 | section_band | section_band | 0.64 | none |
| 6 | 2833:1430 | 2833:1430 | section_band | card_surface | 0.60 | section_band |
| 6 | 2833:1430 | 2833:1438 | button_fill | button_fill | 0.47 | button_fill |
| 6 | 2833:1475 | 2833:1475 | section_band | section_band | 0.39 | section_band |
| 7 | 2833:1870 | 2833:1870 | section_band | card_surface | 0.33 | section_band |
| 7 | 2833:1875 | 2833:1875 | section_band | section_band | 0.45 | none |
| 7 | 2833:1882 | 2833:1882 | section_band | card_surface | 0.72 | section_band |
| 7 | 2833:1882 | 2833:1890 | button_fill | button_fill | 0.87 | button_fill |
| 7 | 2833:1892 | 2833:1892 | section_band | none | 0.37 | none |
| 7 | 2833:1904 | 2833:1904 | card_surface | card_surface | 1.00 | card_surface |
| 7 | 2833:1904 | 2833:1912 | button_fill | card_surface | 0.23 | none |
| 7 | 2833:1904 | 2833:1919 | button_fill | button_fill | 0.99 | button_fill |
| 7 | 2833:1924 | 2833:1924 | card_surface | card_surface | 1.00 | card_surface |
| 7 | 2833:1924 | 2833:1932 | button_fill | card_surface | 0.32 | none |
| 7 | 2833:1924 | 2833:1939 | button_fill | button_fill | 0.99 | button_fill |
| 7 | 2833:1946 | 2833:1946 | card_surface | card_surface | 1.00 | card_surface |
| 7 | 2833:1946 | 2833:1961 | button_fill | button_fill | 0.96 | button_fill |
| 7 | 2833:1969 | 2833:1969 | card_surface | card_surface | 1.00 | card_surface |
| 7 | 2833:1969 | 2833:1987 | button_fill | button_fill | 0.97 | button_fill |
| 7 | 2833:1992 | 2833:1992 | card_surface | card_surface | 1.00 | card_surface |
| 7 | 2833:1992 | 2833:2007 | button_fill | button_fill | 0.95 | button_fill |
| 7 | 2833:2015 | 2833:2015 | card_surface | card_surface | 1.00 | card_surface |
| 7 | 2833:2015 | 2833:2033 | button_fill | button_fill | 0.95 | button_fill |
| 7 | 2833:2035 | 2833:2035 | section_band | none | 0.37 | none |
| 7 | 2833:2057 | 2833:2057 | card_surface | card_surface | 1.00 | card_surface |
| 9 | 2833:2074 | 2833:2074 | section_band | section_band | 0.21 | section_band |
| 9 | 2833:2079 | 2833:2079 | section_band | section_band | 0.49 | none |
| 9 | 2833:2117 | 2833:2117 | section_band | card_surface | 0.80 | section_band |
| 9 | 2833:2117 | 2833:2123 | button_fill | card_surface | 0.61 | button_fill |
| 9 | 2833:2127 | 2833:2127 | section_band | none | 0.72 | none |
| 9 | 2833:2132 | 2833:2132 | section_band | card_surface | 0.69 | section_band |
| 9 | 2833:2144 | 2833:2144 | section_band | none | 0.72 | none |
| 9 | 2833:2149 | 2833:2149 | section_band | card_surface | 0.44 | section_band |
| 10 | 2833:1136 | 2833:1136 | section_band | section_band | 0.73 | none |
| 10 | 2833:1141 | 2833:1141 | section_band | card_surface | 0.77 | section_band |
| 10 | 2833:1141 | 2833:1149 | button_fill | button_fill | 0.87 | button_fill |
| 10 | 2833:1141 | 2833:1152 | button_fill | button_fill | 0.89 | button_fill |
| 10 | 2833:1154 | 2833:1154 | section_band | none | 0.27 | none |
| 10 | 2833:1159 | 2833:1159 | section_band | card_surface | 0.87 | section_band |
| 10 | 2833:1168 | 2833:1168 | section_band | card_surface | 0.71 | section_band |
| 10 | 2833:1222 | 2833:1222 | section_band | section_band | 0.45 | none |
| 10 | 2833:1227 | 2833:1227 | section_band | card_surface | 0.85 | section_band |
| reframe | 2833:1492 | 2833:1492 | section_band | section_band | 0.72 | none |
| reframe | 2833:1497 | 2833:1497 | section_band | card_surface | 0.37 | section_band |
| reframe | 2833:1497 | 2833:1503 | button_fill | card_surface | 0.55 | button_fill |
| reframe | 2833:1508 | 2833:1508 | card_surface | card_surface | 1.00 | card_surface |
| reframe | 2833:1517 | 2833:1517 | card_surface | card_surface | 1.00 | card_surface |
| reframe | 2833:1526 | 2833:1526 | card_surface | card_surface | 1.00 | card_surface |
| reframe | 2833:1535 | 2833:1535 | card_surface | card_surface | 1.00 | card_surface |
| reframe | 2833:1544 | 2833:1544 | card_surface | card_surface | 1.00 | card_surface |
| reframe | 2833:1553 | 2833:1553 | section_band | section_band | 0.69 | section_band |
| reframe | 2833:1553 | 2833:1557 | button_fill | card_surface | 1.00 | button_fill |
| reframe | 2833:1561 | 2833:1561 | section_band | section_band | 0.21 | none |
| reframe | 2833:1566 | 2833:1566 | section_band | section_band | 0.93 | section_band |
| reframe | 2833:1566 | 2833:1568 | none | card_surface | 1.00 | card_surface |
| reframe | 2833:1577 | 2833:1577 | section_band | card_surface | 0.20 | none |
| reframe | 2833:1582 | 2833:1582 | section_band | section_band | 0.91 | section_band |
| reframe | 2833:1582 | 2833:1584 | none | card_surface | 1.00 | card_surface |
| reframe | 2833:1589 | 2833:1589 | section_band | section_band | 0.65 | section_band |
| reframe | 2833:1589 | 2833:1593 | button_fill | card_surface | 0.97 | button_fill |
| reframe | 2833:1597 | 2833:1597 | section_band | section_band | 0.44 | none |

| t | fixes | breaks | n at >= t | Jev correct at >= t | Wilson 95% lower |
|---|---|---|---|---|---|
| 0.5 | 6 | 27 | 62 | 31 | 0.379 |
| 0.6 | 6 | 25 | 60 | 31 | 0.393 |
| 0.7 | 4 | 22 | 51 | 27 | 0.395 |
| 0.8 | 2 | 19 | 44 | 25 | 0.422 |
| 0.9 | 2 | 10 | 32 | 22 | 0.514 |

Leave-one-design-out (threshold picked on the other designs):

| held out | t | fixes | breaks |
|---|---|---|---|
| 10 | none | - | - |
| 5 | none | - | - |
| 6 | none | - | - |
| 7 | none | - | - |
| 9 | none | - | - |
| reframe | none | - | - |

Rule result: don't wire it in (no threshold meets breaks=0, fixes>=1, n>=16, Wilson>=0.80).
