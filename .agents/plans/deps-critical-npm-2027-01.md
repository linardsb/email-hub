# Critical npm alerts: vite and cross-spawn (#663)

Same lockfile and baseline method as `.agents/plans/deps-cms-2026-12.md`.

## Goal

- Close critical Dependabot alerts #507 (`vite`, maizzle-builder), #492 (`cross-spawn`, maizzle-builder) and #490 (`cross-spawn`, cms).
- Repair the sidecar's Docker image so the patched versions can reach the running service (Linards's decision, 2027-01-02). On `main` the image does not build on Node 20, and it ignores the lockfile.

Out of scope: `pyarrow` and `orjson` (the issue rules them out), every other open alert, and a CI job for the sidecar.

## Decisions

| # | Decision |
|---|---|
| D1 | The sidecar lockfile carries the bump. The parent ranges already allow the patched versions, so `services/maizzle-builder/package.json` gets no `vite` or `cross-spawn` line. |
| D2 | cms needs an entry in `pnpm.overrides`, because `@hey-api/shared` 0.5.0 pins `cross-spawn` to exactly 7.0.6. |
| D3 | The `cross-spawn` floor is 7.1.1, not the issue's 7.1.0. High alerts #501 and #502 need 7.1.1. |
| D4 | The image installs from the lockfile with `npm ci --omit=dev`, on `node:22-alpine`. CI and `cms/apps/web/Dockerfile` already use Node 22. |
| D5 | `engines.node` is `>=22.12.0` (Linards's decision). The README prerequisite follows it. |
| D6 | Refresh only the `cms/pnpm-lock.yaml` section of `.secrets.baseline` (`.archon/factory/policy/rulings.md`). |

## Method

| Step | Detail |
|---|---|
| Sidecar manifest | `engines.node` in `services/maizzle-builder/package.json`, before the lockfile. |
| Sidecar lockfile | `npm update vite cross-spawn --package-lock-only`, then `npm install --package-lock-only`. Use npm 11: npm 10, which ships with Node 22, drops the lockfile's `libc` fields. |
| Sidecar image | `FROM node:22-alpine`, copy `package-lock.json` in, `npm ci --omit=dev`. |
| cms | `"cross-spawn@>=7.0.0 <7.1.1": "^7.1.1"` in `pnpm.overrides`, then `pnpm install --lockfile-only` from `cms` with the pinned pnpm. |
| Secrets baseline | `detect-secrets scan cms/pnpm-lock.yaml` with 1.5.0, the version the hook pins. Replace only that file's entry under `results`. |
| README | Node prerequisite in `README.md`. |

Only these sidecar packages may move: `vite`, `cross-spawn`, `rolldown`, `@rolldown/binding-*`, `@oxc-project/types`, `vite/node_modules/picomatch`, `napi-windows-process-start-time`. In cms, only `cross-spawn`.

## Checks

- Both lockfiles hold `vite` >= 8.1.7 and `cross-spawn` >= 7.1.1 only. After the merge, the three alerts show as fixed.
- On Node 22, `npm ci && npm test` in `services/maizzle-builder`.
- `docker build --no-cache services/maizzle-builder`, which fails on `main`. Under the limits in `docker-compose.yml`, the container answers `/health` and compiles a template from `app/ai/templates/library/`.
- `pnpm --dir cms install --frozen-lockfile` and `pnpm --dir cms dedupe --check` exit 0. Generating the SDK leaves no diff.
- `make ci-fe`, a production build of `@email-hub/web`, and `make check-full`.

No new test: the service's behaviour does not change, and the image repair is shown by the `docker build`.
