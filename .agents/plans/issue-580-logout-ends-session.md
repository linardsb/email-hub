# Issue 580: Logout ends the session

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/580. Follow-up from `issue-565-refresh-rotation.md`.

## Root cause

| Metric | Value | Why |
|---|---|---|
| Severity | High | A user who clicked Logout stayed signed in. On a shared machine the next person had the account for as long as a page stayed open. |
| Complexity | Medium | One backend route and one token helper, the web sign-out path, and the generated SDK. |
| Confidence | High | `app/auth/tests/test_routes.py::TestLogout::test_refresh_token_is_refused_after_logout` fails on the unfixed route (`assert 200 == 401`, observed). |

Logout bypassed both owners of ending a session: Auth.js `signOut` for the cookie, and the Redis denylist in `app/auth/token.py` for the refresh token. The sidebar control was a plain link to `/login`, `SessionKeepAlive` in the root layout kept renewing the surviving cookie there, and `POST /logout` revoked only the bearer.

## Changes

| File | Change |
|---|---|
| `app/auth/token.py` | `revoke_token(token: TokenPayload)`: the TTL is the token's own remaining life. The `ttl_seconds=1800` default goes; with it a revoked refresh token would work again after 30 minutes. |
| `app/auth/schemas.py` | `LogoutRequest.refresh_token`. |
| `app/auth/routes.py` | `/logout` revokes whichever valid tokens it is given: the bearer (`verify_access_token`) and the refresh token in an optional body. Neither valid: 401. No `get_current_user`, so an expired access token or an inactive user does not block it. Limit 30 a minute, as `/refresh`, because all web users share one bucket. |
| `cms/packages/sdk/` | Regenerated snapshot and client, with the feature flags CI's `sdk-check` job sets. |
| `cms/apps/web/auth.ts` | `events.signOut` sends both tokens to `/logout`. Auth.js awaits it, then clears the cookie whether it worked or not. |
| `cms/apps/web/src/lib/auth-fetch.ts` | `logOut()`: clear the token cache, then `signOut` to `/login`. Moved from `sdk.ts`. |
| `cms/apps/web/src/lib/sdk.ts` | The 401 interceptor calls `logOut()`. |
| `cms/apps/web/src/components/logout-button.tsx` | New. Calls `logOut()`; says so when the web server cannot be reached, because the user is still signed in. |
| `cms/apps/web/src/app/(dashboard)/layout.tsx` | Renders `LogoutButton` in place of the link. |
| `app/auth/tests/test_routes.py`, `cms/apps/web/src/app/api/v1/[[...path]]/route.test.ts`, `cms/apps/web/e2e/auth.spec.ts` | Tests. `FakeRedis` now honours the TTL of revoked keys. |

## Known limit

If a refresh has already claimed the old token on the backend when Logout runs, and its cookie reaches the browser after the sign-out response, the new pair survives. The window is about one refresh round trip. Closing it needs a session id in the tokens.

## Not doing

Token-family revocation or a session id; signing out other devices; the Redis fail-open (`revoke_token` still swallows Redis errors); forwarding the client address from the web server; open websockets after logout (#578).

## Validation

1. The new backend tests fail on the unfixed route, then pass. The lifetime test fails with the TTL set to 1800.
2. `make check-full`, `make ci-fe`, `make sdk-check` with CI's flags.
