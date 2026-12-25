# Issue 596: route protection runs under `next dev` (also fixes #587)

Loop: R-PIV (bug). Sources: https://github.com/linardsb/email-hub/issues/596, https://github.com/linardsb/email-hub/issues/587.

## Root causes

| Fault | Cause |
|---|---|
| `next dev` runs no login redirect and no role check, so no browser test can see a fault in them. | `middleware.ts` sat at `cms/apps/web/`. The app directory is `src/app`, and `next dev` looks for the file only beside it, in `src/`. The production build also accepted the package root. |
| In production no role can open `/design-sync`, and every refusal is an endless redirect (#587). | A route missing from `ROLE_PERMISSIONS` is refused, and `/design-sync` and `/unauthorized` were both missing. `/unauthorized` therefore redirected to itself. |
| Sign-in returns to the page without its query string (`/renderings?tab=failures` becomes `/renderings`). | `callbackUrl` was set from the path only. Older bug in the same file, fixed here under engineering.md "What a stage finds" rule 1. |

## Changes

| File | Change |
|---|---|
| `cms/apps/web/src/middleware.ts` | Moved from `cms/apps/web/middleware.ts`. `/design-sync` and `/unauthorized` added to `ROLE_PERMISSIONS` for all three roles. `callbackUrl` keeps the query string. |
| `cms/apps/web/src/middleware.test.ts` | Both routes open for developer and viewer; every `page.tsx` under `src/app` is mapped or public (asked as admin), so a new page cannot be missed; the query string is kept. |
| `cms/apps/web/e2e/auth.spec.ts` | `@smoke`: a page opened without a session redirects to login. Full suite only: a viewer gets Access Denied on `/settings`. |
| `cms/apps/web/e2e/fixtures/` | The viewer account's constants and `ApiHelper.ensureViewer()`. |

The viewer browser test is the only one that covers a viewer refused `/settings`, and CI does not run it. It is not `@smoke`: the backend allows 10 logins a minute per address, and the smoke set uses 9 (global setup plus 8 tests).

## Not doing

- Renaming the file to `proxy.ts`, the name Next 16 recommends: a separate framework migration.
- Hiding sidebar links by role.
- The fall-through to the page when `auth()` throws: deliberate and tested.

## Validation

1. The new unit and browser tests fail before the change and pass after it.
2. `make ci-fe`, `make e2e-smoke`, and `playwright test e2e/auth.spec.ts`.
3. `next build` lists the middleware.
