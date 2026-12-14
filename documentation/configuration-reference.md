---
description: "Every duckdb-vectors setting, its environment variable, its default and the precedence rule."
---
# Configuration

Every setting of `duckdb-vectors` is read in `src/duckdb_vectors/config.py`, and this page is the only place that lists them. The CLI, the Python library and the MCP server resolve them in the same way. The [manifest](manifest-reference) is the file that holds them for one knowledge base.

## Settings

Each setting resolves with the precedence flag or explicit argument > `DUCKDB_VECTORS_*` environment variable > manifest > default. Containers and CI inject variables to override a manifest baked into an image or committed with the pages. The same configuration works from code, from the environment or from a file. `duckdb-vectors config` shows the origin of each value.

| Setting | Argument | Environment variable | Manifest key | Default |
| --- | --- | --- | --- | --- |
| Manifest | `manifest` | `DUCKDB_VECTORS_MANIFEST` | none | none (walk up from the current folder, for the CLI only) |
| Pages folder | none | `DUCKDB_VECTORS_PAGES` | `pages` | `.` |
| Work folder | none | `DUCKDB_VECTORS_WORK` | `work` | `.duckdb-vectors` |
| Database path | `db_path` | `DUCKDB_VECTORS_DATABASE` | `database` | `vectors.duckdb` |
| Embeddings model | `embeddings` (`backend` too) | `DUCKDB_VECTORS_EMBEDDINGS` | `embeddings.model` | `local:minishlab/potion-multilingual-128M` |
| Model folder | none | `DUCKDB_VECTORS_MODELS_FOLDER` | `embeddings.models_folder` | none (the cache of each library) |
| Offline mode | none | `DUCKDB_VECTORS_OFFLINE` | `embeddings.offline` | `false` |
| Generation model | none | `DUCKDB_VECTORS_ANNOTATION_MODEL` | `annotation.model` | none |
| Lock wait (seconds) | `lock_timeout` | `DUCKDB_VECTORS_LOCK_TIMEOUT` | none | `10` |
| Fields embedded before each chunk | `prefix_fields` | `DUCKDB_VECTORS_PREFIX_FIELDS` | `prefix.fields` | none (off) |
| Fields embedded after each chunk | `suffix_fields` | `DUCKDB_VECTORS_SUFFIX_FIELDS` | `suffix.fields` | none (off) |
| Match projected fields in keyword search | `bm25` | `DUCKDB_VECTORS_BM25` | `bm25` | `false` |
| Drop the running headers and footers of PDF pages | none | `DUCKDB_VECTORS_DROP_REPEATED_LINES` | `chunking.drop_repeated_lines` | `true` |
| SKOS concept scheme | `skos_scheme` | `DUCKDB_VECTORS_SKOS_SCHEME` | `skos.scheme` | none (off) |
| Results returned per search | `top_k` | `DUCKDB_VECTORS_TOP_K` | `top_k` | `20` |
| Default byte cap of `get` | `get_max_bytes` | `DUCKDB_VECTORS_GET_MAX_BYTES` | `get_max_bytes` | `65536` |
| Hard byte cap of `get` | `get_hard_max_bytes` | `DUCKDB_VECTORS_GET_HARD_MAX_BYTES` | `get_hard_max_bytes` | `1048576` |
| Ranking SQL of the vector signal | `vector_sql` | `DUCKDB_VECTORS_VECTOR_SQL` | none | none (built-in) |
| Ranking SQL of the text signal | `text_sql` | `DUCKDB_VECTORS_TEXT_SQL` | none | none (built-in) |

`Settings()` without a manifest has no filesystem side effect. The library and the MCP server accept a manifest but never search for one implicitly.

### Deprecated aliases

`DUCKDB_VECTORS_DB_PATH` is an alias of `DUCKDB_VECTORS_DATABASE`, and `DUCKDB_VECTORS_BACKEND` of `DUCKDB_VECTORS_EMBEDDINGS`. The flags `--db` and `--backend` are aliases of `--database` and `--embeddings`, and the prefixes `fastembed:` and `hf:` are aliases of `local:` and `huggingface:`. They stay one release.

`get_max_bytes` caps how much text `get` returns when the caller does not pass `--max-bytes` (64 KiB is about 16k tokens of English text), and `get_hard_max_bytes` is the ceiling any request is clamped to (1 MiB), so a client cannot pull an unbounded document into an agent context. Truncation is always reported, never silent. `top_k` is the number of results a search returns. It is 20 for the SDK, the CLI and the MCP `search` tool, and any call can pass its own value. A client that pays prompt tokens for every returned chunk, such as an agent harness, may lower it per call. `prefix_fields`, `suffix_fields` and `bm25` control [tagged retrieval](tags-reference): each field list is an ordered list of `label: $.path` pairs read from each chunk's metadata, embedded before or after the chunk text, and `bm25` also matches those values in keyword search. The environment variables take a `;`-separated list. `tag_fields`, `tag_bm25`, `DUCKDB_VECTORS_TAG_FIELDS` and `DUCKDB_VECTORS_TAG_BM25` were removed without an alias.

Several processes can share one database file, for example one MCP server per editor window. DuckDB lets one process hold the file at a time, so the store connects lazily, on first use, and when another process holds the file it retries for up to `lock_timeout` seconds before raising `DatabaseLockedError`. On Windows, DuckDB reports a held file in the words and language of the system, so the store waits on any refusal to open a file that exists; the error quotes what DuckDB said, so a permission problem still shows through. Each search holds the file only for the call, and re-indexing an unchanged folder holds it for a moment, so in practice sessions wait milliseconds rather than fail.

The model folder and the offline mode apply to the `local:` and `huggingface:` embedders. The folder is a Hugging Face hub cache that both read, filled by [`fetch-models`](cli-reference#fetch-models) on a connected machine; a relative path in a manifest resolves against the manifest. In offline mode no model is downloaded: a model absent from the folder stops the command at once with exit status 1 and a message that names the model and the folder. The evaluation commands, which build no settings, read the two environment variables.

`vector_sql` and `text_sql` replace the built-in ranking `SELECT` of each signal; the [ranking SQL reference](ranking-sql-reference) explains them.

## See also

- [Python API reference](python-api-reference): the `VectorStore` arguments.
- [Manifest reference](manifest-reference): the file that holds these settings.
- [Embedders reference](embedders-reference): the values of `embeddings`.
- [Tags reference](tags-reference): the values of `prefix_fields` and `suffix_fields`.
