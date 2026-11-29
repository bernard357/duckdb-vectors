---
description: "Every duckdb-vectors setting, its environment variable, its default and the precedence rule."
---
# Configuration reference

Every setting of `duckdb-vectors` is read in `src/duckdb_vectors/config.py`, and this page is the only place that lists them. The CLI, the Python library and the MCP server resolve them in the same way.

## Settings

Each setting resolves with the precedence explicit argument > `DUCKDB_VECTORS_*` environment variable > default, so the same configuration works from code or from the environment — handy in a container:

| Setting | Argument | Environment variable | Default |
| --- | --- | --- | --- |
| Database path | `db_path` | `DUCKDB_VECTORS_DB_PATH` | `vectors.duckdb` |
| Embedding backend | `backend` | `DUCKDB_VECTORS_BACKEND` | `fastembed:minishlab/potion-multilingual-128M` |
| Lock wait (seconds) | `lock_timeout` | `DUCKDB_VECTORS_LOCK_TIMEOUT` | `10` |
| Tags to embed with each chunk | `tag_fields` | `DUCKDB_VECTORS_TAG_FIELDS` | none (off) |
| Match tags in keyword search | `tag_bm25` | `DUCKDB_VECTORS_TAG_BM25` | `false` |
| Results returned per search | `top_k` | `DUCKDB_VECTORS_TOP_K` | `20` |
| Ranking SQL of the vector signal | `vector_sql` | `DUCKDB_VECTORS_VECTOR_SQL` | none (built-in) |
| Ranking SQL of the text signal | `text_sql` | `DUCKDB_VECTORS_TEXT_SQL` | none (built-in) |

`top_k` is the number of results a search returns. It is 20 for the SDK, the CLI and the MCP `search` tool, and any call can pass its own value. A client that pays prompt tokens for every returned chunk, such as an agent harness, may lower it per call. `tag_fields` and `tag_bm25` control [tagged retrieval](tags-reference): `tag_fields` is an ordered list of `label: $.path` pairs read from each document's frontmatter, and `tag_bm25` also matches those tags in keyword search.

Several processes can share one database file, for example one MCP server per editor window. DuckDB lets one process hold the file at a time, so the store connects lazily, on first use, and when another process holds the file it retries for up to `lock_timeout` seconds before raising `DatabaseLockedError`. Each search holds the file only for the call, and re-indexing an unchanged folder holds it for a moment, so in practice sessions wait milliseconds rather than fail.

`vector_sql` and `text_sql` replace the built-in ranking `SELECT` of each signal; the [ranking SQL reference](ranking-sql-reference) explains them.

## See also

- [Python API reference](python-api-reference): the `VectorStore` arguments.
- [Embedders reference](embedders-reference): the values of `backend`.
- [Tags reference](tags-reference): the values of `tag_fields`.
