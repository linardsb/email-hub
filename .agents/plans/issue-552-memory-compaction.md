# Issue 552: memory compaction completes; merging ships switched off

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/552. Owner's decision (27 Dec 2026): fix ageing, correct the duplicate judge, merging off by default.

## Root causes

| Fault | Cause |
|---|---|
| Every compaction cycle fails at its first statement (`operator does not exist: numeric / text`). | In `apply_phase_aware_decay` (`app/memory/repository.py`) the half-life is a `CASE` whose branches are all untyped parameters. Postgres types that `CASE` as text. |
| The duplicate judge always answers "no". | `judge_functional_equivalence` (`app/memory/compaction.py`) imported three modules that do not exist, inside a broad `except`. It also passed `model=`, which the provider adapters ignore; they read `model_override`. |
| An evergreen memory could be deleted by merging. | `find_similar_for_compaction` did not exclude evergreen rows. Older bug in the same file, fixed here under `engineering.md` "What a stage finds" rule 1. |
| With merging on, two memories that differ only after 500 characters looked identical to the judge, so the older could be deleted. | The judge was shown `memory[:500]`, a cost limit chosen in `15.2-phase-aware-memory-decay.md`. Found in review; same rule. |
| Raising `MEMORY__COMPACTION_SIMILARITY_THRESHOLD` protected nothing. | No code reads it; only `MEMORY__INTENT_SIMILARITY_THRESHOLD` picks pairs. Found in review; same rule. |

## Changes

| File | Change |
|---|---|
| `app/memory/repository.py` | `CAST(... AS double precision)` on the half-life parameters of the project statement; evergreen rows are not merge candidates. |
| `app/memory/compaction.py` | Real imports at module level (`app.ai.registry`, `app.ai.protocols`, `app.ai.routing`); `model_override` in place of `model`; the judge is shown the full text of both memories (`MemoryCreate` allows 4,000 characters each). |
| `app/core/config/knowledge.py`, `app/memory/service.py` | `MEMORY__INTENT_MERGING_ENABLED`, default `false`, read in `run_compaction`. The unused `compaction_similarity_threshold` is removed. |
| `feature-flags.yaml`, `.env.example` | The new flag; `.env.example` also loses the unused threshold. |
| `app/main.py` | Comment only: it said the poller prevents unbounded growth. |
| `app/tests/test_memory_compaction_integration.py` | A full cycle and the evergreen rule on real Postgres. Runs with `make test-integration`, not in CI. |
| `app/memory/tests/` | The judge's answers, the model it is sent to and the text it is shown; merging off by default. |

## Not doing

- Switching merging on, or capping judge calls per cycle.
- Casting the global statement, which works, or folding the two statements into one.
- Removing `apply_decay` and `get_decay_rate`, which production code does not call.
- The same ignored `model=` in `app/ai/agents/evals/judge_runner.py` and `app/ai/blueprints/inline_judge.py`.

## Validation

1. The new Postgres and judge tests fail before the change and pass after it.
2. `make check-full` and the integration suite.
3. The pull request's E2E Smoke Tests log shows `memory.compaction_completed` and no `numeric / text`.
