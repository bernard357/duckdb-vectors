# Quickstart: validate the typed MCP retrieval surface

This guide proves the new surface end to end. Use `make` targets and `UV_NO_SYNC=1 uv run` for venv tools; do not activate a virtual environment or call `.venv/bin/` directly.

## Prerequisites

- A checkout on the current branch with dependencies synced by `uv`.
- The `hashing` embedder, so no network call or model download is needed.
- A small folder of Markdown pages with scalar, array, numeric, boolean and missing frontmatter attributes; `fixtures/topics` covers the basic case, and the new fixture added for this feature covers the rest.
- For `vocabulary`, a SKOS Turtle scheme and the optional `skos` extra (`rdflib`).

## Build and check

1. Index a folder and confirm the job reaches `idle`:

   `UV_NO_SYNC=1 uv run duckdb-vectors mcp --index fixtures/topics`

   Call `report` through an MCP client and check `chunks > 0`, `documents > 0` and `indexing.state == "idle"`.

2. Discover attributes with `schema`: check that each entry has `path`, `kind`, `type`, `coverage`, `filterable`, `origin` and `operators`, and that no SQL views or statements appear.

3. Ask `stat` for two attributes: check `distinct`, `top_values`, a distribution shape, `sample` and a working `example` filter.

4. Search with and without a filter:

   - `search("what is invoicing")` returns ranked chunks with content and `returned`.
   - `search("what is invoicing", filters={"topics": {"in": ["Invoicing"]}})` returns only chunks carrying that topic.
   - A filter that excludes everything returns fewer chunks than `top_k`, with no cursor.

5. Page `find` with `limit=2` and a filter: collect `next_cursor` values until `has_more` is false, then confirm every matching chunk appeared exactly once in `stamped_at DESC, chunk_id ASC` order.

6. Reissue the last cursor with a changed filter: the call is rejected with a stale-cursor error.

7. Count with the same filter and compare with the number of chunks from step 5. Then group by an array attribute and check `groups`, `other`, `truncated` and the note that groups can overlap. Pass `limit` (or a returned `cursor`) to page the groups: paged responses carry `returned`, `has_more` and `next_cursor` instead of `other` and `truncated`.

8. Call `vocabulary` with `root`, `depth` and `limit`: check labels, hierarchy, chunk counts, `validation` and `source`. With no scheme configured, check that it reports unavailable while the other tools still work.

9. Confirm the tool list has no `sql`, and that `UV_NO_SYNC=1 uv run duckdb-vectors sql --list` still lists the CLI statements.

## Automated checks

- `make test-wip` while tests carry the `wip` mark.
- Remove every `wip` mark, then `make lint` and `make test`.
- `make build-documentation` because user-facing text changed; check the generated site for the new tool table and the absence of MCP `sql`.

See [contracts/mcp-tools.md](./contracts/mcp-tools.md) for exact arguments and result shapes, and [data-model.md](./data-model.md) for the derived tables.
