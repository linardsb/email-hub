# Feature: held-out corpus of non-Email-Love designs (CE-5, #423)

The following plan should be complete, but validate documentation, codebase patterns and task sanity before you start implementing. Pay attention to the names of existing utils, types and models, and import from the right files.

Base: origin/main `3e9f6894` (observed: `git log -1 origin/main`, 2026-12-02). All `file:line` refs below were read at that head. Branch: `feat/ce-5-held-out-corpus`, cut from `origin/main`.

**Status at planning: inputs partly in hand.** The user supplied six Figma Community frames (table F below). The raw pulls need the user's `FIGMA_TOKEN` and had not run when this plan was written, so every per-case figure (section count, coverage, failures) is `expected` until Task 1 runs. Task 1 is a probe with a stop rule; nothing after it starts until its table is filled in this plan's AMENDMENTS.

## Input files (F)

| # | File (Community title) | file key | frame node | builder (from title) | status |
|---|---|---|---|---|---|
| F1 | Free Email Templates | `13TliqRlzj5udeyv8ogBwy` | `1:3414` | unknown | candidate |
| F2 | a fresh Emailify Template | `XzhsspprwlpQMvCZ3nyznz` | `6:25` | Emailify plugin | candidate |
| F3 | Boody Emailify Template | `YzHFr6iPQ6zkyMEMzaqzD3` | `1:5` | Emailify plugin | candidate |
| F4 | Free Klaviyo Email Templates (50+) \| Figma to HTML \| Email Love | `1778rV4XlozvYT9VwJ0nZF` | `7:3` | Email Love (title) | expected to fail the probe; control only |
| F5 | Free Email Design Templates for Ecommerce | `qxSWLWUQJuhC7fF002sB7H` | `1:80` | unknown | candidate |
| F6 | Free HTML Email Templates - Design System | `FknyKhH195uM0ovPlOYFbS` | `0:542` | unknown | candidate |

Builders: F2 and F3 are both Emailify, so the candidates cover at most four builders (unknown F1, Emailify, unknown F5, unknown F6). The ticket says "ideally" different builders; the report states the real spread.

Licence: free Figma Community files are published under CC BY 4.0, which requires credit to the creator (observed: help.figma.com/hc/en-us/articles/360042296374, "Free files are published under an Attribution 4.0 International (CC BY 4.0) license"). Each file's Community page (creator name, "Free") was not fetchable by agent (403) and is confirmed by the user in Task 0.

## Decisions taken in this plan (inherited or local)

