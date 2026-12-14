---
description: "Decide in a few minutes whether in-process semantic search fits your use case, and how it compares with the alternatives."
---
# Is it for me?

Is `duckdb-vectors` adapted to your use case? This page gathers the fit decision, the reasons behind the package, and the alternatives, so that you can decide in a few minutes. If the answer is yes, go on with the [five-minute quickstart](quickstart-tutorial).

## When does in-process semantic search fit?

Most agents are specialists, not oracles. The honest requirement is small: semantic search over a modest, mostly-static corpus. Yet the reflex answer is large: stand up a vector database, run it as a service, wire the agent to it over the network. For a few thousand documents, that is a lot of moving parts to own, pay for, and keep alive.

![Two ways to add semantic search to an agent: the usual external vector database with a network round trip, versus a DuckDB file baked into the agent's own container.](media/duckdb-vectors.excalidraw.png)

For the common case, you can skip the external vector database entirely. Index the corpus into a single [DuckDB](https://duckdb.org) file, bake that file into the agent's container image, and answer semantic queries with a local function call in milliseconds. No MCP, no network round trip.

In-process semantic search fits when the corpus is in the thousands of items, mostly static, and travels with a single agent, and when a local function call beating a network round trip matters more than elastic write throughput. It does __not__ replace a managed vector database for large multi-tenant corpora, high-churn write workloads, or sustained high-concurrency serving. Naming the boundary is part of the pitch: the smaller scope is exactly what buys the simplicity.

The mismatch is easiest to see side by side:

| Facet | Separate vector database | `duckdb-vectors` |
| --- | --- | --- |
| Corpus size | millions of vectors, sharded | a few thousand items, in one file |
| Write pattern | high-churn, live updates | read-mostly, re-indexed on build |
| Deployment | a separate service to run | a file baked into the agent image |
| Query path | MCP or network round trip | local call, in-process execution |
| Concurrency | scalable back-end service | scale-out by design |
| You operate | deploy, secure, monitor, pay | `pip install` and `Dockerfile` |

Pick the left column when you genuinely have that scale. For the right column, the left column is machinery you do not need.

## When is a network vector database the better fit?

When the corpus outgrows what an exact scan serves well, far beyond the hundred-thousand-chunk range measured in the performance workbook. Below that, a hosted vector database pays a network round trip on every query, while in-process retrieval answers in about 26 ms at 1,000 chunks and about 105 ms at 100,000, with no hop at all. The sweet spot is thousands to tens of thousands of chunks, integrated directly into the agent. The figures and their method are in [the performance workbook](performance-workbook#when-is-a-network-vector-database-the-better-fit). For where "a few thousand items" actually tops out, see [How does query time grow with the corpus?](performance-workbook#how-does-query-time-grow-with-the-corpus).

## Why?

You are right, trillions of solutions exist for semantic search. So, why bother?

Because we are frugal.

- We won't embrace a fat framework, but limit our code base and dependencies to the strict minimum. We just want to install and import a dedicated PyPI package that does one thing well.
- We won't delegate via the network a search across some thousands of items. A local function call is by far the fastest path to relevant answers. DuckDB is a perfect fit for such in-process use case. See [`src/skill-registry/skill_registry.py`](https://github.com/bernard357/duckdb-vectors/blob/main/src/skill-registry/skill_registry.py).
- We won't use stemming search at all. Semantic search for sentences and exact matches for keywords cover our needs.
- We won't externalize a read-only vector database or knowledge store for some thousands of items. This should be baked into the file system of the agent itself. DuckDB just needs a single database file, this is just what we need.
- We won't introduce separate baking for the code and for data, since modern agents rely on Docker images anyway. See [`fixtures/docker-template/Dockerfile`](https://github.com/bernard357/duckdb-vectors/blob/main/fixtures/docker-template/Dockerfile).
- We won't invest on non-differentiating features. Trusted harnessing will come from [boring technologies](https://mcfunley.com/choose-boring-technology).

We did our homework, as reflected in the [alternatives](#alternatives). It appears, in the end, that no python package was available to cover our frugal needs.

## Alternatives

`duckdb-vectors` is not the only way to put vectors in DuckDB, and DuckDB is not the only embedded store. The projects below overlap with it; each is a reasonable choice if its shape fits your need better than ours. Our goal is narrow on purpose: a small, framework-agnostic, read-mostly utility that bakes an index into a container image and answers in tens of milliseconds, with pluggable embedding and chunking and an S3-Vectors-flavored surface. Where a project pulls in a framework, a service, or a broader scope, we point you to it rather than compete with it.

### DuckDB VSS

DuckDB VSS is an option at very large scale, not a rival. The [VSS extension](https://duckdb.org/docs/stable/core_extensions/vss) adds an HNSW index over `ARRAY` columns inside DuckDB, and full-text search comes from the separate [FTS extension](https://duckdb.org/docs/stable/core_extensions/full_text_search). `duckdb-vectors` stores embeddings in the same fixed-size `FLOAT[dim]` array column, so its schema is HNSW-ready, and the data model is compatible with VSS and has been tested with it. Loading VSS for a corpus that outgrows exact scans is therefore a possible future option that needs no data-model change. It is not the default because it does not perform better at small scale: at 1,000 chunks with the earlier 384-dim default, HNSW answered in ~29.6 ms against ~30.1 ms for the exact scan, with 0.96 mean and 0.80 worst-case recall, so ~2% faster within noise for 4% lower mean recall ([why brute force](duckdb-vectors-primitive#why-brute-force-not-an-ann-index)). Persisting an HNSW index to a file still needs DuckDB's experimental persistence flag.

### Other embedded engines

#### sqlite-vec

[sqlite-vec](https://github.com/asg017/sqlite-vec) is a pre-v1 SQLite extension for vector search that runs wherever SQLite runs; keyword search is left to [SQLite FTS5](https://sqlite.org/fts5.html). Both projects are embedded, serverless and single-file: the index is a file the agent carries, not a service it calls. Pick sqlite-vec when your application already uses SQLite, you want the smallest possible extension, and you accept assembling chunking, embeddings and hybrid ranking yourself. Pick `duckdb-vectors` when you want that pipeline included (chunking, pluggable embedders, exact-token BM25 fused with the vector ranking through Reciprocal Rank Fusion, and an MCP server), with DuckDB's analytical engine keeping the scan fast as the corpus grows: ~26 ms p50 at 1,000 chunks and ~105 ms at 100,000 ([query time](performance-workbook#how-fast-is-a-query)).

#### Chroma

[Chroma](https://www.trychroma.com/) is an embedded-first vector store with a Python client, collections and metadata filtering; it can also run as a server. Pick it for a collection-oriented API, rich metadata filters, an optional server mode and a broad ecosystem of examples. Pick `duckdb-vectors` when you want one DuckDB file you can copy or bake into the container image without running a server, with lexical and vector ranking fused by default; the index stays small at about 2.4 KB per chunk, so 100,000 chunks take ~235 MB ([index size](performance-workbook#how-big-is-the-index-file)).

#### LanceDB

[LanceDB](https://lancedb.com/) is an embedded vector database built on the Lance columnar format, designed for disk-based and large multimodal datasets, with Python, TypeScript and Rust clients. Pick it when your corpus is large, lives on object storage, or holds multimodal data, and you want columnar scans and dataset versioning. Pick `duckdb-vectors` when your corpus is thousands to tens of thousands of chunks that travel with a single agent, you want SQL-accessible metadata, and you want hybrid ranking plus an MCP server in a file small enough to bake into the image: ~4.8 MB for 1,000 chunks and ~235 MB for 100,000 ([index size](performance-workbook#how-big-is-the-index-file)).

#### FAISS

[FAISS](https://github.com/facebookresearch/faiss) is a library of approximate nearest-neighbour indexes (flat, IVF, HNSW, product quantization) over dense vectors; it stores no text, metadata or lexical index. Pick it when you need the fastest ANN search over millions of vectors and you own the storage, metadata and text layers around it. Pick `duckdb-vectors` when you want the whole retrieval unit in one file: text, metadata, embeddings, a BM25 index and fused ranking. Exact search is already fast at the scale it targets, from ~26 ms at 1,000 chunks to ~105 ms at 100,000 ([query time](performance-workbook#how-does-query-time-grow-with-the-corpus)), so the index machinery buys little until you are far beyond that.

### DuckDB-native packages

- [llama-index-vector-stores-duckdb](https://pypi.org/project/llama-index-vector-stores-duckdb/)
  — the official LlamaIndex integration that stores embeddings in DuckDB. Pick it if you already build on LlamaIndex and want its data model, retrievers and query engines; we stay framework-agnostic, with no `Node`/`Document` types to adopt and no framework runtime to carry into the container.
- [microrag](https://pypi.org/project/microrag/)
  — the closest neighbour: a universal RAG library with ONNX-backed embeddings and DuckDB storage. Pick it for an end-to-end RAG library; we deliberately stop at retrieval (store, index, search) and leave generation, prompting and LLM orchestration to the harness, so the component composes into any framework.
- [raghilda](https://posit-dev.github.io/raghilda/)
  — a DuckDB-backed RAG store from Posit that can run fully in memory and search with BM25 when no embedding model is configured. Pleasant for quick local experiments; our focus is the frozen, read-only, image-baked serving path and an S3-Vectors-flavored API rather than an in-memory exploration store.

## Next steps

- [Try it in 5 minutes](quickstart-tutorial): see it work on three pages.
- [Core concepts](concepts-workbook): the vocabulary used across the site.
- [User guide](duckdb-vectors-guide): the full path from content to agent.
- [Frequent questions](duckdb-workbook): how hybrid search and the schema work.
- [MCP reference](mcp-reference): serve the index to an agent.
