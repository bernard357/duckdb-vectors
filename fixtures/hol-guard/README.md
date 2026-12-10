# HOL-Guard MCP contribution — staging reference

Reference material for contributing the `duckdb-vectors` stdio MCP server to
[HOL-Guard](https://github.com/hashgraph-online/hol-guard) as an __MCP server
contribution__. These files are produced from this repository's MCP server and
staged here; the canonical contribution is generated, reviewed, and bound inside
a HOL-Guard checkout with its `hol-guard extensions` CLI (not present in this
repo).

## Listing

The contribution was merged in
[hashgraph-online/hol-guard#6481](https://github.com/hashgraph-online/hol-guard/pull/6481)
and is published in the HOL Guard Extensions Directory:
<https://hol.org/guard/extensions/mcp.duckdb-vectors>.

## Files

- `duckdb-vectors-tools.json` — the MCP tool inventory: a complete JSON-RPC 2.0
  `tools/list` result for the four tools of a server started with no folder
  (`search`, `report`, `schema`, `sql`), captured from
  `src/duckdb_vectors/mcp_server.py` via the server's own `list_tools()`.
  Single page, no pagination. Regenerate it from the live server if the tool
  surface changes.
- `duckdb-vectors-review.json` — the reviewed per-tool policy: a `state`
  (`allow`/`review`/`block`/`inherit`), a `rationale`, and an HTTPS `evidence`
  URL per tool. Every tool is `review` (not `allow`). For `search` and
  `report`, opening the store
  connects writable and ensures schema, so a call can create the database file
  (`local-file-write`); `search` embeds via the configured backend, a network
  call under the opt-in Bedrock backend (`external-network-read`); and `search`
  returns chunk text/metadata while `report` returns the db path and source
  paths. (Corrected after maintainer review on PR #6481.) `schema` and `sql`
  (issue #122) open the file read-only and locked down, with no file or network
  access, but `sql` can return any chunk text (`local-file-read`); they are not
  yet in the merged listing, so the next version needs a new HOL-Guard review.
  The server publishes no MCP annotations, so classification is justified from
  the source.

## What is NOT here

The HOL-Guard CLI and a HOL-Guard checkout. The remaining steps —
`hol-guard extensions generate --from mcp` / `validate` / review / `generate
--from snapshot` / `diff` / `apply` / draft PR — run from a HOL-Guard checkout
using these files as inputs.

## Identity

- Launcher: `uvx` · Package: `duckdb-vectors`
- Homepage: <https://github.com/bernard357/duckdb-vectors>
- Upstream version: `261026`
- Publisher: `community.bernardpaques` (Bernard Paques)

## Regenerating the inventory

The inventory is the server's `list_tools()` output wrapped as a JSON-RPC
`tools/list` result. Rebuild it by loading the server
(`duckdb_vectors.mcp_server.build_server`) and serialising each tool's `name`,
`description`, and input schema. Finalize the package version and tool
inventory before the HOL-Guard review: changing source bytes, identity, or
metadata invalidates the review binding.
