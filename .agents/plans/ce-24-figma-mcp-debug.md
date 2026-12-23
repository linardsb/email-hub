# CE-24: Figma MCP server as a developer debug tool (#443)

Part of #439. Docs only: no code, no converter output change, no test, no A3. Loop: PIV (`piv-implement` on
this plan, then `piv-validate`).

## Goal

A developer running `converter-fix` on a failing section can pull the Figma node itself (screenshot and
layer outline) through the remote Figma MCP server and compare it with the CE-21 crop. Not pipeline input.

## Files

| File | Action | What |
|---|---|---|
| `.claude/skills/converter-fix/references/figma-mcp-debug.md` | create | When, connect, node-id spellings, the two calls, limits (dated), why not pipeline input, `get_variable_defs` note, worked example on maap section 10 |
| `.claude/skills/converter-fix/SKILL.md` | edit | One pointer in step 2's hub-MCP block, one entry under `## Resources` |

Untouched: `.mcp.json`, `app/`, `docs/fidelity-gate.md`.

## Tasks

| # | Task | Check |
|---|---|---|
| 1 | Re-run `uv run python -m app.design_sync.diagnose.convert data/debug/5 --out <scratch>` at the build head; look at `crops/5/2833_1710.png` | the row quoted in the reference matches `sections.json` |
| 2 | Re-fetch the Figma rate-limits, tools, remote-install and Variables REST pages | figures carry the fetch date and URL |
| 3 | Write the reference and the two SKILL.md edits | `grep -n figma-mcp-debug .claude/skills/converter-fix/SKILL.md` shows 2 hits; every `file:line` exists; no file key or private path in the new file |
| 4 | `piv-validate` (`make check-full`); restore `skill-versions.yaml` stamps | green |

## Sources

- Owner of the corpus file link: `docs/figma-email-template-reference.md:6` (pointed to, not copied).
- Row shape (`node_id`, crop path): `docs/fidelity-gate.md` § Converting one case.
- Baseline row: `data/debug/fidelity_baseline.json` key `2833:1710`.

## Deviation from the stage plan

The stage plan's worked example compared pill x/width with "an even 138px column split" (552 / 4). The
build-head run shows no even split: `structure.json` columns are 137/144/109/162 and `out.html` emits
136/143/108/165 (both observed, both sum to 552, derived). The crop's spacing difference is pill alignment
inside each column (design: left edge; render: centred). The example says that instead.

## Done check

Skill reference updated; one worked example on a failing maap section. The Figma outputs in the example
stay `expected` until someone with a Dev or Full seat runs the two calls.
