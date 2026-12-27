# cms minor/patch dependency update, December 2026 (#624)

Supersedes Dependabot PR #543. Same method as `.agents/plans/deps-consolidated-2026-12.md`.

## Goal

Bring the 33 updates of #543 onto `main`, with `monaco-editor` held at `~0.55.1`.

Out of scope: jest-dom 8 (#523) and jsdom 31 (#522). Linards dropped both on 2026-12-27 (comment on #624), so jest-dom stays on 7.x and jsdom on 30.x.

## Why #543 failed

From 0.56, Monaco's `exports` map sends `./*` to `./esm/vs/*.js`. `y-monaco` 0.1.6, the latest release, imports `monaco-editor/esm/vs/editor/editor.api.js`, which no longer resolves, so every page that loads the editor fails to compile. #515 held Monaco for the same reason.

## Decisions

| # | Decision |
|---|---|
| D1 | Hold `monaco-editor` at `~0.55.1`. It can move when a `y-monaco` release supports the new `exports` map. |
| D2 | Start the lockfile from #543's (commit `8d6403bc`), which pnpm generated. A plain install from `main`'s lockfile leaves `postcss` and `dompurify` at their old versions, because the root `pnpm.overrides` replace their manifest ranges. |
| D3 | Leave `pnpm.overrides` unchanged. |
| D4 | Refresh only the `cms/pnpm-lock.yaml` section of `.secrets.baseline`. The `detect-secrets` hook flags the new package checksums. Linards allowed this on 2026-12-27, for later cms lockfile updates too (`.archon/factory/policy/rulings.md`). |

## Method

| Step | Detail |
|---|---|
| Manifests | #543's `cms/package.json`, `cms/apps/web/package.json` and `cms/packages/ui/package.json`, with the Monaco range set back to `~0.55.1`. |
| Lockfile | #543's `cms/pnpm-lock.yaml`, then `pnpm --dir cms install`, then `pnpm --dir cms dedupe`. Not with `--prefer-offline`: stale registry data gives older versions. |
| Secrets baseline | `detect-secrets scan cms/pnpm-lock.yaml` with 1.5.0, the version the hook pins. Replace only that file's entry under `results`. |

## Checks

- `pnpm --dir cms dedupe --check` and `pnpm --dir cms install --frozen-lockfile` exit 0.
- `make ci-fe`, `make check-full`, and a production build of `@email-hub/web`. The build matters because `make ci-fe` passes even with the broken Monaco import.
- CI's "E2E Smoke Tests" job, which failed on #543. No new test: its "code editor loads with content" case already covers the break.
