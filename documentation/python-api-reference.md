---
description: "The VectorStore methods and index_folder, with every other package export named and delegated or marked internal."
---
# Python API

The package exports 23 names. `VectorStore`, the S3-Vectors-flavored write and read methods, and `index_folder`, which fills a store from a folder, are described here; the chunker and embedder registries are described in the [chunkers](chunkers-reference) and [embedders](embedders-reference) references. Both run in-process, with no server.

## The VectorStore methods

The Python library (SDK) exposes the S3-Vectors-flavored write and read methods. Import `VectorStore` and drive it in-process:

```python
from duckdb_vectors import VectorStore

store = VectorStore(db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M")

# Chunk-first convenience: upsert raw texts.
store.add_texts(
    ids=["doc:0", "doc:1"],
    texts=["an in-process analytical database", "vectors capture similarity"],
    metadatas=[{"kind": "intro"}, {"kind": "intro"}],
    locator="memory://doc.md",
)

# Hybrid search (vector + exact-token BM25, fused with RRF).
for hit in store.query("embedded database", top_k=3):
    print(hit.score, hit.fragment, hit.chunk.chunk_id, hit.chunk.text)

# Pure vector search with a precomputed embedding.
vector = store.embedder.embed(["embedded database"])[0]
hits = store.query_vectors(vector, top_k=3)

# Read-side helpers.
store.get_vectors(["doc:0"])
store.list_vectors(limit=10)
store.count()

# Write-side helpers.
store.delete_vectors(["doc:1"])
store.close()
```

`hit.fragment` is the readable `document-slug#N` alias of a hit: `locator_slugs()` maps each locator to its slug, and `chunks_of_locator(locator)` reads one document back in fragment order.

For metadata scoping and age decay through an injected `SELECT`, see the [ranking SQL reference](ranking-sql-reference).

