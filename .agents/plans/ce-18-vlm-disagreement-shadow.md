# CE-18: VLM on Jev-heuristic disagreement, offline shadow (#436)

**Epic**: #439. **Base**: `main` @ `d853267d`. **Loop**: PIV (ticket from an epic): `piv-plan-implementation`, then `piv-implement`, then `piv-validate`.

## Goal
Measure whether a vision model (VLM) names the section type better than Jev on the 37 committed `o1_type` rows where Jev and the heuristic disagree, with cost and latency per section. Offline only. No converter output changes.

Decided by the owner: the model is `claude-opus-5-5` on Anthropic, and the owner makes the paid calls.

## Scope against the ticket
The ticket also asks for an async `match_all` path, a live per-node Figma export and `match_section_with_vlm_fallback` gated on disagreement. Left out: the converter has no Jev answer at runtime to disagree with, and that fallback applies the model's answer, which contradicts shadow mode. The report records what live wiring would first need.

## Two passes
1. Tasks 1 to 7, draft PR, then hand over to the owner for the run.
2. The owner commits `data/debug/vlm_shadow_results.jsonl` to the PR branch. Task 8 completes the report. No result is ever estimated.

## Decisions
- D1: the verdict comes from the 37 committed rows, not from recomputed heuristic answers. They are what the ticket's "24 errors" refers to.
- D2: one call per section, so cost and latency are per section.
- D3: the frame name sent is the constant `section`. Position is 1-based index and total, because Jev was given position too.
- D4: crops go at their native 1x size.
- D5: one sample per row. A response that arrives but is unusable is final, counts as wrong and has confidence 0. The report lists what is unusable. A call with no response is not recorded and stops the run. A rerun asks only the unrecorded rows.
- D6: no `temperature`: newer Claude models may reject 0.0, so a repeat run may differ.
- D7: text JSON, not `StructuredOutputBlock`, whose forced `tool_choice` may conflict with a model that always thinks.
- D8: after the paid run, the prompt, crops, rows, model and rule do not change.

## Deferred items touching this plan
| id | match | decision | why |
|---|---|---|---|
| `tech-debt-19-design-sync-flag-cull-deeper` | the VLM flags | carry forward | no flag is added, removed or read by the script |

## Tasks
| # | File | Change |
|---|---|---|
| 1 | `app/design_sync/vlm_classifier.py` | One provider call, `_complete_vision`, for both classifiers. It takes the provider from `settings.ai.provider` and passes `model_override`; before, the model id was used as the provider name, so every call raised. JSON is read through a code fence or prose. A malformed item is dropped instead of raising. `request_sections` returns the classifications, raw text, model and usage. The section cache key covers the model and each frame's label (position, node id, name) and image; the per-section cache key covers the allowed types and the image (check round 1, land gate). Prompt wording unchanged |
| 2 | `app/design_sync/tests/test_vlm_section_classifier.py`, `test_vlm_classifier.py` | `ai.provider` in the settings mocks; T1 to T4b |
| 3 | `scripts/jev_shadow_report.py` | The #413 rule moves out of `_summary` into `report_rule(rows, name)`. `--summary` output stays identical |
| 4 | `scripts/vlm_shadow_report.py` (new) | `--dry-run` writes crops, `--run` asks the model, `--summary` prints the tables and both verdicts |
| 5 | `app/design_sync/tests/test_vlm_shadow_report.py` (new) | T5 to T8, no network and no key |
| 6 | `docs/vlm-disagreement-shadow.md` (new) | Pre-registration and owner commands, committed before any answer exists |
| 7 | this file | |
| 8 | the report, pass 2 | `--summary` output on the owner's file, verdict, errors, unusable answers, cost, latency, limits, the view without `reframe` 2833:1553 and 2833:1589 (which current code already gets right), and what live wiring would need |

Reused: crops from `app/design_sync/fidelity_gate.py` (`root_frame`, `design_box`, `_crop`), sections from `capture_case`, labels through `_load_labels`.

## Tests
| # | Seam | Behaviour | Expected |
|---|---|---|---|
| T1 | `classify_sections`, real registry, fake provider | the call reaches the provider | type returned; `model_override` set; no `temperature` |
| T2 | `vlm_classify_section`, same | the call reaches the provider | slug returned; same arguments |
| T3 | `classify_sections` | answer in a code fence | type parsed |
| T4 | `request_sections` | provider raises; unusable answers | raises; empty `classifications` with raw `content` |
| T4b | `classify_sections` | same images under other node ids (check round 1) | each call gets its own ids; a repeat comes from the cache |
| T4c | `classify_sections` | same image and node id, other model, name, index or total (land gate) | a second request, not the cached answer |
| T4d | `vlm_classify_section` | same image, other allowed types (land gate) | a second request; the answer is on the new list |
| T5 | `--run` | a call fails part-way, then a rerun | exit 1 with earlier lines kept; only missing rows asked; 37 rows at the end |
| T6 | `--run` | wrong provider, changed labels, tracked changes | exit 1, no provider call |
| T6b | `--run` | a bad smoke answer or another model; the crop and position sent; which tracked changes block a run | exit 1 after one call; pixels equal the fidelity baseline's box; only the results file is exempt |
| T7 | `--summary` | VLM equals the labels; VLM equals Jev | `wire in` and `better`; `no better` with 20/24 |
| T8 | `--summary` | a missing row; an unusable row | exit 1; counted as wrong |

## Acceptance
- [x] The pre-registration commit is older than the results file, and every result line carries the commit it ran on
- [x] `--summary` for Jev is identical before and after task 3
- [x] `git diff --stat origin/main...HEAD` shows no change to `component_matcher.py`, `converter_service.py` or any `expected.html`
- [x] `make check-full` green on the head
- [x] Pass 2: the report shows answers for all 37 rows, both verdicts, cost and latency per section

The converter-output conventions (A3 before and after, side-by-sides) do not apply: no converter output changes.
