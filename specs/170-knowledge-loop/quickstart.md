# Quickstart: check the knowledge loop

Run after the implementation, on public documents only. See the [contract](contracts/mcp-tools.md) for the fields.

## Prerequisites

- `make lint` and `make test` pass.
- A copy of `documentation/` as pages, indexed with a local model, and a manifest with `mcp: {write: true}`.
- An MCP client on `duckdb-vectors mcp`.

## Steps

1. List the tools: 15 with the permission, 13 without. Neither `cluster` nor `clusters` is there.
2. `cluster_documents` with the defaults: several groups, none with most of the pages. The same call gives the same groups.
3. `describe_clusters("categories")`: terms and headings that a person can name.
4. `count_documents` with `cluster_group`: the size given by the description.
5. `update_vocabulary` with one topic and `dry_run`, then without: one block added, the rest unchanged.
6. `assign_labels` to a group, with one exclusion: one sidematter file per member.
7. `index`, then `count_documents` on the topic: the members without the exclusion. The draft is still `current`.
8. `duckdb-vectors annotate`, then `annotate --check`: the assigned labels are unchanged.
9. `assign_labels` with `remove`, then `index`: no document has the topic.
10. `duckdb-vectors cluster` and `dv sql "SELECT * FROM kb_clusters"` work as before.

## Measures

SC-001 to SC-005 and SC-010, on the reference corpus, on a corpus with PDF files, and with a second model. Results are recorded here.