Several threads can search with one store, as [Run in production](production-workbook#can-i-use-it-from-several-threads) shows.

## The VectorStore arguments

`VectorStore` accepts these arguments:

- `db_path` — the DuckDB file (default `vectors.duckdb`).
- `backend` — the embedding backend spec, e.g. `local:<model>` or `bedrock:titan` (default `local:minishlab/potion-multilingual-128M`).
- `embedder` — pass a ready `Embedder` instance to bypass backend resolution.
- `settings` — pass a fully-built `Settings` object instead of the individual arguments.

The settings table, with the environment variables and defaults, is in the [configuration reference](configuration-reference).

## Index a folder and add texts

`index_folder(store, folder, chunker=None, recursive=True)` chunks every file that the chunker handles under `folder`, sub-folders included, and writes the chunks to `store`. It returns an `IndexReport` with the counts `files`, `chunks`, `embedded`, `reused`, `written` and `pruned`, the per-reason `skipped` counts, and `skipped_files`, the `SkippedFile(path, size, reason)` entries the walk refused. Only the chunks whose etag is new or changed are embedded, unchanged chunks reuse their stored vector, and the chunks of files that disappeared are pruned. With no `chunker`, the composite chunker dispatches each file by MIME type; an explicit chunker instance wins. A folder that is missing raises `FileNotFoundError`, a path that is not a folder raises `NotADirectoryError`, and a folder that cannot be listed raises another `OSError`, such as `PermissionError`. In the three cases the index is unchanged. A run that would remove every file raises [`EmptyFolderError`](#errors).

A file that cannot be read or parsed, or a sub-folder that cannot be listed, keeps its stored chunks until a later run reads it or finds it deleted. The report counts it under `skipped["unreadable"]` and names it in `skipped_files`, where the path `.` is the indexed folder itself.

To add content from code instead of a folder, for example skills registered as they arrive, call `add_texts` (or `put_vectors` with `Chunk` objects) as often as you like, then close the store:

```python
store = VectorStore(db_path="vectors.duckdb")
store.add_texts(ids=["skill-a"], texts=["Rotate the access keys"], metadatas=[{"kind": "skill"}], locator="memory://skills.md")
store.add_texts(ids=["skill-b"], texts=["Tag a release with CalVer"], metadatas=[{"kind": "skill"}], locator="memory://skills.md")
store.close()
```

Keyword search needs a full-text index that DuckDB does not update row by row. Writes and deletes mark that index stale in the database file, and it is rebuilt once: when the store closes, or on the first keyword search that finds it stale, in this process or any other sharing the file. Many small writes therefore cost one rebuild, about 0.09 s for 50,000 chunks. Close the store when you are done writing, so readers find a fresh index; a writer that exits without closing loses nothing, because the next search sees the stale marker and rebuilds.

## Query

Query with a natural-language string. Search is hybrid by default: semantic
similarity plus exact-token BM25, fused with Reciprocal Rank Fusion.

```python
store = VectorStore(db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M")
for hit in store.query("how do retries work?", top_k=5):
    print(f"{hit.score:.4f}  {hit.chunk.locator}  {hit.chunk.title}")
```

`filter` keeps the chunks whose metadata has these values, and `format_context` lays the hits out for a prompt, with citation markers:

```python
from duckdb_vectors import format_context

print(format_context(store.query("refund window", filter={"kind": "faq"})))
```

## Metadata types

Metadata is stored as JSON, so frontmatter values are normalized on the way in. An unquoted YAML date such as `started: 2026-05-30` is stored as the ISO 8601 text `2026-05-30`, and a datetime as `2026-05-30T10:00:00`. Any other value that JSON cannot hold, such as a set, is stored as its `str()`. Mapping keys become strings. Pages that already use plain strings, numbers, booleans or lists are unchanged. ISO text sorts correctly and works in a filter:

```python
hits = store.query("decommissioning", filter={"started": "2026-05-30"})
```

## Errors

- `EmbeddingMismatchError`, a `ValueError`: the configured model is not the one that built the database. `query`, `add_texts` and `put_vectors` raise it, since vectors of two models are not comparable. `index_folder` accepts another model of the same number of dimensions and embeds every document again, those added with `add_texts` included.
- `EmptyFolderError`, a `RuntimeError`: `index_folder` found nothing to index, and the database holds files. The index is unchanged; pass `allow_empty=True` to empty it.
- `ReadOnlyDatabaseError`, a `PermissionError`: a write was asked for on a file that the process may not write. Such a file, for example an index baked into an image, is opened read-only: searches and reads work, and `store.read_only` is true. A search raises it too when the keyword index is out of date, because it cannot be rebuilt; close the store after the last write, before you ship the file.

## The package exports

`__all__` names every public export. This page describes `VectorStore` and `index_folder`; the table says where each other name is documented, or that it is internal.

| Export | Documented in |
| --- | --- |
| `Chunk` | [Chunkers reference](chunkers-reference) |
| `Chunker` | [Chunkers reference](chunkers-reference) |
| `CompositeChunker` | [Chunkers reference](chunkers-reference) |
| `DatabaseLockedError` | [Configuration reference](configuration-reference), under the lock timeout |
| `Embedder` | [Embedders reference](embedders-reference) |
| `EmbeddingMismatchError` | this page, under [errors](#errors) |
| `EmptyFolderError` | this page, under [errors](#errors) |
| `IndexReport` | this page, returned by `index_folder` |
| `MarkdownChunker` | [Chunkers reference](chunkers-reference) |
| `PdfChunker` | [Chunkers reference](chunkers-reference) |
| `ReadOnlyDatabaseError` | this page, under [errors](#errors) |
| `SearchResult` | this page, a hit of `query` |
| `Settings` | [Configuration reference](configuration-reference) |
| `SkippedFile` | this page, one file or sub-folder the walk refused |
| `TextChunker` | [Chunkers reference](chunkers-reference) |
| `VectorStore` | this page |
| `build_server` | [MCP reference](mcp-reference) |
| `compute_etag` | internal |
| `format_context` | [MCP reference](mcp-reference), the `context` format of `search` |
| `index_folder` | this page |
| `register_chunker` | [Chunkers reference](chunkers-reference) |
| `register_embedder` | [Embedders reference](embedders-reference) |
| `resolve_chunker` | [Chunkers reference](chunkers-reference) |
| `resolve_embedder` | [Embedders reference](embedders-reference) |

## See also

- [CLI reference](cli-reference): the same operations from the shell.
- [MCP reference](mcp-reference): the same store and indexer behind agent tools.
- [Ranking SQL reference](ranking-sql-reference): scope and decay with your own `SELECT`.
