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

- `mcp.duckdb-vectors.json` — the next version of the listing, as it goes to
  `contributions/mcp-servers/` in HOL-Guard. It validates against
  `contracts/mcp-servers/contribution.v1.schema.json` of that repository.
- `duckdb-vectors-tools.json` — the MCP tool inventory: a complete JSON-RPC 2.0
  `tools/list` result for the twelve tools of a server started with no folder,
  captured from `src/duckdb_vectors/mcp_server.py` via the server's own
  `list_tools()`. Single page, no pagination. Regenerate it from the live server
  if the tool surface changes.
- `duckdb-vectors-review.json` — the reviewed per-tool policy: a `state`
  (`allow`/`review`/`block`/`inherit`), a `rationale`, and an HTTPS `evidence`
  URL per tool. Every tool is `review` (not `allow`). The tools that describe,
  count and list open the file read-only and locked down, with no file or
  network access, but they disclose the content of the corpus
  (`local-file-read`). `search` and `read_document` open a store that connects
  writable and ensures schema (`local-file-write`), and `search` embeds via the
  configured backend, a network call under the opt-in Bedrock backend
  (`external-network-read`). A search can also rebuild an outdated keyword index,
  which may download the `fts` extension of DuckDB. `cluster_documents` writes
  drafts of groups in the database. `index`, `update_vocabulary` and
  `assign_labels` need a folder, so the inventory has none of them; the policy
  lists them, since HOL-Guard does not look at the arguments of a launch.
  The server publishes MCP annotations, and the classification is still
  justified from the source.

The merged listing describes an earlier surface. The twelve tools of
[#170](https://github.com/bernard357/duckdb-vectors/issues/170) replace it, since
v261227, so the next version needs a new HOL-Guard review: a pull request that
changes `contributions/mcp-servers/mcp.duckdb-vectors.json` only. The trust
binding does not change.

## What is NOT here

The HOL-Guard CLI and a HOL-Guard checkout. The remaining steps —
`hol-guard extensions generate --from mcp` / `validate` / review / `generate
--from snapshot` / `diff` / `apply` / draft PR — run from a HOL-Guard checkout
using these files as inputs.

## Identity

- Launcher: `uvx` · Package: `duckdb-vectors`
- Homepage: <https://github.com/bernard357/duckdb-vectors>
- Upstream version: `261227`
- Publisher: `community.bernardpaques` (Bernard Paques)

## Regenerating the inventory

The inventory is the server's `list_tools()` output wrapped as a JSON-RPC
`tools/list` result. Rebuild it by loading the server
(`duckdb_vectors.mcp_server.build_server`) and serialising each tool's `name`,
`description`, input and output schemas, and annotations. Finalize the package version and tool
inventory before the HOL-Guard review: changing source bytes, identity, or
metadata invalidates the review binding.
