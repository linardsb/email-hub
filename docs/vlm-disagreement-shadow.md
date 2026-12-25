# VLM on Jev-heuristic disagreement, shadow (CE-18)

**Issue:** #436, plan `.agents/plans/ce-18-vlm-disagreement-shadow.md`.
**Status: not yet run.** This page holds the pre-registration and the run commands. Results are added after the owner's run.
**Scope:** offline only. No converter output changes, and no model answer is applied anywhere.

Three sources name a section's type (hero, footer, nav and so on):

- the **heuristic**: the converter's own rules, which decide the output
- **Jev**: the text classifier measured in `docs/jev-shadow-report.md`
- the **VLM**: a vision model that sees a picture of the section

The question is whether the VLM names the type better than Jev where Jev and the heuristic disagree.

## 1. Pre-registration

Fixed in the commit that adds this page, before any VLM answer exists.

**What was already known.** The labels and Jev's answers were public before this page (PR #413). Only the rule, rows, prompt,
crops and model are fixed ahead of the VLM's answers.

| Item | Fixed value |
|---|---|
| Disagreement | a labelled `o1_type` row in `data/debug/jev_shadow_labels.yaml` where `heuristic` differs from `jev` |
| Rows | the 37 such rows, with the answers stored in that file. The script refuses any other version of it: sha256 `a0f40fcb7126ba6758a581de6d465136431f25436752461b7596c8778c62216c` |
| Baseline | on the 37 rows the heuristic is wrong on 24, and Jev is right on 20 of those 24 (observed, counted from the labels file). Jev is wrong on the other 13 by definition: the heuristic is right there and Jev disagrees |
| Model | `claude-opus-5-5` on Anthropic, `max_tokens` 4096, no `temperature` sent. A repeat run may therefore differ |
| Prompt | `VLMSectionClassifier.request_sections` in `app/design_sync/vlm_classifier.py`, wording unchanged from before this ticket |
| Image | the section's box cut from `data/debug/<case>/reference_1x.png` at its own size, no upscaling |
| Also sent | the section's position ("Frame 3/15"), its Figma node id, and the constant name `section`. Real layer names are left out: they are mostly `mj-*`, which other designs do not have |
| Calls | one per section, one sample per section |

**Unusable answers.** An answer that arrives but cannot be used is final. It is stored with no type and confidence 0, and
counts as wrong in every x/24, y/13 and z/37 figure. Confidence 0 is below every threshold, so the row leaves the
threshold table's n. These are unusable:

- no JSON, or a single object where the prompt asks for an array
- the node id missing or different
- a type outside the vocabulary, or `unknown` (the classifier turns unlisted types into `unknown`)
- a confidence that is not a number from 0 to 1. If only the confidence is missing, the type is kept with confidence 0
- an answer cut off by `max_tokens`, which includes the model's thinking. The report will name any row that used all 4,096

Every raw answer is stored, and the report will list the unusable ones separately.

**No answer.** A call that gets no response is not stored, and the run stops there. A rerun asks only the rows still
missing. Any missing row blocks the verdict.

**Known before the run**, and not a reason to drop or change a row afterwards:

- Two rows, `reframe` 2833:1553 and 2833:1589, no longer disagree. The converter now calls both `cta`, which is also the
  label (observed). The verdict still uses all 37 stored rows. As a second view, the report will also give the VLM's count
  on the other 22 heuristic errors, where Jev is right on 18 (derived: 20 - 2).
- Row `10` 2833:1270 is labelled `footer`, but its legal text is not visible in the reference image: the crop shows a logo
  and social icons on black. Jev was given the text. The row counts against the VLM as it stands.
- 15 of the 37 crops are under 200 px on one side (observed), where small detail is harder to read.

**Two verdict lines**, both printed by `scripts/vlm_shadow_report.py --summary`:

1. *Rule result*: the #413 rule, by the same code that judged Jev (`report_rule` in `scripts/jev_shadow_report.py`). At some
   confidence threshold: breaks = 0, fixes >= 1, n >= 16 and Wilson 95% lower bound >= 0.80, with no break when each design
   is left out in turn. With all 37 answers above the threshold, the bound needs 35 right (derived: 35/37 gives 0.823, 34/37 gives 0.787).
2. *Versus Jev*: "better" only if the VLM is right on more of the 24 rows than Jev's 20. Otherwise the ticket's "wrong if" is met.

After the run, a change to the prompt, crops, rows, model or rule voids the stored answers and needs a new paid run.

## 2. How to run it

The owner runs this once, with their own key. It makes one unscored smoke call and 37 measured calls. Expected cost is well under
$1. The derived ceiling is about $3.25: 38 calls x 4,096 output tokens x $20 per million = $3.11, plus about 27,000 input
tokens at $4 per million (expected) = $0.11. Each rerun adds one smoke call, and the SDK may retry a lost connection or a
server error. The recorded latency includes such retries.

```bash
git fetch origin archon/task-dynamous-community-archon-softwar-b07ebe066bca1d2f
git worktree add --detach ../email-hub-436 FETCH_HEAD && cd ../email-hub-436
```

Run this line alone, then paste the key and press return. Nothing is shown.

```bash
printf 'Anthropic key: '; read -rs AI__API_KEY; echo; export AI__API_KEY AI__PROVIDER=anthropic
```

```bash
uv run python scripts/vlm_shadow_report.py --run
```

If it stops, run that last command again: it keeps the stored answers and asks only the missing rows. When it says every
row has an answer:

```bash
unset AI__API_KEY AI__PROVIDER
git add data/debug/vlm_shadow_results.jsonl
git commit -m "chore(design-sync): record VLM shadow answers (#436)"
pnpm --dir cms install --frozen-lockfile
git push origin HEAD:archon/task-dynamous-community-archon-softwar-b07ebe066bca1d2f
```

The frontend install is there because the pre-push hook may run the full `make check`, which takes several minutes. When the
push is done, `cd` back and run `git worktree remove ../email-hub-436`.
