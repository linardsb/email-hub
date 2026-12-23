# Dependency Debt — Deferred SCA Findings

Registry of vulnerability findings surfaced by CI tools (pip-audit, Trivy)
that are intentionally suppressed at the gate. Each entry must record:
package, advisory ID, severity, why deferred, expected fix trigger, owner.

For Dependabot-surfaced advisories, see `docs/dependabot-status.md` — the same
upstream CVE may appear in both registries when both gates flag it.

## pip-audit deferrals (`uv run pip-audit --strict --ignore-vuln <ID>`)

| Package | Advisory | Severity | Pinned at | Why deferred | Fix trigger | Owner |
|---|---|---|---|---|---|---|
| pip | [CVE-2026-3219](https://github.com/advisories/GHSA-58qw-9mgm-455v) (GHSA-58qw-9mgm-455v) | medium | 26.0.1 | No upstream patch released; vulnerability is in pip's parsing of attacker-crafted package files (tar+ZIP). We resolve only against PyPI through `uv` and do not pip-install attacker-controlled URLs. Same item tracked as Dependabot #101 in `docs/dependabot-status.md`. | pip releases a patched version | Linards |
| pip | [PYSEC-2026-196](https://osv.dev/vulnerability/PYSEC-2026-196) | high | 26.1.1 | Newly disclosed (fix: pip 26.1.2). pip is the installer, not a project dependency; we resolve only against PyPI through `uv` and do not pip-install attacker-controlled URLs. Same low-reachability rationale as CVE-2026-3219 above. | bump pip to >=26.1.2 | Linards |
| pillow | [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) (GHSA-rr9w-vmjp-9cg9) | medium | 13.0.0 | No patched release (affects <= 13.0.0, the latest). The crash needs ImageMath integer division or modulo by -1 on a crafted image. No tracked Python file calls ImageMath, and no other installed package references it. | Pillow releases a patched version | Linards |

CI invocation lives at `.github/workflows/ci.yml` (backend job, `pip-audit` step) and `Makefile :: ci-be`.

## Trivy deferrals (`.trivyignore`)

CI scans the app image and the db image with `.trivyignore`. Each entry needs a reason and an
`exp:YYYY-MM-DD` date, and a row in this table.

| Image | CVE | Severity | Why deferred | Expires | Owner |
|---|---|---|---|---|---|
| _none_ | | | | | |

**Expiry is real:** from 00:00 UTC on its `exp:` date an entry stops working, Trivy reports the CVE again
and CI goes red. Re-check the entry before that date. The old `# expires:` comments were never read, so
those entries never lapsed. Checked 2026-12-18 with Trivy 0.70.0 on the old base image: a future `exp:`
hid CVE-2025-68121, the day before and the same day both showed it, and `# expires:2026-08-31` still hid it.

**gosu (cleared 2026-12-18):** the 36 entries that used to be here were all Go stdlib CVEs in
`/usr/local/bin/gosu`, the binary the postgres entrypoint uses to switch from root to `postgres`. The pinned
pgvector base ships gosu 1.19 built with go1.24.6. `db/Dockerfile` now builds gosu 1.20 on Go 1.27.5 and
copies it over that binary. HIGH/CRITICAL findings in gosu went from 31 to 0 (local arm64 scans). The other
5 entries hid CVEs that Trivy now rates MEDIUM, which CI does not report.
Newer base images do not help. Checked 2026-12-18 (`gosu --version` in each pulled image): `pgvector/pgvector:pg16`,
`pg17` and `pg18` (built 2026-12-08) and `postgres:16` (built 2026-12-16) all ship gosu 1.20 built with go1.24.6.

**Re-check trigger:** when Trivy reports a CVE in `usr/local/bin/gosu`, bump the Go image in `db/Dockerfile`
(tag and digest) to a release that fixes it, and rebuild. If the CVE is in a Go module such as
`golang.org/x/sys` and not in `stdlib`, bump the gosu commit instead. Add an ignore entry only if neither
has a fix. When a pgvector `pg16` image ships gosu built on a patched Go, drop the build stage.

**These pins are bumped by hand:** `.github/dependabot.yml` has no `docker` section. `renovate.json5` lists
the `dockerfile` manager, but Renovate has never opened a PR here (checked 2026-12-18). Even if it ran, it
would not see the gosu commit, which sits in a `go install` line.

**Note:** OpenSSL/libssl3 CVEs (CVE-2026-31789 + 4 related HIGHs) are *fixed* by an
`apt-get upgrade libssl3 openssl` step in `db/Dockerfile` rather than ignored — Debian
ships a patched 3.0.19-1~deb12u2 in `bookworm-security`. They never reach this table.

## mypy stub-gap deferrals (post-Phase 3 §3.5)

Recorded here once Phase 3 §3.5 reduces the `[[tool.mypy.overrides]]` block
in `pyproject.toml` — only the modules we cannot remove (no published stubs)
remain, with a one-line justification.

## How to re-check

```bash
# pip-audit (backend)
uv run pip-audit --strict

# Trivy: same version and settings as CI. --no-cache matters: a cached
# `apt-get upgrade` layer reports Debian CVEs that a fresh build does not have.
docker build --no-cache -t email-hub:local .
docker build --no-cache -t email-hub-db:local -f db/Dockerfile db/
for image in email-hub:local email-hub-db:local; do
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD:/w" -w /w \
    aquasec/trivy:0.70.0 image --severity HIGH,CRITICAL --ignore-unfixed \
    --exit-code 1 --ignorefile .trivyignore "$image"
done

# gosu version and the Go release it was built with
docker run --rm --entrypoint gosu email-hub-db:local --version
```
