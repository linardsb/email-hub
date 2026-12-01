# Consolidated dependency update, December 2026

Supersedes Dependabot PRs #481 #482 #483 #485 #486 #487 #488 #490 #491 #494 #509 #511 #512 #513 #514.

## Why one PR

All 15 were red. The shared cause was `main`'s `uv.lock`, not the bumps:

- **pip-audit** (Backend job) found 84 vulnerabilities in 9 packages: aiohttp, brotli, certifi, dnspython, filelock, mcp, msgpack, pillow, soupsieve. `observed`: run 45978239904 (#514, a cms-only PR, so the lock it audited was `main`'s).
- **Trivy** found 47 HIGH/CRITICAL findings (41 HIGH, 6 CRITICAL), all in the image's Python packages. The Debian layer had 0. `observed`: same run.

Two PRs also failed on their own changes:

- **#513:** ruff 0.17 SIM102 at `app/core/middleware.py:62`.
- **#488:** mcp 2.x removes `FastMCP` from `mcp.server.fastmcp`.

## Decisions (user, 2026-12-01)

| # | Decision |
|---|---|
| D1 | Include the security major bumps: pillow 13, filelock 4 (transitive, via cognee and huggingface-hub), soupsieve 4 (transitive, via beautifulsoup4). |
| D2 | Use mcp 1.30.0. It clears the CVE without moving to the 2.x API. Bounded `<2` in `pyproject.toml`. |
| D3 | Hold playwright (Python) at 1.63. `Makefile` derives `FIDELITY_IMAGE` from the lock version, and a bump changes the fidelity baseline image. Bounded `<1.64`. |
| D4 | Include anthropic 1.11.0 (#485), vitest 5, jsdom 30 and mcp only if their gates stay green. |

## Method

| Step | Detail |
|---|---|
| Python lock | `uv lock -P <pkg>…` with uv 0.9.18 (the fidelity image's uv) so the lock stays at revision 3. Only the packages from the PRs plus the CVE packages. `--upgrade` on everything would also have pulled python-liquid 3, which breaks `liquid_syntax.py:147`. |
| JS manifests | Apply each PR's `package.json` diff. Conflicts in `cms/apps/web` and `cms/packages/ui` between #483 and #514 are resolved by taking the higher version. |
| JS lock | `pnpm install` then `pnpm dedupe`. Without the dedupe, `@email-hub/ui`'s Radix packages kept the old React 19.2.7 peer: two copies of React loaded and 12 `property-panel` tests failed. |
| maizzle lock | `npm@10 install --package-lock-only` |

## Code fixes

| File | Fix |
|---|---|
| `app/core/middleware.py:62` | Merge the nested `if` (SIM102). Behaviour is the same. |
| `app/core/observability.py:74,103` | opentelemetry-api 1.45 ships type information, so the `import-not-found` ignore on `trace` is now unused. The `set_tracer_provider` call gets a pyright `reportUnknownArgumentType` ignore. |
| `app/design_sync/tests/test_outlook_ghost_arithmetic.py:113,119` | mypy 2.4.1 types the items of `reversed(list[dict])` as `Any`, which triggers `no-any-return`. Changed to iterate `self.frames[::-1]`. |
