---
description: "Compare duckdb-vectors with DuckDB VSS, sqlite-vec, Chroma, LanceDB and FAISS for embedded search in agents."
---
# Embedded search alternatives

An agent that needs retrieval over its own documents has several embedded options, and none of them needs a vector database service. This page compares the five closest neighbours on the same four questions: what the engine is, where it overlaps with `duckdb-vectors`, when to pick it, and when to pick `duckdb-vectors` instead. Every claim about a neighbour links to that project's own documentation; every `duckdb-vectors` figure comes from the [performance workbook](performance-workbook) or the [architecture page](duckdb-vectors-primitive), measured on a MacBook Pro M1 (2021) with the default embedding model.

## DuckDB VSS

__What it is.__ The [VSS extension](https://duckdb.org/docs/stable/core_extensions/vss) adds an HNSW index over `ARRAY` columns inside DuckDB; full-text search comes from the separate [FTS extension](https://duckdb.org/docs/stable/core_extensions/full_text_search).

__Overlap with duckdb-vectors.__ Both keep vectors in DuckDB and answer top-k queries in SQL. `duckdb-vectors` uses the same fixed-size `FLOAT[dim]` array column, so its schema is HNSW-ready.

__Pick VSS when.__ You already query DuckDB in SQL and want an approximate index inside it, you have outgrown exact scans, and you accept that persisting the index still needs DuckDB's experimental persistence flag.

__Pick duckdb-vectors when.__ You want hybrid retrieval rather than an index alone. Measured over 1,000 chunks at the earlier 384-dim default, HNSW answered in ~29.6 ms against ~30.1 ms for the exact scan, with 0.96 mean and 0.80 worst-case recall: ~2% faster, within noise, for 4% lower mean recall ([why brute force](duckdb-vectors-primitive#why-brute-force-not-an-ann-index)). The exact default answers in ~26 ms p50 at 1,000 chunks and ~105 ms at 100,000 chunks, with BM25 fused in ([query time](performance-workbook#how-fast-is-a-query)).

## sqlite-vec

__What it is.__ [sqlite-vec](https://github.com/asg017/sqlite-vec) is a SQLite extension for vector search that runs wherever SQLite runs; it is pre-v1. Keyword search is a separate concern, handled by [SQLite FTS5](https://sqlite.org/fts5.html).

__Overlap with duckdb-vectors.__ Both are embedded, serverless and single-file: the index is a file the agent carries, not a service it calls.

__Pick sqlite-vec when.__ Your application already uses SQLite, you want the smallest possible extension, and you are comfortable assembling chunking, embeddings and hybrid ranking yourself.

__Pick duckdb-vectors when.__ You want the retrieval pipeline included: chunking, pluggable embedders, exact-token BM25 fused with the vector ranking through Reciprocal Rank Fusion, and an MCP server. DuckDB's analytical engine also keeps the scan fast as the corpus grows: ~26 ms p50 at 1,000 chunks, ~105 ms at 100,000 ([query time](performance-workbook#how-fast-is-a-query)).

## Chroma

__What it is.__ [Chroma](https://www.trychroma.com/) is an embedded-first vector store with a Python client, collections and metadata filtering; it can also run as a server.

__Overlap with duckdb-vectors.__ Both give an agent a local index without a managed service, and both are Python-friendly.

__Pick Chroma when.__ You want a collection-oriented API, rich metadata filters, an optional server mode and a broad ecosystem of examples.

__Pick duckdb-vectors when.__ You want one DuckDB file you can copy or bake into the container image without running a server, and you want lexical and vector ranking fused by default. The index stays small, about 2.4 KB per chunk, so 100,000 chunks take ~235 MB ([index size](performance-workbook#how-big-is-the-index-file)).

## LanceDB

__What it is.__ [LanceDB](https://lancedb.com/) is an embedded vector database built on the Lance columnar format, designed for disk-based and large multimodal datasets, with Python, TypeScript and Rust clients.

__Overlap with duckdb-vectors.__ Both are embedded libraries with no separate service to operate.

__Pick LanceDB when.__ Your corpus is large, lives on object storage, or holds multimodal data, and you want columnar scans and dataset versioning.

__Pick duckdb-vectors when.__ Your corpus is thousands to tens of thousands of chunks that travel with a single agent, you want SQL-accessible metadata, and you want hybrid ranking plus an MCP server in a file small enough to bake into the image: ~4.8 MB for 1,000 chunks and ~235 MB for 100,000 ([index size](performance-workbook#how-big-is-the-index-file)).

## FAISS

__What it is.__ [FAISS](https://github.com/facebookresearch/faiss) is a library of approximate nearest-neighbour indexes (flat, IVF, HNSW, product quantization) over dense vectors; it stores no text, metadata or lexical index.

__Overlap with duckdb-vectors.__ Both answer vector similarity queries locally, in process.

__Pick FAISS when.__ You need the fastest ANN search over millions of vectors and you own the storage, metadata and text layers around it.

__Pick duckdb-vectors when.__ You want the whole retrieval unit in one file: text, metadata, embeddings, a BM25 index and fused ranking. Exact search is already fast at the scale it targets, from ~26 ms at 1,000 chunks to ~105 ms at 100,000 ([query time](performance-workbook#how-does-query-time-grow-with-the-corpus)), so the index machinery buys little until you are far beyond that.

## Next steps

- [Is it for me?](fit-workbook): the boundary of the use case, and the DuckDB-specific alternatives.
- [Performance workbook](performance-workbook): every measured figure, with its method.
- [Frequent questions](duckdb-workbook): how hybrid search and the schema work.
- [MCP reference](mcp-reference): serve the index to an agent.
