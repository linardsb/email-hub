# Backend minor/patch dependency group (#619)

Loop: PIV (tooling change). Source: https://github.com/linardsb/email-hub/issues/619. Supersedes Dependabot PR #601 (head `014bdf12`).

## Goal

Put #601's 19 versions on `main`. Each red check on #601 has one cause, found by bumping that package alone on `main` (observed at planning):

| Red check | Cause | Fix |
|---|---|---|
| mypy, 2 errors | mypy 2.5.0 | Correct the two lines (T2, T3) |
| SDK drift | fastapi 0.168.4 | Regenerate the snapshot, one added line (T4) |

## Decisions

| # | Decision |
|---|---|
| D1 | Hold nothing back. |
| D2 | Include playwright 1.66.1. This replaces D3 of `deps-consolidated-2026-12.md`, which held it at 1.63 because a bump changes the fidelity image. |
| D3 | Do not re-stamp the fidelity baseline. A re-stamp is for changed rendering (`docs/fidelity-gate.md`). If the gate fails on the new image, hold playwright at `<1.64` instead. |
| D4 | Include bcrypt 5.1.0, which has no Intel-Mac wheel. `cryptography` on `main` already lacks one for Python 3.12. |
| D5 | Lock with uv 0.13.3 and exact pins. It reproduces #601's `uv.lock` with no difference. |

## Tasks

| # | File | Change |
|---|---|---|
| T1 | `pyproject.toml:108`, `uv.lock` | Playwright cap `<1.64` to `<1.67`; lock with the command below. Other floors stay, as in #601. |
| T2 | `app/qa_engine/custom_checks/css.py:87` | Remove the `type: ignore[no-untyped-call]` that mypy 2.5.0 reports as unused. |
| T3 | `app/design_sync/visual_scorer.py:75` | Assign the grayscale product to a typed local before returning it. Same arithmetic. |
| T4 | `cms/packages/sdk/openapi.json` | Regenerate with the `sdk-check` job's export and settings (`.github/workflows/ci.yml`). Plain `make sdk-snapshot` drops the two credentials endpoints. |

A bare `uv lock` keeps the versions already locked, because the floors allow them:

```
uv lock -P bcrypt==5.1.0 -P fastapi==0.168.4 -P httpx==0.29.0 \
  -P pydantic-settings==2.16.4 -P lxml==6.2.1 -P pyyaml==6.0.5 \
  -P starlette==1.11.2 -P cognee==1.6.17 \
  -P opentelemetry-api==1.46.2 -P opentelemetry-sdk==1.46.2 \
  -P opentelemetry-exporter-otlp-proto-http==1.46.2 \
  -P opentelemetry-instrumentation-fastapi==0.67b2 \
  -P opentelemetry-instrumentation-asyncpg==0.67b2 \
  -P mypy==2.5.0 -P ruff==0.17.8 -P hypothesis==6.177.2 \
  -P playwright==1.66.1 -P locust==2.48.0 -P httpx2==2.18.1
```

**Catching up with `main`** after another dependency PR lands: merge `main`, take its whole `uv.lock`, merge `pyproject.toml` normally, run the command again, then repeat T4 and the gates.

## Acceptance

- `pyproject.toml` and `uv.lock` carry #601's 19 versions; `uv lock --check` passes.
- mypy and pyright report 0 errors.
- The snapshot has one added line and no generated TypeScript changes.
- `make check-full` is green with `data/debug/fidelity_baseline.json` unchanged.

No new test: no behaviour is added, and mypy or the SDK drift job fails if T2, T3 or T4 is reverted.

## Out of scope

- Re-stamping the baseline, including the two case 10 sections that already score above it on `main`.
- Making `make sdk-check` and `make sdk-snapshot` use the CI job's settings.
- Raising version floors; the majors in #620 to #623; #624, #612 and #613; the other holds in `pyproject.toml`.
- Any edit under `.github/`.
