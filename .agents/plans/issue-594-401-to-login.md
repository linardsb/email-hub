# Issue 594: a 401 after the session has ended goes to /login

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/594. Follows `issue-580-logout-ends-session.md`.

## Root cause

| Metric | Value | Why |
|---|---|---|
| Severity | Medium | With the session gone, pages show "Failed to load …" and a retry that cannot work; nothing tells the user they are signed out. |
| Complexity | Low | One client helper and one dead interceptor. |
| Confidence | High | The new tests fail on the unfixed code (observed, `pnpm exec vitest run`). |

`authFetch`, the path every browser `/api/v1` call takes, had no rule for a 401. The only rule, the 401 interceptor in `src/lib/sdk.ts`, never ran (nothing imports `lib/sdk`) and was too broad: it signed out on every 401, live sessions included.

## Changes

| File | Change |
|---|---|
| `cms/apps/web/src/lib/auth-fetch.ts` | In the browser, a 401 makes `authFetch` read `/api/auth/session` once (401s arriving together share the read). 200 with no `user`: the session has ended, `logOut()`. A session, one with `error` set, a failed read or a non-OK answer: nothing. The 401 is returned to the caller either way. |
| `cms/apps/web/src/lib/sdk.ts` | The 401 interceptor goes. |
| `cms/apps/web/src/lib/__tests__/auth-fetch.test.ts` | New: ended session through `authFetch` and `fetcher`, three concurrent 401s, live/renewable/unreadable sessions, 403 and 500. |
| `cms/apps/web/src/app/api/v1/[[...path]]/route.test.ts` | Real next-auth: a renewable session is kept and refreshed; a cleared cookie gets one sign-out POST. |
| `TECH_DEBT_AUDIT.md` | F045 no longer points at the removed interceptor. |

## Not doing

`middleware.ts` still redirects navigations when `session.error` is set; the rest of `sdk.ts`; a return path after the redirect; server-side `authFetch`.
