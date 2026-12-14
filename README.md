# duckdb-vectors

__A frugal, embeddable semantic-search building block for agentic systems — hybrid vector + exact-token search over a local DuckDB file, no external vector database.__

[![Python](https://img.shields.io/pypi/pyversions/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![PyPI](https://img.shields.io/pypi/v/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![Downloads](https://img.shields.io/pypi/dm/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![Docs](https://img.shields.io/badge/docs-bernard357.github.io-blue)](https://bernard357.github.io/duckdb-vectors/)
[![Tests](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml/badge.svg)](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml)
[![MCP](https://img.shields.io/badge/MCP-stdio-blue)](https://bernard357.github.io/duckdb-vectors/docker-agent-guide)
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

Index a folder of Markdown and PDF files into one DuckDB file, then search it:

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
    print(hit.score, hit.chunk.source, hit.chunk.text)
```

## Read the documentation

- [Try it in 5 minutes](https://bernard357.github.io/duckdb-vectors/quickstart-tutorial): a tutorial that builds its own tiny corpus.
- [Is it for me?](https://bernard357.github.io/duckdb-vectors/fit-workbook): when it fits, why, and the alternatives.
- [Core concepts](https://bernard357.github.io/duckdb-vectors/concepts-workbook): chunks, embeddings, hybrid search and a glossary.
- [User guide](https://bernard357.github.io/duckdb-vectors/duckdb-vectors-guide): index, search, configure, integrate and deploy.
- [Architecture](https://bernard357.github.io/duckdb-vectors/duckdb-vectors-primitive): building blocks, data model and design choices.
- [Connect it to your harness](https://bernard357.github.io/duckdb-vectors/docker-agent-guide): Docker Agent, LangChain, Kiro, OpenCode and more.
- [Performance](https://bernard357.github.io/duckdb-vectors/performance-workbook): measured latency, index size and model choice.

## Related projects

`duckdb-vectors` is not DuckDB's [`vss` extension](https://duckdb.org/docs/stable/core_extensions/vss): `vss` adds an HNSW index to DuckDB, while `duckdb-vectors` is a complete retrieval pipeline (chunking, embeddings, hybrid BM25 and vector search, MCP server) that uses DuckDB as its store.

- [sqlite-vec](https://github.com/asg017/sqlite-vec) — vector search in SQLite, for agents already built on SQLite.
- [LanceDB](https://lancedb.com/) — an embedded vector database on the Lance columnar format.
- [Chroma](https://www.trychroma.com/) — an embedded-first vector store with a Python client.
- [FAISS](https://github.com/facebookresearch/faiss) — a vector index library rather than a database.
- [DuckDB VSS](https://duckdb.org/docs/stable/core_extensions/vss) — the HNSW index extension for DuckDB.

[Embedded search alternatives](https://bernard357.github.io/duckdb-vectors/embedded-search-alternatives-workbook) compares them in detail, and [Is it for me?](https://bernard357.github.io/duckdb-vectors/fit-workbook) names when each one fits.

## Contributing

Contributions are welcome. Adding an embedding backend or a chunker is a great first pull request. See [CONTRIBUTING.md](https://github.com/bernard357/duckdb-vectors/blob/main/CONTRIBUTING.md) for the development setup, project principles, and pull-request guidelines.

## License

MIT.

<!-- mcp-name: io.github.bernard357/duckdb-vectors -->
