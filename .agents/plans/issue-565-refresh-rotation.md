# Issue 565: `POST /auth/refresh` rotates refresh tokens and refuses reused or revoked ones

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/565

## Root cause

| Metric | Value | Why |
|---|---|---|
| Severity | Medium | A refresh token, used or revoked, could be exchanged again for new access tokens until it expired (7 days, derived from the `refresh_token_expire_days` default). |
| Complexity | Medium | One owner in the backend, plus the web app, which has to store the rotated token and save it in the session cookie. |
| Confidence | High | `app/auth/tests/test_routes.py::TestRefreshReplay::test_token_reused_after_grace_window_is_refused` fails on the unfixed route (`assert 200 == 401`, observed). |

`refresh_token` in `app/auth/routes.py` wrote `auth:revoked:{jti}` after use and never read it.

## Decisions (owner)

- Rotate refresh tokens (`rotate`).
- A reuse within 10 seconds of the first use gets a fresh pair (`grace-window`); a revoked token is always refused.

## Changes

| File | Change |
|---|---|
| `app/auth/token.py` | `_revoked_key(jti)`, `_REFRESH_REUSE_GRACE_SECONDS = 10`, `claim_refresh_token(jti, ttl) -> "claimed" \| "grace" \| "refused"`: one `SET NX EX` on the denylist key with the claim time as value. `revoke_token`'s `"1"` is epoch 1, so revoked is always refused. Fails open like `is_token_revoked`, same log event. |
| `app/auth/routes.py` | Claim before issuing; `refused` gives the same 401. The trailing `revoke_token` call goes. `refresh_completed` carries `grace=`. |
| `app/auth/service.py` | `refresh_access_token` becomes `refresh_tokens -> RefreshResponse` with a new refresh token. |
| `app/auth/schemas.py` | `RefreshResponse.refresh_token`. |
| `cms/packages/sdk/` | Regenerated snapshot and client. |
| `cms/apps/web/auth.ts` | `refreshAccessToken` stores `refresh_token` and clears an `error` left by an earlier failed refresh (middleware now signs out on it). |
| `cms/apps/web/middleware.ts` | `auth(handler)` wrapper form, so the refreshed session cookie reaches the browser; a `RefreshAccessTokenError` session goes to `/login`. Static, API and public-route returns stay outside the wrapper. |
| `cms/apps/web/src/app/api/v1/[[...path]]/route.ts` | Same wrapper. This route is outside the middleware matcher and every SWR fetch goes through it; a bare `auth()` here would rotate the token and drop the cookie. |
| `cms/apps/web/src/app/api/v1/[[...path]]/route.test.ts` | Real next-auth: an expired session through the proxy gets a cookie holding the rotated token and no stale error. |
| `cms/apps/web/vitest.config.ts` | Inline `next-auth` so it loads under vitest (it imports `next/server` without an extension). |

## Not doing

Logout revoking the refresh token; revoking a token family on reuse after the window; the Redis fail-open; server-side branches of `src/lib/sdk.ts` and `src/lib/auth-fetch.ts` (no server component or action reaches them).

## Validation

1. The replay test fails on the unfixed route, then passes.
2. `make check-full`, then `make ci-fe`.
