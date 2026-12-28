# O1 spike: DSL tree compiled to MJML (CE-19, #437)

Question: does compiling email HTML from the Figma node tree beat today's template filling on the per-section fidelity
gate? Spec: [`architecture/dsl-compiler.md`](architecture/dsl-compiler.md). Plan:
[`ce-19-o1-spike.md`](../.agents/plans/ce-19-o1-spike.md). The verdict decides whether CE-20 (#438) is sliced.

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

One score was read at planning, from hand-written MJML and not from this compiler, and it changed a rule of the spec:

- maap's `2833:1660` holds six rows of "text + arrow". The spec said to stack such a row vertically (FR5). Hand-written MJML
  scored 0.9448 stacked and 0.9886 side by side, against a baseline of 0.9886 (observed at planning, 2026-12-28, pinned
  image).
- FR5 was then changed to a side-by-side table row, which the spec already named as the fallback (N4). The rule keys on
  Figma structure, and the shape appears in all seven cases, 17 times (observed).
- With the original FR5 this section would be 0.0438 below its baseline (derived: 0.9886 - 0.9448), so condition 1 would
  fail and the verdict would be "stay on templates". A reader who does not accept the change should use that verdict.

The expected tree for maap was written to `app/design_sync/dsl/tests/golden/maap_body.json` and checked against
`structure.json` before the first score.
