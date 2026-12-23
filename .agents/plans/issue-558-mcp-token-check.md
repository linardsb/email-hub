# Issue 558: the MCP HTTP server accepts the tokens REST accepts, and no others

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/558

## Root cause

| Metric | Value | Why |
|---|---|---|
| Severity | Medium | A 7-day refresh token got `read` scope on MCP; a revoked access token kept its role's scopes until it expired. |
| Complexity | Low | One shared function, three callers, tests. |
| Confidence | High | Read on `0caa31e8`; the new MCP tests fail on the unfixed `app/mcp/auth.py`. |

Nothing owned the rule "this bearer token is an acceptable access token". REST `get_current_user` (`app/auth/dependencies.py`) and websocket `authenticate_websocket` (`app/streaming/websocket/auth.py`) each wrote it inline; `verify_mcp_token` (`app/mcp/auth.py`) never copied it. It checked neither `type` nor revocation. A refresh token carries `role: ""`, which `_role_to_scopes` maps to `read`.

## Decisions (owner)

- One shared check used by REST, websocket and MCP (`shared-check-all-three`).
- MCP user-existence and `is_active` checks are left for a follow-up (`leave-for-follow-up`).

## Changes

| File | Change |
|---|---|
| `app/auth/token.py` | `verify_access_token(token) -> TokenPayload \| AccessRefused`: decode, require type `access`, check revocation. `AccessRefused.reason` is `invalid`, `wrong_type` or `revoked`. No logging or catch-all of its own. |
| `app/auth/dependencies.py` | `get_current_user` calls it. Same 401 details, header and events (`auth.token_invalid`, `auth.token_revoked`). |
| `app/streaming/websocket/auth.py` | `authenticate_websocket` calls it. Same `collab.ws.auth_failed` reasons. |
| `app/mcp/auth.py` | `verify_mcp_token` calls it and logs `mcp.auth_failed` at warning with the reason. Return shape, `_role_to_scopes` and the catch-all unchanged. |
| `app/auth/tests/test_token.py` | Four owner cases. |
| `app/auth/tests/test_dependencies.py` | REST refusals for a refresh and a revoked token. |
| `app/mcp/tests/test_auth.py` | Real tokens through `MCPAuthMiddleware`: refresh and revoked get 401, a viewer token reaches the app with `read` scope. The valid-token unit test uses a real token. |
| `app/streaming/websocket/tests/test_auth.py` | Patch targets move to `app.auth.token.*`; a refresh-token case. |

## Not doing

MCP user-state checks; websocket `is_active`; refresh-token replay on `POST /auth/refresh`; the Redis fail-open in `is_token_revoked`; `MCP__STDIO_SCOPE`.

## Validation

1. New MCP tests fail on the unfixed `app/mcp/auth.py`, then pass.
2. `grep -rn 'type != "access"\|is_token_revoked(' app --include='*.py' | grep -v /tests/` matches only `app/auth/token.py`.
3. `make check-full`.