| # | Decision | Source |
|---|---|---|
| D1 | `held_out` lives on the gate's `CaseBaseline` (the CE-1 plan's forward-reference: "CE-5 #423 adds a `held_out` flag to baseline cases", `.agents/plans/ce-1-fidelity-baseline-gate.md:88`), filled at stamp time from a new `CaseManifest.held_out` in the per-case manifest. One source of truth (the per-case manifest), one copy the gate reads offline (the baseline) | inherited (CE-1) |
| D2 | Held-out drops still fail the gate. The report prints held-out rows in a separate block with their own verdict line, so a reader sees them apart; the epic convention is "no per-section drop on the held-out cases beyond the margin" | inherited (epic #439 conventions) |
| D3 | Case ids `11`, `12`, `13`, … assigned in F order to files that pass the probe. Numeric ids are already covered by the large-file exemption regex (`.pre-commit-config.yaml:29`, `\d+`) and `_case_sort_key` (`fidelity_gate.py:363`) | local |
| D4 | Qualifying rule (non-Email-Love), written before any file is read: a file qualifies if its `mj-*` name share is below 50%. Corpus range is 87–99% (observed, table E1). Auto-layout share is reported, not used as a filter: a file with full auto-layout and its own names still tests transfer of names | local; user may override (Q1) |
| D5 | Reference image = the Figma render the extract writes (`design.png` at `FIDELITY_FIGMA_SCALE` 2.0, `app/design_sync/tuning.py:40`, `extract.py:142`), copied to `email-templates/training_HTML/for_converter_engine/<dir>/visual_design.png` (gitignored by `.gitignore:298`) so both scripts' existing `*ual_design.png` glob finds it | local |
| D6 | Per-case manifests pin current behaviour only (section count, a few required strings): held-out cases measure transfer, they are not a to-do list. No `known_failures` rows, no `target_sections` (both optional: ladder target prints `?`, count gates skip; inventory §3) | local |
| D7 | `export-case-assets.py` reads the file key from the case's per-case manifest `figma_file`, falling back to today's constant | local |

## Evidence

| # | What | Result |
|---|---|---|
| E1 | Coverage of the 7 existing cases (`structure_coverage.py`, scratchpad, over committed `structure.json`) | nodes / frame-like / auto-layout / `mj-%`: 5 122/86/86/93 · 6 67/45/45/96 · 7 204/145/145/89 · 8 111/76/76/99 · 9 98/71/71/88 · 10 157/109/109/90 · reframe 132/93/93/87. Auto-layout frames sum 625 = CE-6 PR #474's "625 of 625" (observed 2026-12-02; derived sum) |
| E2 | Local `raw_figma.json` for cases 5–10/reframe | absent on this machine (observed, filesystem-wide find). E1 therefore reads `structure.json`; the same probe runs on the new structures for a like-for-like column |
| E3 | Does the test path run the auto-layout fallback? | yes: `run_case_conversion` (`regression_runner.py:48-61`) → `EmailDesignDocument.from_legacy` → `normalize_tree` (`email_design_document.py:1590`), which includes `_infer_auto_layout` (`tree_normalizer.py:192`) |
| E4 | Is `held_out` read anywhere today? | no. `CaseManifest` (`manifest_schema.py:61-75`) ignores unknown keys; `CaseBaseline` (`fidelity_gate.py:83-89`) forbids them (`_Strict`, `:73-74`) |
| E5 | `export-case-assets.py` file key | hardcoded `FILE_KEY = "VUlWjZGAEVZr3mK1EawsYR"` (`scripts/export-case-assets.py:30`), no override; reads node ids from committed `expected.html` (`:39`, `:58-64`) |
| E6 | `extract.py --figma-url` output dir | `<output-dir>/<file_key[:12]>/` (`extract.py:239-241`, `:448`); per-campaign mode fetches the whole file for tokens when none are cached (`:282-288`) |
| E7 | Wave-2 state | issues CLOSED: CE-6 #424, CE-7 #425, CE-8 #426, CE-9 #427, CE-10 #428, CE-11 #429 (and CE-2, CE-3); CE-6 merged as `b9cccdf8` (#474), CE-8 as `3e9f6894` (#516). Open: CE-12 #430, CE-18 #436 (observed, `gh issue view` + `git log`, 2026-12-02) |
| E8 | Tests that pick up any `data/debug/*` case without a list edit | `discover_cases` (`regression_runner.py:32-35`, `*/manifest.yaml`) → `test_converter_data_regression.py` (manifest tests, `TestFixtureFreshness`), `test_document_v2.py:43`; `*/structure.json` globs → `test_bridge_roundtrip.py:423-427`, `TestSizingCapture` (`test_converter_data_regression.py:556-590`: every node has sizing, wrap iff auto-layout, root FIXED); `_live_cases` (structure + tokens + `expected.html`) → `test_icon_label_columns.py:352-357`, `test_button_icon_exclusion.py`, `test_image_caption_columns.py`, `test_vml_button_paths.py` (observed, grep) |
| E9 | Runner and stamp share one scorer | `fidelity_runner.score_conversion` calls `score_rendered_case` (`fidelity_runner.py:67-81`); `score_rendered_case` reads `DEBUG_DIR / case` (`fidelity_gate.py:195`), so a unit test on a copied case monkeypatches `fidelity_gate.DEBUG_DIR` |

## Feature Description

Every corpus case was built with the Email Love plugin: full auto-layout and 87–99% `mj-*` layer names (E1). Converter fixes are tuned on those files, so nothing shows whether a fix transfers to a design built another way. This ticket adds three or more designs from other builders as `held_out` cases: committed inputs, a snapshot, a ladder row, an A3 row and per-section gate baselines, reported separately. It also measures auto-layout coverage and naming per file, which settles the P2 wrong-if ("a real client file has no `layoutMode`").

## User Story

As the engineer working the converter fidelity epic
I want every converter fix scored on designs it was never tuned on
So that a fix that only works for Email Love files shows up as a held-out drop before it merges

## Problem Statement

- 7 of 7 cases are Email Love (E1); P2/P5 transfer claims and the Jev name-leak concern cannot be tested.
- The gate has no notion of held-out cases (E4); a held-out drop would be indistinguishable from a tuned-case drop.
- `export-case-assets.py` can only fetch from the Email Love file (E5).

## Solution Statement

Probe the six raw pulls, keep the qualifying files, commit them as cases 11+ with `held_out: true`, add a `held_out` flag to the gate baseline and a separate held-out block in the gate report and A3 output, wire the cases into every must-join list, stamp the baseline, and write `docs/held-out-corpus.md` with coverage, naming and per-section scores.

## Out of Scope / Non-Goals

- No converter (non-test) module change; no fixing of anything the held-out cases expose. Failures go in the report as observations.
- Not adding the new cases to optional per-feature lists: `content_checks.py:41`, `test_unsubscribe_links.py:47`, `test_outlook_ghost_arithmetic.py:56`, `test_jev_shadow_state.py:29`, `test_html_formatter.py:604`, `test_font_stacks.py:391`, `test_button_icon_exclusion.py:565`, `test_snapshot_regression.py:148-198` maps, `scripts/extract-snapshot-cases.py`. Listed as follow-ups.
- Not hand-labelling Jev o1/o2 for the new cases (needs labels and `DESIGN_SYNC__JEV_API_KEY`, `scripts/jev_shadow_report.py:62-71`, `:266-271`); see Q3.
- Not re-measuring at the CE-1 merge commit (Q2).
- No `target_sections` and no `known_failures` rows (D6).

## Feature Metadata

**Feature Type**: Enhancement (measurement corpus + gate reporting)
**Estimated Complexity**: Medium (≈60 lines of gate/script/test code, expected; the rest is fixture data)
**Primary Systems Affected**: `data/debug/`, `app/design_sync/fidelity_gate.py`, design_sync tests, fidelity scripts, docs
**Dependencies**: user-run `FIGMA_TOKEN` steps (Tasks 1, 7); Docker/Colima for the pinned gate image; local Playwright for A3

## Related Work

**Implements**: #423 (CE-5) · **Epic**: #439, `.agents/plans/converter-epic-slices.md:113-118`

**Back-references**: `.agents/plans/ce-1-fidelity-baseline-gate.md` (baseline schema, re-stamp, `held_out` forward-ref at `:88`); `.agents/plans/ce-3-corpus-refresh.md` (add-a-case path, user-run token step, `.secrets.baseline` and `.gitignore` housekeeping); `.agents/plans/ce-6-sizing-fields.md` (P2 counts, wrong-if deferred to CE-5).

**Forward-references**: CE-19 #437 spike uses "maap plus one held-out design" (Q7, slices `:9`); CE-16 #434 and CE-6's wrong-if read this report; CE-15 #433 / CE-18 #436 own the P5 transfer half if Q3 says so.

## Deferred Items Touching This Plan

Grep run 2026-12-02 over `.agents/deferred-items.json` (`status: deferred`) for every path below plus "held", "CE-5", "#423".

| id | match | decision | why |
|----|-------|----------|-----|
| `phase-53.7-asset-reexport-prerequisite` | `export-case-assets`, `score-fidelity` | carry forward (note appended) | New cases commit their gate assets (gate half stays solved); A3 still reads untracked `visual_design.png` |
| `ce-3-file-wide-tokens-body-font` | `manifest.yaml`, tokens | carry forward (note appended) | Each new `tokens.json` is also a whole-file token set (E6); the body-font pick applies to them too. Report records which font each case gets |
| `phase-53-a2-advisory-section-gate` | `ladder_harness`, `manifest.yaml` | avoid | No `target_sections` for new cases (D6), so no count gate runs on them |
| `phase-53-d3-mammut-below-candidate-undercount` | `ladder_harness`, `manifest.yaml` | avoid | Only new ladder rows are appended |
| `ce-9-peel-row-fixed-width-wrap` | `score-fidelity` | avoid | No scorer or composer change |
| `tech-debt-19-design-sync-flag-cull-deeper` | `jev_shadow` | avoid | No flag change |

---

## CONTEXT REFERENCES

### Relevant Codebase Files (read before implementing)

- `app/design_sync/diagnose/extract.py:216-362` — extract flow, per-campaign parse, token fallback, `design.png` capture
- `scripts/resync-case-structure.py` — re-parse a committed `raw_figma.json` with today's parser (CE-3)
- `app/design_sync/fidelity_gate.py:73-110` (schema), `:184-244` (`score_rendered_case`, loads the per-case manifest at `:228`), `:262-360` (`SectionRow`, `GateReport.format`, `compare`), `:434-438` (`gated_cases`), `:506-560` (`restamp`)
- `app/design_sync/tests/manifest_schema.py:61-75` (`CaseManifest`)
- `app/design_sync/tests/test_fidelity_gate.py:54` (`CASES`), `:295-316` (baseline covers every case; committed inputs; assets)
- `app/design_sync/tests/test_fidelity_runner.py:40` (`CASES`)
- `app/design_sync/tests/ladder_harness.py:46` (`_CASE_IDS`), `:80-88` (`load_target_sections`), `:258-259` (`?` target)
- `app/design_sync/tests/test_snapshot_regression.py:54-60` (top-level manifest, `status: active`), `:228-243`
- `app/design_sync/tests/test_converter_data_regression.py` `TestFixtureFreshness` / `_KNOWN_LAGGING_KEYS` (schema freshness, CE-3)
- `scripts/score-fidelity-cases.py:33-41`, `scripts/prepare-fidelity-fixtures.py:36-47`, `scripts/export-case-assets.py:30-40`, `scripts/snapshot-capture.py:46-83`
- `.gitignore:120-262` (`data/debug` allowlist; per-case asset blocks), `.secrets.baseline` (one `Hex High Entropy String` entry per unique `image_ref` in a committed structure: 7–16 per existing case), `.pre-commit-config.yaml:22,29,67-71`
- `docs/fidelity-gate.md:114-118` (§Adding a case (CE-3, CE-5))

### New Files to Create

- `scripts/figma-coverage.py` — coverage/naming probe over `structure.json` files (ported from the planning scratch probe `structure_coverage.py`, E1)
- `data/debug/<11..>/{structure.json,tokens.json,manifest.yaml,expected.html,reference_1x.png,assets/*.png}`
- `docs/held-out-corpus.md` — the done-check report

### Patterns to Follow

- **Gate schema change**: add a defaulted field on a `_Strict` model; existing baseline JSON loads unchanged (default), `test_unknown_field_rejected` still rejects truly unknown keys.
- **Script case dicts**: `"11": "<dir>"` entries beside `"reframe": "reframe_2025"`; `<dir>` = `heldout_<slug>` under `for_converter_engine/`.
- **Ledger writes**: `json.dumps(d, indent=2, ensure_ascii=False) + "\n"` (CE-3 E24).
- **Lint**: ruff `--no-fix` only; scripts are outside `make types`' include.

---

## IMPLEMENTATION PLAN

### Phase 0–1: Inputs and probe (user-run token step, then stop rule)
Tasks 0–2. Nothing after Task 2 starts until its table is in AMENDMENTS.

### Phase 2: Gate and script support (no data needed)
Tasks 3–5. **Independent of:** Phase 1. Can be built and committed while the user runs Task 1.

### Phase 3: Cases
Tasks 6–10. **Depends on:** Phases 1 and 2.

### Phase 4: Record
Tasks 11–13.

---

## STEP-BY-STEP TASKS

### Task 0 — Branch, preflight, licence
- **IMPLEMENT**: `git fetch && git switch -c feat/ce-5-held-out-corpus origin/main`; `/preflight-check .agents/plans/ce-5-held-out-corpus.md`. Ask the user to confirm, per F row, that the Community page shows a free file and to give the creator name (goes into each manifest's `source:` as CC BY 4.0 attribution).
- **VALIDATE**: six confirmations recorded in AMENDMENTS; any non-free file drops out.
- **SATISFIES**: AC1

### Task 1 — Raw pulls (user-run, `FIGMA_TOKEN`)
- **IMPLEMENT**: the user runs in their own terminal (never `!`, the token would enter the transcript):
  `read -s FIGMA_TOKEN && export FIGMA_TOKEN`, then for each `key:node` in F: `uv run python -m app.design_sync.diagnose.extract --no-diagnostics --output-dir .tmpscratch/ce5 --figma-url "https://www.figma.com/design/<key>/x" --node-id <node>`; `unset FIGMA_TOKEN`.
- **GOTCHA**: output lands in `.tmpscratch/ce5/<key[:12]>/` (E6); file keys differ, so no collision. `--no-diagnostics` keeps an odd file from crashing the run; the image capture stays on (D5).
- **VALIDATE**: each of the 6 dirs holds `raw_figma.json`, `structure.json`, `tokens.json`, `design.png`, `design_meta.json` (`ls`).
- **SATISFIES**: AC1

### Task 2 — Probe and stop rule
- **IMPLEMENT**: port the scratch probe to `scripts/figma-coverage.py` (stdlib; args = `structure.json` paths; columns: nodes, frame-like = FRAME/COMPONENT/COMPONENT_SET/INSTANCE/SECTION, auto-layout = `layout_mode` in HORIZONTAL/VERTICAL/GRID, `layout_sizing_horizontal` and `_vertical` FIXED/HUG/FILL/None, `mj-%`, Figma-default-name %, top 10 name prefixes, root width). Run it on the 7 corpus structures and the 6 new ones. Also count `_infer_auto_layout` firings per new case: call `normalize_tree` on each loaded structure and read its stats (`tree_normalizer.py:56`; record the stat field name it returns).
- **ROOT CHECK**: each root is a FRAME of plausible email width (roughly 320–800px) holding one email, not a SECTION/page or a frame of several emails. Community links often point at a container (F6's `0:542` is a page-level id shape); if a root fails, ask the user for the inner frame id and re-run Task 1 for that file.
- **STOP RULE**: apply D4. If fewer than 3 files with distinct file keys qualify, stop and report to the user (needs more files). F4 is expected to fail; if it qualifies, it is still held out only with the user's OK (its title names Email Love).
- **VALIDATE**: corpus rows equal E1 exactly; a table of the 6 new files in AMENDMENTS with qualify yes/no and the assigned case id.
- **SATISFIES**: AC4 (coverage), AC5 (wrong-if)

### Task 3 — `held_out` on manifest and baseline (RED first)
- **IMPLEMENT**: `CaseManifest.held_out: bool = False` (`manifest_schema.py`); `CaseBaseline.held_out: bool = False` (`fidelity_gate.py:83`); in `score_rendered_case` set it from the manifest already loaded at `:228`; `SectionRow.held_out: bool = False`, set in `compare` from the baseline case, else the run case.
- **TEST** (in `test_fidelity_gate.py`, synthetic baselines like the existing `compare` tests): a held-out case with a drop → `report.failed` is True and the row has `held_out=True`; a baseline JSON without the key loads with `held_out=False`; `score_rendered_case` on a case whose manifest says `held_out: true` returns `held_out=True` (copy case 5 to `tmp_path/5` with `held_out: true` in its manifest and `monkeypatch.setattr(fidelity_gate, "DEBUG_DIR", tmp_path)`, E9; build the `RenderedCase` the way the existing `score_rendered_case` tests do, or mark `fidelity_gate` if they need Chromium). Also in `TestCommittedFixtures`: for every baselined case, `baseline.cases[c].held_out == load_case_manifest(DEBUG_DIR / c).held_out` (the two copies cannot drift).
- **VALIDATE**: tests RED before the fields exist, green after; `uv run pytest app/design_sync/tests/test_fidelity_gate.py -q -m "not fidelity_gate"`.
- **SATISFIES**: AC3

### Task 4 — Separate held-out block in the gate report and A3
- **IMPLEMENT**: `GateReport.format` prints tuned rows, then `-- held-out cases --` and the held-out rows, then two verdict lines (`tuned: PASS|FAIL (n)`, `held-out: PASS|FAIL (n)`) and the existing overall line; `failed` keeps counting both (D2). `score-fidelity-cases.py`: read `held_out` from each case's per-case manifest (`load_case_manifest`, `regression_runner.py:38`) and print held-out rows under their own header; `scores.json` gains `"held_out": bool` per case.
- **TEST**: format output of a two-case report has the held-out header after every tuned row and both verdict lines; a report with no held-out rows prints no held-out header (existing `format` assertions unchanged).
- **VALIDATE**: `uv run pytest app/design_sync/tests/test_fidelity_gate.py -q -m "not fidelity_gate"`; `uv run ruff check --no-fix scripts/score-fidelity-cases.py`.
- **SATISFIES**: AC3

### Task 5 — `export-case-assets.py` file key per case
- **IMPLEMENT**: per case, read `figma_file` from `data/debug/<case>/manifest.yaml` (yaml), else `FILE_KEY`. Group node ids by file key so each Images API call targets one file.
- **VALIDATE**: `uv run python scripts/export-case-assets.py --help` (or a dry read printing the resolved key per case, if the script has a dry mode; otherwise a one-line `python -c` calling the resolver for 5 and a tmp manifest). `uv run ruff check --no-fix scripts/export-case-assets.py`.
- **CHECKPOINT**: `make types`; commit Phase 2 (`feat(design-sync): held-out flag in the fidelity gate (CE-5)`), showing `git diff --stat origin/main...HEAD` first.
- **SATISFIES**: AC2

### Task 6 — Case inputs
- **IMPLEMENT**: for each qualifying file → case `<n>`: copy `structure.json`, `tokens.json` from `.tmpscratch/ce5/<key[:12]>/`; save `raw_figma.json` beside them (gitignored, needed by `resync-case-structure.py`); confirm `uv run python scripts/resync-case-structure.py <n> --out /tmp/<n>.json && cmp` is byte-identical (freshness). Per-case `manifest.yaml`: `name`, `figma_file`, `figma_node`, `held_out: true`, `description` (builder + CC BY 4.0 credit), `sections.count` = converter current, 2–4 `required_content` strings read off `design.png` that the converter output contains. Top-level `data/debug/manifest.yaml` row: `status: active`, `source:` creator + "CC BY 4.0", `sections:` current, no `target_sections`, `design_image: false`. Copy `design.png` → `email-templates/training_HTML/for_converter_engine/heldout_<slug>/visual_design.png`; add `figma_link.txt` there (tracked, like the existing dirs).
- **GOTCHA**: `required_content` strings must come from the design render, not the converter output; a string missing from the output is a finding for the report, not a manifest line (D6).
- **VALIDATE**: `uv run pytest app/design_sync/tests/test_converter_data_regression.py -q -k "<n>"` green, including `TestFixtureFreshness`.
- **SATISFIES**: AC1

### Task 6b — Triage auto-discovered tests on the new cases
- **IMPLEMENT**: run every test that picks cases up from disk (E8) with `-k "<ids>"`. For each failure write one row in the report draft: test, case, assertion, class. Classes and the rule per class:
  1. **Invariant encodes Email Love** (e.g. `TestSizingCapture.test_every_parsed_node_has_sizing` on a file with non-auto-layout frames: Figma only emits `layoutSizing*` on auto-layout frames, their children and text): a P2 finding. Stop and ask the user: narrow the invariant to auto-layout nodes, or exclude `held_out` cases from it. Do not edit the invariant silently.
  2. **Converter defect** on a manifest-free test (e.g. `test_no_nested_p_tags`): a finding with an owner (an open epic ticket or a new deferred-items entry); ask the user whether held-out cases get a skip keyed on `held_out` with that owner in the reason, since D6 rules out `known_failures` rows.
  3. **Fixture problem** (missing asset, stale schema): fix in this ticket.
- **VALIDATE**: the auto-discovered suites are green or every failure is resolved by a user-ratified rule recorded in AMENDMENTS.
- **SATISFIES**: AC1, AC5

### Task 7 — Snapshot and assets (user-run token step)
- **IMPLEMENT**: `make snapshot-capture CASE=<n>` per case; then the user runs in their own terminal `FIGMA_TOKEN=… uv run python scripts/export-case-assets.py <n> …` (Task 5's per-case key). Then `uv run python scripts/prepare-fidelity-fixtures.py --cases <n> …` after adding each id to its `CASES` dict; **append** the printed `.gitignore` block after the reframe block.
- **GOTCHA**: never run `prepare-fidelity-fixtures.py` without `--cases`. Review any asset the export flags under 512 bytes.
- **VALIDATE**: `ls data/debug/<n>/assets | wc -l` equals `grep -o 'design-sync/assets/[^"]*\.png' data/debug/<n>/expected.html | sort -u | wc -l`; `git check-ignore data/debug/<n>/assets/*.png data/debug/<n>/reference_1x.png` prints nothing.
- **SATISFIES**: AC1, AC2

### Task 8 — Must-join lists and ladder
- **IMPLEMENT**: add each id to `test_fidelity_gate.py:54`, `test_fidelity_runner.py:40`, `ladder_harness.py:46`, `scripts/score-fidelity-cases.py:33` and `scripts/prepare-fidelity-fixtures.py:36` (the last two done in Task 7). `uv run python -m app.design_sync.tests.ladder_harness --write`.
- **VALIDATE**: `git diff data/debug/ladder_snapshot.json` adds only the new rows (target `?`), cases 5–10/reframe unchanged (13/9/8/10/8/12 + reframe 11); `uv run pytest app/design_sync/tests/ -q -m "not integration and not benchmark and not visual_regression and not collab"` → 0 failed except `test_baseline_covers_every_case` until Task 9.
- **SATISFIES**: AC1

### Task 9 — Stamp and A3
- **IMPLEMENT**: A3 over all cases: `DESIGN_SYNC__SECTION_CACHE_ENABLED=false uv run python scripts/score-fidelity-cases.py` (never export that variable into a pytest shell, CE-3 Task 0 gotcha). Stamp: `make fidelity-restamp CASES="<ids>" REASON="CE-5 #423: add held-out cases <ids> (non-Email-Love, never used to tune a fix)"`. Then `make fidelity-gate`.
- **GOTCHA**: re-stamping only the new ids leaves the existing cases' entries byte-identical except that the next stamp of any case writes `"held_out": false` for it (`restamp` dumps the whole model, `fidelity_gate.py:555`). If that touches existing cases now, confirm the diff is that one key only.
- **VALIDATE**: `make fidelity-gate` PASS with the held-out block present; `jq '.cases["11"].held_out' data/debug/fidelity_baseline.json` → `true`; `git diff data/debug/fidelity_baseline.json` touches only the new cases, the stamps list and `held_out` keys.
- **SATISFIES**: AC3, AC4

### Task 10 — Secrets baseline
- **IMPLEMENT**: the `detect-secrets` pre-commit hook flags each unique `image_ref` hash in the new structures (7–16 per existing case, inventory). Regenerate per CE-3's user-chosen route: `uv run detect-secrets scan --baseline .secrets.baseline` (check the hook's exact args at `.pre-commit-config.yaml:67-71`), audit that every new entry is an `image_ref` line under `data/debug/<n>/structure.json`.
- **VALIDATE**: `pre-commit run detect-secrets --files data/debug/<n>/structure.json` passes for each case.
- **SATISFIES**: AC1

### Task 11 — Report `docs/held-out-corpus.md`
- **IMPLEMENT**: per case: file, frame, builder, creator + CC BY 4.0; coverage table (Task 2) beside the corpus rows (E1); `_infer_auto_layout` firings; name conventions (top prefixes); converter section count; A3 full/min/median; gate per-section scores (min/median, sections stamped, skipped, unmarked); visible failures from the side-by-side (`.tmpscratch/fidelity/case<n>_side_by_side.png`) as observations with the owning ticket where one fits. Verdict on the P2 wrong-if. A "how to use" section: held-out scores are read only as a before/after check, never during a fix's iteration. Tag every figure.
- **VALIDATE**: every number tagged observed (command named) or derived.
- **SATISFIES**: AC4, AC5

### Task 12 — Docs, skill, ledger
- **IMPLEMENT**: `docs/fidelity-gate.md`: case table rows + `held_out` column, the held-out report block, a line under §Adding a case for `held_out: true`. `.claude/skills/converter-fix/SKILL.md`: one rule in the A3/gate step — held-out cases are not opened, diffed or scored while iterating; they are checked once at the end, a drop beyond margin stops for the user. Ledger notes on the two carry-forward entries (table above).
- **VALIDATE**: `git diff --stat` lists only these docs plus `.agents/deferred-items.json`; ledger round-trips byte-identically.
- **SATISFIES**: AC3

### Task 13 — Full gate and PR
- **IMPLEMENT**: `piv-validate` (`make check-full`, includes `make fidelity-gate`), restore `app/ai/agents/*/skill-versions.yaml` dates, `git diff` after `make lint`; `piv-commit`; `piv-create-pr` (draft).
- **VALIDATE**: `make check-full` green on the committed head (observed).
- **SATISFIES**: all

---

## TESTING STRATEGY

### Unit Tests
Task 3 (schema, compare, stamp-time flag), Task 4 (report format). Synthetic baselines only; the cases themselves are the fixtures for everything else.

### Integration Tests
Manifest-driven suite over all cases (Task 6/8), snapshot suite (Task 7), `make fidelity-gate` in the pinned image (Task 9), A3 (advisory, local).

### Edge Cases

| Edge case | Verified in |
|---|---|
| Old baseline JSON without `held_out` | Task 3 test |
| Held-out drop must still fail the gate | Task 3 test |
| Report with zero held-out cases unchanged | Task 4 test |
| A frame with no auto-layout (P2 wrong-if) | Task 2 firing count + Task 11 verdict |
| Two cases from different files in one asset export | Task 5 grouping, Task 7 count check |
| Blank asset render | Task 7 (<512 bytes review) |
| File that is Email Love after all | Task 2 stop rule (D4) |
| Stamp writing `held_out: false` onto untouched cases | Task 9 GOTCHA + diff check |

---

## VALIDATION COMMANDS

### Level 1
`uv run ruff format --check scripts/ app/design_sync/` · `uv run ruff check --no-fix scripts/ app/design_sync/` · `make types`

### Level 2
`uv run pytest app/design_sync/tests/ -q -m "not integration and not benchmark and not visual_regression and not collab"` · `make test` (restore `skill-versions.yaml`)

### Level 3
`make fidelity-gate` · `make check-full` via `piv-validate`

### Level 4: Manual
1. Open `.tmpscratch/fidelity/case<n>_side_by_side.png` per new case; each failure noted in the report is visible there.
2. `uv run python scripts/fidelity-gate.py check --cases <n> --dump-crops` (in the image) for any section scoring near 0.
3. `uv run python scripts/figma-coverage.py data/debug/*/structure.json` reproduces the report's coverage table.

---

## ACCEPTANCE CRITERIA

- [ ] AC1 Three or more held-out cases from three or more distinct Figma file keys, each qualifying under D4, committed with structure, tokens, per-case and top-level manifest rows, snapshot, reference, assets and attribution.
- [ ] AC2 `export-case-assets.py` fetches from each case's own file.
- [ ] AC3 `held_out` flag on manifest and baseline; the gate and A3 print held-out cases separately; a held-out drop fails the gate.
- [ ] AC4 Each new case scored by A3 and stamped in the gate; scores recorded in `docs/held-out-corpus.md`.
- [ ] AC5 Coverage (auto-layout share, sizing counts) and naming per file beside the corpus; P2 wrong-if answered.
- [ ] Ladder rows for cases 5–10/reframe unchanged; `make check-full` green on the committed head.

## COMPLETION CHECKLIST

- [ ] Tasks 0–13 in order, each VALIDATE run on the branch
- [ ] No converter (non-test) module changed except `fidelity_gate.py` reporting
- [ ] Draft PR opened

---

## OPEN QUESTIONS / ASSUMPTIONS

- **Q1** D4's qualifying rule (`mj-*` share < 50%) is set before reading any file. Say if you want a stricter rule (for example also requiring some non-auto-layout frames).
- **Q2** "Record scores before any wave-2 fix merges" is no longer possible: CE-6 to CE-11 have merged (E7). Recommendation: record today's scores and say so in the report. The alternative, re-running at the CE-1 merge `1c340ce2`, needs the old loader to read today's structure schema (unverified) and is likely a half-day spike. Still achievable: landing CE-5 before the open wave-2 tickets CE-12 #430 and CE-18 #436.
- **Q3** P5 ("disagreement rates shift on non-Email-Love designs") and the Jev name-leak concern need hand labels and a Jev API key. Recommendation: CE-5 reports the name conventions (the input to the name-leak question) and hands the disagreement measurement to CE-18 #436 with a comment on that issue.
- **A1** Two Emailify files are two builders' worth of files but one plugin; accepted as "ideally different builders".
- **A2** Whole-file tokens (E6) make the new cases' fonts depend on the file's style names, the same mechanism as `ce-3-file-wide-tokens-body-font`; observed per case, not fixed.

## NOTES

- Why the flag sits on the baseline and not only the manifest: the gate's `compare` works from baseline + run without opening manifests; storing it at stamp time keeps `compare` pure, and the manifest stays the one place a human edits.
- F4 is in the pull only as a probe control: if its `mj-*` share is high it confirms the probe tells Email Love apart; it never becomes a held-out case on that basis.
- Using `design.png` as the reference is the same Figma Images API render path the corpus references came from (scale 2, downsized to frame width by `prepare-fidelity-fixtures.py`).

## AMENDMENTS

### 2026-12-03 — Tasks 0–2

- **F4 dropped (user, 2026-12-03).** Its pull produced only `raw_figma.json` (cause not established: the terminal error was not captured) and its root `7:3` "Getting Started" is 1440×5430, not an email (observed, `raw_figma.json`). The probe control falls back to the seven corpus rows.
- **Task 0 licence/creator: OPEN.** Not supplied. No case data is committed until the user confirms it per file. Some designs carry real brands and photos (F2, F3, F6); the licence confirmation should cover whether the publisher could license them.
- **Task 1**: F1, F2, F3, F5, F6 hold all five files (observed, `ls -la .tmpscratch/ce5/*/`).
- **Task 2 probe** (observed, `uv run python scripts/figma-coverage.py data/debug/{5,6,7,8,9,10,reframe}/structure.json .tmpscratch/ce5/*/structure.json`). The seven corpus rows equal E1. Auto % is derived (auto / frame-like). Sizing is FIXED/HUG/FILL/None.

| F | case | nodes | frame-like | auto-layout | mj-% | default-name % | root width | H sizing | V sizing | `layouts_inferred` | qualifies (D4) | root check |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F1 | 11 | 1087 | 52 | 34 (65%) | 0 | 91 | 600 | 53/13/19/1002 | 51/34/0/1002 | 0 | yes | pass, one email |
| F2 | 12 | 105 | 63 | 55 (87%) | 0 | 6 | 600 | 12/27/58/8 | 21/76/0/8 | 0 | yes | pass, one email |
| F3 | 13 | 95 | 60 | 51 (85%) | 0 | 3 | 600 | 9/6/80/0 | 22/73/0/0 | 0 | yes | pass, one email |
| F5 | 14 | 41 | 2 | 0 (0%) | 0 | 37 | 600 | 0/0/0/41 | 0/0/0/41 | 0 | yes | pass, one email |
| F6 | 15 | 194 | 59 | 36 (61%) | 0 | 15 | 800 | 32/29/50/83 | 29/82/0/83 | 1 | yes | one email, but 800 px canvas around 600 px content: see Q6 below |

- `layouts_inferred` (the `NormalizationStats` field) read from `normalize_tree` on each loaded structure. Root check = `raw_figma.json` type/size plus the five `design.png` renders viewed.
- **Expected Task 6b stops** (not run): `TestSizingCapture.test_every_parsed_node_has_sizing` on cases 11, 12, 14, 15 (nodes without sizing), `test_root_frame_is_fixed` on case 14 (all 41 nodes None).
- `figma-coverage.py` prefix split also breaks on `,` `.` `:` (the first run split `column` and `column,`); counts and percentages in the table did not change on re-run.
- **Q6 (OPEN, blocks Task 7): the gate would crop the wrong part of the reference on F1, F5, F6.** `frame_origin` (`fidelity_gate.py:123-127`) takes the top-left of the detected sections, not of the root frame, while `design.png` covers the root. Observed (`run_case_conversion` on each `.tmpscratch/ce5/<key>`; offset = origin minus root, derived):

| F | root x,y,w | section origin | offset | frame_width | converter sections |
|---|---|---|---|---|---|
| F1 | 400,-2322,600 | 400,-2290 | 0,32 | 600 | 9 |
| F2 | 1744,-917,600 | 1744,-917 | 0,0 | 600 | 17 |
| F3 | 1459,-1089,600 | 1459,-1089 | 0,0 | 600 | 18 |
| F5 | -961,-1396,600 | -961,-289 | 0,1107 | 600 | 5 |
| F6 | -329,3160,800 | -229,3184 | 100,24 | 600 | 3 |

  On F6 the 800 px reference would also be squeezed to 600 px. Only F2 and F3 (one builder, Emailify) are aligned today. Proposed fix: when `prepare-fidelity-fixtures.py` writes `reference_1x.png`, crop the render to the section origin and frame width. Gate code and existing references stay unchanged (expected; verify existing cases have offset 0,0).
- **Expected Task 6b findings** (not run): F5 yields five sections, of which four are 53 px buttons typed `divider`, so most of its content is outside any detected section; `test_root_width_is_container_width` on case 15.

- **Q6 resolved (user, 2026-12-03)**: crop the reference; keep F6 as case 15.
- **Q6 implementation** (`scripts/prepare-fidelity-fixtures.py`): crop before resize. All seven existing cases have offset 0,0 and root width = frame width (observed, `run_case_conversion` vs `structure.json`). On case 5 the cropped output is byte-identical to the old logic (observed, `cmp`); cases 6–10/reframe have no source `visual_design.png` on this machine. Not yet run on the new cases.
- **Found, not fixed**: on this machine (Pillow 13.0.0) both old and new logic produce a case-5 reference that differs from the committed one (205,279 of 1,510,800 px, max channel diff 21, observed); cause not established. The committed file was restored. Do not re-run the script on existing cases.
- **Q7 (OPEN, Task 9)**: A3 reads `visual_design.png` directly and origin-corrects only section y (`fidelity_case_scorer.py:75-87`), so F1, F5 and F6 stay misaligned in A3 after the Q6 crop. Also A3 over the whole corpus cannot run here: only case 5's `visual_design.png` is present.
- **Phase 2 spec readings**: tuned/held-out verdict lines print only when held-out rows exist (edge-case row "zero held-out cases unchanged" over Task 4's "then two verdict lines"); `format(verdict=False)` keeps the held-out header and drops all verdict lines. Task 4 test order: RED before Task 3 (15 failed), then 6 format tests RED again after Task 3 fields, then green (observed, `pytest test_fidelity_gate.py -m "not fidelity_gate"`: 91 passed). Tests written by a separate agent.
- **Phase 2 review (separate agent, 2026-12-03): needs revision.** 0 critical, 1 high, 4 medium, 10 low. Fixed: M4, L1 (`export-case-assets.py` key guard and printout). L6 accepted: calls are per case, one case has one key, so each Images API call targets one file. **H1 reopens Q6**: the crop freezes the section origin in `reference_1x.png`, while the gate recomputes it, so a converter fix that detects F5's hero would shift the origin 1107 px and read as a held-out drop. User decision pending. M1–M3, L8 wait on it; L3–L5 go to the test agent. Task 9 GOTCHA: a stamp of only the new ids will add `"held_out": false` to all seven existing entries.

### 2026-12-03 (second session) — Q6 reopened, root origin

- **Decisions (user)**: Q1 keep D4; Q2 record today's scores and say CE-6 to CE-11 had closed, aim to land before #430 and #436; Q3 name conventions only, comment on #436; Q6 crop removed, gate measures from the root frame with the full-root reference; Q7 A3 unchanged, reported unreliable for F1, F5, F6; Q8 A3 runs on case 5 and the new cases only. Q4 (licences): the answer arrived as unfilled placeholders, so Task 6 onward is blocked.
- **Q6 build (supersedes the crop entries above)**: `frame_origin`/`frame_width` removed; `fidelity_gate.root_frame(case)` reads the one root frame from `structure.json`. Boxes are measured from its x/y; its width is the required reference width, the render viewport (`score_cases`, `fidelity_runner.score_conversion`) and `CaseBaseline.frame_width`. No new baseline field. F6 renders at 800 px: its three section boxes are 600 px wide at x=100, the same size as at 600 px (observed, probe script in the pinned image).
- **Test-first**: separate agent, 51 failed / 121 passed before the build (observed). It also found `file_key` raising TypeError on an all-digit YAML key; fixed.
- **Review findings**: L3–L5 tested, L5 fixed. L2 (token strip) and L10 (docstring) fixed. L7 open. M1, M3, L8 gone with the crop. M2 in weaker form remains (a render that does not cover exactly the root box would mis-scale); all five `design.png` files are exactly 2x their root on both axes (observed, PNG sizes vs `structure.json`), so no guard was added. A section left of or above the root has its design crop clipped but not its render crop; no section in the five files is there (observed, section list).
- **New observation, case 11 (F1)**: at a 600 px viewport the output lays out 720 px wide and contains a `width="822"` element (observed, same probe); a Task 6b/11 row.
- Local Playwright Chromium is not installed (observed); Task 9's A3 run needs `playwright install chromium` or the pinned image.
- **Phase 2 review, round 2 (separate agent): ready to commit**, 0 critical, 0 high, 2 medium, 8 low. All seven cases equal a clean HEAD run in the same image (observed, 92 sections); 22 of 28 mutants killed (observed). Two scores differ from the committed baseline by 0.0001 on HEAD too: 6 `2833:1442`, 8 `2833:2272` (observed).
  - R2-M1 (open, Task 8): `test_marker_wraps_its_own_node`'s `checked >= 4` fails on 11, 14, 15; `CASES`-driven, so Task 6b does not catch it.
  - Task 6b prediction corrected: `test_root_frame_is_fixed` fails on 11 and 15 as well as 14 (observed, reviewer).
  - R2-M2 (open): a section partly outside the root has its design crop clipped but not its render crop; fully outside is `skipped` at first stamp. Untested; none of the five files hits it.
  - R2-L1 (open): no test that `export_case`/`render_urls` use the manifest key. R2-L2, L3, L7 left; L4 goes in the Task 11 report; L5, L6 go to Task 12. L8 fixed (usage says `uv run`).

### 2026-12-19 — decisions, Route B (Phase 2 ships alone)

- **Q4 (user): no file is usable yet.** The licence list came back blank for F1, F2, F3, F5 and F6, and the user's rule is that blank means not usable. Fewer than three usable files = Route B: this PR ships Phase 2 (Tasks 3–5) plus Q10 and Q11. No case data is committed. #423 stays open.
- **Waiting for licensed files: Q9 and Tasks 6–12.** They start when the user names the creator and says "usable" for three or more files (Community page says free, and the user accepts any brands or photos in it). AC1, AC4 and AC5 stay open; AC2 and AC3 are built and tested, with no held-out case to run them on yet.
- **Q9 (user)**: per-case minimum in `test_marker_wraps_its_own_node`; keep 4 for the existing seven cases. Build it with Task 8.
- **Q10 (user)**: raise `GateError` when a section is partly outside the root frame. Built here as `_partly_outside` in `score_rendered_case`: 1 px is allowed for rounding, a section wholly outside stays in `skipped`, and sections without a marker are not checked because the gate never crops them. No section in the seven cases or the five pulls extends past its root (observed, `run_case_conversion` against each root box).
- **Q11 (user)**: test that `export_case` and `render_urls` use the manifest key. Built here; both mutants that survived review round 2 are now killed (observed, test agent).
- **Task 6b rules (user; replace "stop and ask")**: a test that assumes Email Love structure excludes `held_out` cases, with the reason in the code and a row in the report, and does not change for the existing cases. A converter defect is skipped for `held_out` cases only, naming an open epic ticket or a new deferred-items entry; the converter is not fixed in this ticket.
- **Staging (user)**: the PR 516 review and fix files are committed on this branch as their own docs commit.

Carried over from the session handoff (deleted), for whoever resumes at Task 6:

- Pulls are in `.tmpscratch/ce5/<key[:12]>/` and probe artefacts in `.tmpscratch/ce5-probe/` (`scores-before.json`, gate logs, `f6.py`). Both are gitignored and exist only on the user's machine; if they are gone, re-run Task 1.
- Expected Task 6b failures: `test_every_parsed_node_has_sizing` on 11, 12, 14, 15; `test_root_frame_is_fixed` on 11, 14, 15; `test_root_width_is_container_width` on 15. Case 15 has only 3 sections, which is why Q9 needs a per-case minimum.
- F5's four `divider` sections scored about 0.54 against full-width rows (observed 2026-12-03, probe); a report row (wrong segmentation).
- Task 7's token step is one command for the user's own terminal: never `!`, never ask for a token in chat. Never run `prepare-fidelity-fixtures.py` on existing cases or without `--cases`.
- A3 renders at a fixed 600 px (`fidelity_case_scorer.py:190`), hence unreliable for F1, F5 and F6 (Q7).
- Of Task 12, `docs/fidelity-gate.md` is done here for what Phase 2 built (review L5, L6). Left: the new case rows, the `converter-fix` skill rule and the two ledger notes.
- Phase 2 evidence (observed 2026-12-03, at `809759d3`): 51 failed / 121 passed before the build, 172 passed after, on the gate, runner and export test files; `make fidelity-gate` gave identical scores for all 7 cases / 92 sections before and after.
