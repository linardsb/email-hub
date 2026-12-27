# Land

Which ready changes may land without asking Linards, and how a change lands. Linards decided this on 27 Dec 2026. `CLAUDE.md` ("PR flow") and `.claude/references/conventions.md` (`## pr`) point here. A change these lines allow lands without an ask. Every other change lands only on Linards's recorded `land` answer for it.

## May land without asking

The land gate judges only the six lines in this section. A change lands without an ask only when all six hold. Any line that fails, or that you cannot establish, is an ask; name it by its name.

- **Targets main.** The pull request's base branch is `main`.
- **Checks green.** Every required check (the ones branch protection on `main` lists) is green at the change's head. No checks reported at the head means ask. Semgrep is advisory and does not count (`host.md`).
- **Checked head.** The head is the commit the factory's last approving check read, or every commit since only merged the landing branch in and left the change's own lines as they were (the gate's reading of the commits says `same`, or `moved` with the change's own lines unchanged). A head no approving check read, or no approving check at all, fails this line.
- **Not a draft.** The pull request is ready for review. Only CI's `ready` job takes it out of draft; nobody else does.
- **No protected path.** Whatever its kind, the change touches nothing listed under "Protected" below and does none of the things listed there.
- **One kind.** The change falls clearly into one of the kinds below. Say which one. The kinds are definitions for this line, not separate lines: a change needs to match only one. When it matches none, or it is unclear which, this line fails.

### Protected

Definitions for the "No protected path" line, not separate lines.

- **What steers agents or the factory:** anything under `.archon/`, `.claude/` or `.agents/`; any `CLAUDE.md`, `AGENTS.md` or `SKILL.md`; `.mcp.json`; markdown under `app/` or `data/`. Under `app/` that is each agent's `SKILL.md`, `skills/`, `safety_preamble.md` and the knowledge seeds in `app/knowledge/data/seeds/`; under `data/clients/` the per-client skill overlays that `app/ai/agents/skill_loader.py` loads.
- **A weaker test or a re-stamped baseline:** deleting, skipping or xfailing a test, weakening an assertion, or re-stamping a baseline, snapshot or expected output, such as `data/debug/fidelity_baseline.json`, `data/debug/ladder_snapshot.json` or `data/debug/**/expected.html`.
- **CI and hook files:** `.github/`, `.pre-commit-config.yaml`, `scripts/ci-local-fallback.sh` (the pre-push hook), `Makefile` (CI runs its targets), `.claude/hooks/`, `.claude/settings.json`.
- **A public page:** an `index.html` at the repo root. A push of it to `main` deploys a public page through `.github/workflows/deploy-pages.yml`.

### The kinds

- **Docs only.** Only documentation or markdown files change. Not docs: anything "Protected" lists, and any file a policy in `.archon/factory/policy/` names, such as `docs/email-hub-overview.md`, `docs/feature-scope.md` and `PRD.md` (named in `direction.md`).
- **Tests only.** Only test files and test fixtures change: `tests/`, `app/**/tests/`, `conftest.py`, `cms/**/*.test.ts(x)`, `cms/apps/web/e2e/`, `services/**/*.test.js`.
- **Small fix.** A bug fix of at most 100 changed lines, additions and deletions together, as the gate's own size reading at the head (`now`) states it. It touches none of:
  - a database migration or schema: `alembic/`, `alembic.ini`, or an ORM model: any file that defines a `__tablename__`, mostly `app/**/models.py` and `app/**/*_models.py` (CI's `alembic check` holds models and migrations equal);
  - an API contract: a router module (`app/**/routes.py`, `app/**/*_routes.py`, `app/core/health.py`), `app/main.py`, a schema module (`app/**/schemas.py`, `app/**/*_schemas.py`, `app/**/schemas/`), the MCP tool interface (`app/mcp/tools/`, `app/mcp/server.py`), `cms/packages/sdk/openapi.json` or `cms/packages/sdk/src/client/` (CI's `sdk-check` job fails when the SDK drifts).
- **Dependency bump.** Only dependency versions change: a lockfile (`uv.lock`, `cms/pnpm-lock.yaml`, `services/maizzle-builder/package-lock.json`), and in `pyproject.toml` or a `package.json` only the version lines of dependencies. No code, no config, no other file. A bump that also changes `.secrets.baseline` is not this kind.

## How a change lands

Not conditions for the gate.

- Merge as one squashed commit.
- The check before landing is the host's: every required check green at the change's head. There is no separate combined-tree command.
- If a change is still a draft when it reaches the land stage, end `stop` and say so. Do not end `merge`: the merge step would take it out of draft.
- Agents never merge by hand, with any command. Only the land stage merges.

## After landing

Not conditions for the gate.

- This policy names no check that must hold on `main` after a landing. The landed check ends `none`; the factory starts no fix and opens no repair.
- After any landing, start no new work. Linards orders any fix.
