---
description: "The duckdb-vectors command: its verbs and their options."
---
# CLI reference

The `duckdb-vectors` command indexes a folder, reports on a database, searches it, measures tags and serves it over MCP. Run `duckdb-vectors --help` to list the verbs, `duckdb-vectors <verb> --help` for the options of one verb, and `duckdb-vectors --version` for the tag-derived package version.

## Overview

The CLI has five verbs and honors the same configuration (constructor argument > `DUCKDB_VECTORS_*` env > default):

```shell
$ duckdb-vectors index ./docs --backend fastembed:minishlab/potion-multilingual-128M      # index a folder
$ duckdb-vectors report                             # stats on the database (JSON)
$ duckdb-vectors search "how do retries work?" --top-k 5
```

Common options: `--db` (file path), `--backend` (embedder spec), `--top-k`,
`--recursive` (on `index`), and `--output` (`json` by default, or `yaml`).

Every verb emits structured output: JSON, or YAML with `--output yaml`.

## Verbs

### index

`duckdb-vectors index FOLDER` chunks every file of a folder, embeds the chunks and writes them to the database. It embeds only what changed since the last run.

| Option | Meaning |
| --- | --- |
| `--db` | DuckDB file path. |
| `--backend` | Embedding backend spec. |
| `--recursive` | Recurse into sub-folders. |
| `--tag-field` | Tag to embed with each chunk, as `label: $.path`, read from the front matter or the sidematter file. Repeat for several tags. |
| `--tag-bm25` / `--no-tag-bm25` | Also match the tags in keyword search. Default: `DUCKDB_VECTORS_TAG_BM25`. |
| `--output` | `json` (default) or `yaml`. |

### report

`duckdb-vectors report` prints the file path, the backend, the embedding dimensions, the chunk count and the indexed sources.

| Option | Meaning |
| --- | --- |
| `--db` | DuckDB file path. |
| `--backend` | Embedding backend spec. |
| `--output` | `json` (default) or `yaml`. |

### search

`duckdb-vectors search QUERY` runs the hybrid search and prints the ranked hits.

| Option | Meaning |
| --- | --- |
| `--db` | DuckDB file path. |
| `--backend` | Embedding backend spec. |
| `--top-k` | Number of results. Default: 20. |
| `--output` | `json` (default) or `yaml`. |

### tags

`duckdb-vectors tags` measures which front matter tags help search and which only add noise. For each tag it reports the coverage, the cardinality, the entropy, the documents per value and the embedding separation, with an effective or decorative verdict. With `--queries`, the verdict also checks that queries use the values of the tag. Tags come from `--tag-field` or `DUCKDB_VECTORS_TAG_FIELDS`.

| Option | Meaning |
| --- | --- |
| `--db` | DuckDB file path. |
| `--backend` | Embedding backend spec. |
| `--tag-field` | Tag to embed with each chunk, as `label: $.path`. Repeat for several tags. |
| `--queries` | File of sample queries, one per line, to check against the tag values. |
| `--output` | `json` (default) or `yaml`. |

### mcp

`duckdb-vectors mcp` serves retrieval as an MCP server over stdio; see the [MCP reference](mcp-reference). With `--index FOLDER`, the server indexes that folder into `--db` before serving, so a client can launch a self-contained server with no separate indexing step. Indexing is incremental: an unchanged folder is re-chunked, but nothing is re-embedded or rewritten, and the database file is locked only for the brief lookup and writes.

| Option | Meaning |
| --- | --- |
| `--db` | DuckDB file path. |
| `--backend` | Embedding backend spec. |
| `--index` | Folder to index into the database before serving. |
| `--recursive` | Recurse into sub-folders when indexing. |

## See also

- [Configuration reference](configuration-reference): the `DUCKDB_VECTORS_*` variables that every verb honors.
- [Python API reference](python-api-reference): the same operations from code.
