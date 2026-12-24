# Figma MCP server: debug one failing section

Detail for `converter-fix` step 2. A developer debug aid only: the converter never calls it, and factory
stages cannot use it (no interactive sign-in).

## When

A section scores low in `convert_case` / `score_section`, or its crop looks wrong, and the row's
`diagnostics` and the converter warnings (`docs/fidelity-gate.md` § Converting one case) do not explain
it. Those stay the first read. The Figma node itself is ground truth that does not depend on the committed
REST extract (`structure.json`) or the committed reference PNG.

## Connect once

Remote server, no desktop app: `claude mcp add --transport http figma https://mcp.figma.com/mcp`. Local
scope (the default), not committed to `.mcp.json`, as with the hub server in SKILL.md step 2. In a new
session run `/mcp`, select `figma`, then Authenticate and Allow access in the browser. Source:
https://developers.figma.com/docs/figma-mcp-server/remote-server-installation/ (it also offers a plugin
install that does the same).

## One node, three spellings

| Where | Spelling |
|---|---|
| `node_id` in a `sections.json` row, key in `data/debug/fidelity_baseline.json` | `2833:1710` |
| crop file, `.tmpscratch/convert/<case>/crops/<case>/` | `2833_1710.png` |
| Figma URL | `node-id=2833-1710` |

The remote server reads the node from a link in the prompt ("include a link to a frame or layer"; selection
works only with the desktop server). Build it as `https://www.figma.com/design/<file key>/?node-id=<id with
- for :>`. For the corpus cases the file key is in the link at `docs/figma-email-template-reference.md:6`.

## The two calls

Source: https://developers.figma.com/docs/figma-mcp-server/tools-and-prompts/

- `get_screenshot`: a screenshot of the node. Compare it with both halves of the crop (design left, render
  right). If it disagrees with the design half, the committed reference or extract is stale, not the
  converter.
- `get_metadata`: an XML outline of the node with layer ids, names, types, positions and sizes. Compare
  the children's x and width with the same nodes in `data/debug/<case>/structure.json`, and the node's
  size with the row's `design_box` in `fidelity_baseline.json`. A mismatch means the extract is stale.

## Access and limits

As read on 2026-12-23 from https://developers.figma.com/docs/figma-mcp-server/rate-limits-access/ (Figma
says it may change them at any time; re-read before relying on them):

| Seat | Starter | Professional | Organization | Enterprise |
|---|---|---|---|---|
| View, Collab | 20 a month | 20 a month | 20 a month | 20 a month |
| Dev | none | 200 a day | 200 a day | 600 a day |
| Full | none | 5,000 a day | 7,500 a day | 10,000 a day |

Not Enterprise-only, but usable limits need a Dev or Full seat. Debugging one section takes a handful of
calls.

## Why it is not pipeline input

- Only clients in the Figma MCP catalog (such as Claude Code, VS Code, Cursor) can connect, with
  interactive sign-in (remote-server page above), so the FastAPI service cannot call it headless.
- The limits above are low for a pipeline.
- Its code tool, `get_design_context`, outputs React and Tailwind by default (tools page above).

The REST pull (`diagnose.extract`, the `extract_design` tool) stays the input.

## Side note: `get_variable_defs`

Returns the variables and styles used in the selection (colours, spacing, typography). It is a partial,
interactive-only workaround for the Variables REST API, which needs a Full seat in an Enterprise org
(https://developers.figma.com/docs/rest-api/variables/). The converter does not use it.

## Worked example: maap (case 5), section 10

**The row** (observed: `uv run python -m app.design_sync.diagnose.convert data/debug/5 --out <scratch>`
at `0caa31e8`, environment `{'image': 'unpinned', 'playwright': '1.63.0'}`): `section_10`, `node_id`
`2833:1710`, template `column-layout-4`, confidence 1.0, score 0.6639, no diagnostics. Lowest in the case.
The pinned baseline for this node was 0.66 then, `design_box [24, 2105, 552, 40]` (`fidelity_baseline.json`).
#566 has since fixed the centring described below; the bolder labels remain.
The two scores come from different environments and are not compared (`docs/fidelity-gate.md` § Converting
one case).

**The crop** `crops/5/2833_1710.png` (observed): four dark city pills (Singapore, Hong Kong, Berlin,
Taipei). In the design half each pill sits at the left edge of its column; in the render each is centred
in its column and the labels look bolder.

**What the repo already says** (observed):

- `structure.json`: columns 137, 144, 109 and 162 wide (137 + 144 + 109 + 162 = 552, derived); each
  button (88, 95, 60 and 61 wide) starts at its column's x; labels Helvetica 14px, weight 400.
- `out.html` from the run: columns 136, 143, 108 and 165 (sum 552, derived), a centred column cell from
  `email-templates/components/column-layout-4.html`, labels `font-weight:400`.

So the extract and the output agree on widths and weight. The open questions are whether the extract still
matches the live node, and where the bolder look comes from.

**The calls**, on `https://www.figma.com/design/<file key>/?node-id=2833-1710`:

- `get_metadata`: do the four columns and the button positions inside them match `structure.json`? If yes,
  the extract is current and the gap is in how the converter places the button in its column.
- `get_screenshot`: is the label weight in the live node the same as in the design half of the crop? If
  yes, the bolder render is a font or rendering difference, not a data difference.

Output of both calls: expected, not yet run. Replace this line with real output after a run with a Dev or
Full seat.
