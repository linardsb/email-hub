# Issue 553: the MCP stdio server can be used from a local client

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/553

## Root cause

| Metric | Value | Why |
|---|---|---|
| Severity | Medium | Every tool is refused over the documented local entry point. HTTP `/mcp` works. No data risk. |
| Complexity | Low | Three source files, one client config, docs and tests. |
| Confidence | High | Reproduced on `a00568fe`. |

1. **Calls are refused.** `require_scope` denies when `current_scopes_var` is `None`, and only `MCPAuthMiddleware` (HTTP) set it. The entry point dates from `94994d3e`; the scope gate added in `d38be734` (#41) made every stdio call fail.
2. **Logs reach stdout.** The entry point shared stdout with every other writer in the process: structlog's default, `setup_logging`, prints, SQLAlchemy's echo handler.

## Decision (owner)

Local stdio sessions get a fixed scope from a setting, default `read`; no token. The operator may raise it to `write` or `admin`. HTTP behaviour does not change. The token-type and revocation gaps in `verify_mcp_token` are a separate issue.

## Changes

| File | Change |
|---|---|
| `app/core/config/misc.py`, `app/core/config/__init__.py` | `MCPScope` (ordered, lowest first) and `MCPConfig.stdio_scope`. An unknown value fails validation at start; no fallback. |
| `app/mcp/auth.py` | `scopes_up_to()` owns "a scope includes the lower ones"; `_role_to_scopes` and the entry point both use it. `_ALLOWED_SCOPES` goes. |
| `app/mcp/__main__.py` | `main()` claims stdout, loads settings, sets up logging, sets the scopes, serves. Claiming comes first because loading settings can log. |
| `mcp-config.json` | Drop `HUB_API_KEY`, which nothing reads. The scope is not put here: it would override the operator's own setting. |
| `docs/ARCHITECTURE.md`, `.env.example` | Describe stdio access; regenerate. |
| `app/mcp/tests/test_stdio.py`, `app/mcp/tests/test_auth.py` | Subprocess sessions in raw JSON-RPC; a unit test for the default scope. The existing role tests guard the scope rule. |

Added after the first review:

| Finding | Change |
|---|---|
| F1: tools that save a QA result always failed over stdio | `main()` imports the `email_engine` and `templates` models. `qa_results` has foreign keys to their tables, and only the web app's routes loaded them. Not at module top, because loading them logs. |
| F2: the refusal did not say how to raise the scope | `scope_hint_var` in `app/mcp/auth.py`, empty by default and set only by the stdio entry point. The HTTP message is unchanged. |
| F3: the client config block did not state its conditions | The docstring says where and with which Python the client must launch it. |
| F4, F5: tests that guarded nothing new | Two tests removed from `test_auth.py`. |

**Why the file descriptor and not the logger:** redirecting only structlog leaves prints, library handlers and child processes on stdout, and it would edit a function the HTTP app uses.

**Why not `mcp.run(transport="stdio")`:** it always writes to `sys.stdout`. The SDK's `stdio_server(stdout=...)` takes our stream, at the cost of the private `mcp._mcp_server`.

## Validation

1. `test_stdio.py` fails on the unfixed code, then passes.
2. `app/mcp/tests` passes with the existing role and scope tests unedited.
3. `make check-full`.
4. `qa_check` over stdio against a scratch Postgres (review F1).

## Not in this change

- `verify_mcp_token` token-type and revocation checks (owner: separate issue).
- `app/mcp/server.py`, the HTTP middleware, `app/core/logging.py`.
- `mcp_batch_execute` demanding a `ctx` argument.
- SQLAlchemy's own echo handler writing raw SQL past the redaction in `app/core/database.py`.
- The design_sync tools of #441.

## Risk

An `mcp` 1.x update could move `_mcp_server`. The subprocess tests fail on that update.
