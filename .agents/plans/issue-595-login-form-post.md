# Issue 595: The login form never puts credentials in the URL

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/595.

## Root cause

| Metric | Value | Why |
|---|---|---|
| Severity | Medium | The password can reach the address bar, browser history and any log that records full request addresses. It needs slow scripts and an early click, for example a password manager filling the form. |
| Complexity | Low | One attribute in one file. |
| Confidence | High | `cms/apps/web/src/app/login/page.test.tsx` fails on the unfixed page with `expected 'get' to be 'post'` (observed). |

The login `<form>` in `cms/apps/web/src/app/login/page.tsx` had `onSubmit={handleSubmit}` and no `method`. Until React hydrates, nothing calls `preventDefault`, so a click on Sign In is the browser's own submission, and the HTML default method is GET: the fields go in the query string (`/login?username=...&password=...`, observed in the issue).

## Changes

| File | Change |
|---|---|
| `cms/apps/web/src/app/login/page.tsx` | `method="post"` on the `<form>`, no `action`. A submit before hydration is a urlencoded POST to the current URL (`/login`, with any `callbackUrl`), so the fields go in the body. Next renders `/login` again: a urlencoded POST without an action ID is not a server action (`next/dist/server/app-render/action-handler.js`, read from source), and middleware lets `/login` through. After hydration `handleSubmit` calls `preventDefault` first, so normal sign-in does not change. |
| `cms/apps/web/src/app/login/page.tsx` (`handleSubmit`) | Found in review, fixed here under engineering.md "What a stage finds" rule 1 (small, same file): `handleSubmit` always pushed `/` and ignored the `callbackUrl` that `middleware.ts` sets. It now passes `callbackUrl` (or `/`) to `signIn` as `redirectTo` and pushes only the path, query and hash of `result.url`, with one leading slash. `result.url` is on Auth.js's base origin (`AUTH_URL`), which can differ from the address the user opened (127.0.0.1, a LAN name, an IP); pushing it whole sent the browser to another origin without the session cookie (product review, observed). Collapsing leading slashes stops a `//host` path from leaving the site. Auth.js's default `redirect` callback (`@auth/core` `lib/init.js`; `auth.ts` does not override it) turns a path into an address on this site and replaces any other origin with the site root, so no validation is added here. |
| `cms/apps/web/src/app/login/page.test.tsx` | New. Renders the page with `renderToString` (the HTML the browser has before any script), and asserts the form's method is `post` and the submit button has no `formmethod` override. A second test signs in from `/login?callbackUrl=%2Fprojects` and asserts `signIn` gets `redirectTo: "/projects"` and the router is pushed to the path of `result.url` when its origin differs, including a `//host` path. |

## Known limit

A click before hydration still does not sign the user in: `/login` reloads with empty fields. The item asks only that no credentials go in a URL.

## Not doing

- Sign-in without JavaScript (a server action calling next-auth's server `signIn`).
- A React 19 `<form action>` with form replay: React resets the fields after the action, so a failed sign-in would clear the typed email.
- Disabling the button until hydration: Enter in a field still submits natively, and the item does not ask for it.

## Validation

1. The form-method test fails on the unfixed page (`"get"`), then passes. The callbackUrl tests fail on the unfixed `handleSubmit` (`push` not called with the callback path), then pass; the `//host` case fails with the slash collapse removed.
2. `make ci-fe`.
