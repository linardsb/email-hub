# Issue 597: the first sign-in works on a fresh server

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/597.

## Root causes

| Fault | Cause |
|---|---|
| The first sign-in is refused with `MissingCSRF`. | Auth.js gives a new CSRF cookie to any session or csrf request that arrives without one (`@auth/core` `lib/init.js`). On `/login`, the session read of `SessionProvider` and the csrf read of `signIn()` were both sent without a cookie. When the session answer landed last, its cookie replaced the one that matches the token being posted. Only `/login` started without the cookie: `middleware()` returned for public routes before the `auth(...)` wrapper, which copies Auth.js cookies onto the page response (`next-auth` `lib/index.js`, `handleAuth`). |
| An early click reloads `/login` with empty fields. | Before React attaches `handleSubmit`, the browser submits the form itself. |
| Every refused sign-in reads "Invalid email or password". | `handleSubmit` showed that text for any error. Older bug in the same file, fixed here under engineering.md "What a stage finds" rule 1. |
| When the connection fails during sign-in, the login page is lost. | `signIn()` (`next-auth` `react.js`) first reads the providers and, when that read fails, sends the browser to Auth.js's error page itself. When its POST fails or returns non-JSON, it rejects, and `handleSubmit` did not catch it, so the error screen replaced the page. Same rule. |

The first fault does not depend on the dev server: the order of two answers decides it, so the fix is in the app.

## Changes

| File | Change |
|---|---|
| `cms/apps/web/src/middleware.ts` | The public-route check moves from `middleware()` into `authorize`, before the session check. `/login` now goes through the Auth.js wrapper like every other page, so its response carries the CSRF cookie. |
| `cms/apps/web/src/app/login/page.tsx` | Sign In is disabled in the served HTML and enabled once React has attached, through `useSyncExternalStore` as in `use-network-status.ts`. The wrong-credentials text shows only for `CredentialsSignin`; any other error `signIn()` returns, its rejection, or a failed providers read shows "Sign-in failed. Please try again." The page reads the providers itself before calling `signIn()`: one extra small request per sign-in. |
| `cms/apps/web/src/middleware.csrf.test.ts` | New, with the real Auth.js: `/login` sets the CSRF cookie. Separate because `middleware.test.ts` mocks `@/auth`. |
| `cms/apps/web/src/middleware.test.ts` | "allows /login without auth" asserted that `auth()` is not called, which is the bypass that caused the fault. It now asserts that `/login` opens without a session. `/login` also opens when `auth()` throws. |
| `cms/apps/web/src/app/login/page.test.tsx` | The served button is disabled; the two error texts; a rejected `signIn()`; a failed providers read. |

The disabled button reverses a "Not doing" line in `issue-595-login-form-post.md`, which said Enter would still submit natively. A browser does not submit a form on Enter while its submit button is disabled.

Opening `/login` with an expiring session now refreshes it in the middleware, as on every other page.

## Not doing

- More retries, longer timeouts, or a warm-up of the routes in `global-setup.ts`: they would hide the race.
- Retrying `signIn` on `MissingCSRF`.
- `auth.ts` returning null when the backend is down or limits logins, which still reads as wrong credentials: it needs its own error type.
- A timeout on the refresh request in `auth.ts`: older. A refresh that hangs already delayed every other page; it can now also delay `/login` for a user whose session is expiring.
- Sign-in through a server action: set aside in the #595 plan.
- Renaming `middleware.ts` to `proxy.ts`: a separate framework migration.

## Validation

1. The cookie, disabled-button, `MissingCSRF`-text, rejected-`signIn()` and failed-providers tests fail before the change and pass after it.
2. On three newly started dev servers, retries off, `login with valid credentials` and `logout redirects to login` pass first time, with no `MissingCSRF` and no native `POST /login` in the server log.
3. `make ci-fe`.
4. The CI "E2E Smoke Tests" log shows no flaky test and no `MissingCSRF`.
