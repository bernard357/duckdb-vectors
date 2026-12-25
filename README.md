# duckdb-vectors

__A frugal, embeddable semantic-search building block for agentic systems — hybrid vector + exact-token search over a local DuckDB file, no external vector database.__

[![Python](https://img.shields.io/pypi/pyversions/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![PyPI](https://img.shields.io/pypi/v/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![Downloads](https://img.shields.io/pypi/dm/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![Docs](https://img.shields.io/badge/docs-bernard357.github.io-blue)](https://bernard357.github.io/duckdb-vectors/)
[![Tests](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml/badge.svg)](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml)
[![MCP](https://img.shields.io/badge/MCP-stdio-blue)](https://bernard357.github.io/duckdb-vectors/coding-agents-guide)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

🌐 __[Browse the documentation site](https://bernard357.github.io/duckdb-vectors/)__ — a searchable guide to every use case, harness, and deployment.

`duckdb-vectors` is a python package that facilitates the implementation of small-scale semantic search into any kind of agentic system, in 3 steps:

1. chunk items and store their embeddings in a DuckDB database
2. bake the database into the container that packages your agent
3. search semantically using vector distances and BM25 in tens of milliseconds

![Two ways to add semantic search to an agent: the usual external vector database with a network round trip, versus a DuckDB file baked into the agent's own container.](https://raw.githubusercontent.com/bernard357/duckdb-vectors/main/documentation/media/duckdb-vectors.excalidraw.png)

## Install

```shell
$ pip install duckdb-vectors
```

## Quick start

Index a folder of Markdown, PDF, HTML or office files, sub-folders included, into one DuckDB file, then search it:

```shell
$ duckdb-vectors index ./docs            # index a folder
$ duckdb-vectors status                  # report on database content
$ duckdb-vectors search "my question"    # hybrid search
$ duckdb-vectors mcp                     # serve retrieval as an MCP stdio server
```

`dv` is a short alias for the same command: `dv search "my question"` does what `duckdb-vectors search "my question"` does.

```python
from duckdb_vectors import VectorStore

store = VectorStore()
for hit in store.query("my question", top_k=3):
    print(hit.score, hit.chunk.locator, hit.chunk.text)
```

## Read the documentation

- __Try it.__ Get a cited answer in your coding agent in five minutes, [with Python](https://bernard357.github.io/duckdb-vectors/quickstart-tutorial) or [on Windows, offline](https://bernard357.github.io/duckdb-vectors/windows-offline-tutorial).
- __Decide.__ [Is it for me?](https://bernard357.github.io/duckdb-vectors/fit-workbook), [how it compares](https://bernard357.github.io/duckdb-vectors/comparison-workbook), the [design decisions](https://bernard357.github.io/duckdb-vectors/design-decisions-workbook) with their evidence, and what to know to [run in production](https://bernard357.github.io/duckdb-vectors/production-workbook).
- __Connect.__ Plug it into a [coding agent](https://bernard357.github.io/duckdb-vectors/coding-agents-guide), or into a [framework or a container](https://bernard357.github.io/duckdb-vectors/connect-guide). To search in a web page or a desktop application, with no Python, use the [TypeScript SDK](https://bernard357.github.io/duckdb-vectors/typescript-sdk-guide).
- __Manage knowledge.__ [Build a knowledge base](https://bernard357.github.io/duckdb-vectors/build-knowledge-base-procedure), [inspect it](https://bernard357.github.io/duckdb-vectors/inspect-knowledge-base-procedure), and [fix wrong passages](https://bernard357.github.io/duckdb-vectors/troubleshoot-retrieval-procedure).

## Related projects

`duckdb-vectors` is not DuckDB's [`vss` extension](https://duckdb.org/docs/stable/core_extensions/vss): `vss` adds an HNSW index to DuckDB, while `duckdb-vectors` is a complete retrieval pipeline (chunking, embeddings, hybrid BM25 and vector search, MCP server) that uses DuckDB as its store.

- [QMD](https://github.com/tobi/qmd) — a local search over Markdown, with an MCP server and a local reranker.
- [sqlite-vec](https://github.com/asg017/sqlite-vec) — vector search in SQLite, for agents already built on SQLite.
- [LanceDB](https://lancedb.com/) — an embedded vector database on the Lance columnar format.
- [Chroma](https://www.trychroma.com/) — an embedded-first vector store with a Python client.
- [FAISS](https://github.com/facebookresearch/faiss) — a vector index library rather than a database.
- [DuckDB VSS](https://duckdb.org/docs/stable/core_extensions/vss) — the HNSW index extension for DuckDB.

[How it compares](https://bernard357.github.io/duckdb-vectors/comparison-workbook) sets them side by side, and names when each one fits.

## Contributing

Contributions are welcome. Adding an embedding backend or a chunker is a great first pull request. See [CONTRIBUTING.md](https://github.com/bernard357/duckdb-vectors/blob/main/CONTRIBUTING.md) for the development setup, project principles, and pull-request guidelines.

## License

MIT.

<!-- mcp-name: io.github.bernard357/duckdb-vectors -->
