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
| `app/auth/routes.py` | Issue, then claim, then return: a lockout (423) or database error (500) does not use up the token. `refused` gives the same 401. The trailing `revoke_token` call goes. `refresh_completed` carries `grace=`. |
| `app/auth/service.py` | `refresh_access_token` becomes `refresh_tokens -> RefreshResponse` with a new refresh token. Its `auth.token_refreshed` log goes: it would fire before a reused token is refused, and the route logs `refresh_completed`. |
| `app/auth/schemas.py` | `RefreshResponse.refresh_token`. |
| `cms/packages/sdk/` | Regenerated snapshot and client. |
| `cms/apps/web/auth.ts` | `refreshAccessToken` stores `refresh_token` and clears an `error` left by an earlier failed refresh (middleware now signs out on it). A 401 ends the session; any other failure is retried after 10 s, whatever the number of tabs. Refreshes two session polls (30 s) before expiry. `readSession` reads the session without refreshing. The session carries `accessTokenExpiresIn`. |
| `cms/apps/web/src/components/session-keep-alive.tsx` | New. Reads the session every `SESSION_POLL_SECONDS` (15) and ignores the result, so an open page renews its cookie before expiry. Images load through the proxy, which cannot refresh. Not `SessionProvider`'s `refetchInterval`: that takes one failed read as signed out and stops. |
| `cms/apps/web/src/app/layout.tsx` | Renders `SessionKeepAlive` inside an unchanged `SessionProvider`. |
| `cms/apps/web/middleware.ts` | `auth(handler)` wrapper form, so the refreshed session cookie reaches the browser; a `RefreshAccessTokenError` session goes to `/login`. Static, API and public-route returns stay outside the wrapper. |
| `cms/apps/web/src/app/api/v1/[[...path]]/route.ts` | Uses `readSession`: never refreshes and never writes the session cookie. A proxied call can last 120 s, so refreshing here would hold back the only copy of the new token past the grace window, and writing the cookie would put an old one back. |
| `cms/apps/web/src/lib/auth-fetch.ts` | The 60 s token cache ends when the access token does, so the client refreshes through `/api/auth/session` before it calls the proxy. |
| `cms/apps/web/src/app/api/v1/[[...path]]/route.test.ts` | Real next-auth, a cookie jar and a rotating fake backend: a slow proxied call around a refresh, in both orders; the client cache; images on a page left open past expiry; the same page through an outage of session reads; a refused session stops retrying and the page learns of it; a failed refresh is retried at a bounded rate and recovers. |
| `cms/apps/web/vitest.config.ts` | Inline `next-auth` so it loads under vitest (it imports `next/server` without an extension). |

## Not doing

Logout revoking the refresh token; revoking a token family on reuse after the window; the Redis fail-open; server-side branches of `src/lib/sdk.ts` and `src/lib/auth-fetch.ts` (no server component or action reaches them).

## Validation

1. The replay test fails on the unfixed route, then passes.
2. `make check-full`, then `make ci-fe`.
