---
description: "Pitches, facts, badges and catalog fields to copy when you mention duckdb-vectors."
---
# Communication kit
You are about to mention `duckdb-vectors` in a post, a talk, an awesome-list or a catalog? Copy what you need from this page. Each block has a copy button.

## Pitch
In 8 words:

```text
Semantic search for agents, in one DuckDB file.
```

In 1 sentence:

```text
duckdb-vectors is a small Python package that adds hybrid semantic and exact-token search to an agent from a single DuckDB file baked into its container, with no vector database to run.
```

In 1 paragraph:

```text
duckdb-vectors indexes a modest, read-mostly corpus into a single DuckDB file and answers hybrid semantic and exact-token queries with a local function call in tens of milliseconds. The file bakes into the agent's own container image, so there is no external vector database to run, pay for, or keep alive. Embedding and chunking are pluggable, and an MCP-over-stdio server lets any MCP client call the read-only search tools.
```

## Quotable facts
Each fact links to the page that backs it.

```text
1. One DuckDB file is one index, baked read-only into the agent's container image: no vector database service and no network hop on the query path.
```

[Architecture](duckdb-vectors-primitive#what-is-the-architecture)

```text
2. Retrieval takes about 26 ms at p50 over a 1,000-chunk index and about 105 ms over 100,000 chunks, fully in-process, on a MacBook Pro M1 (2021).
```

[How fast is a query?](performance-workbook#how-fast-is-a-query) and [How does query time grow with the corpus?](performance-workbook#how-does-query-time-grow-with-the-corpus)

```text
3. Search is hybrid: an exact cosine scan fused with a BM25 exact-token scan through Reciprocal Rank Fusion.
```

[Frequent questions](duckdb-workbook)

```text
4. There is no ANN index by default, because measurement shows HNSW is not worth its recall and persistence cost at this scale.
```

[Why brute force, not an ANN index?](duckdb-vectors-primitive#why-brute-force-not-an-ann-index)

```text
5. Embedding is local and offline by default. Cloud embedding with Amazon Bedrock Titan is opt-in.
```

[Which model and dimension should I choose?](embedders-reference#which-model-and-dimension-should-i-choose)

## Diagram
The picture compares the usual external vector database with a DuckDB file baked into the agent's container. Download [the image](/duckdb-vectors.excalidraw.png) and use this alternative text:

```text
Two ways to add semantic search to an agent: the usual external vector database with a network round trip, versus a DuckDB file baked into the agent's own container.
```

![Two ways to add semantic search to an agent: the usual external vector database with a network round trip, versus a DuckDB file baked into the agent's own container.](media/duckdb-vectors.excalidraw.png)

## Badges

```markdown
[![Python](https://img.shields.io/pypi/pyversions/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![PyPI](https://img.shields.io/pypi/v/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![Tests](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml/badge.svg)](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml)
[![MCP](https://img.shields.io/badge/MCP-stdio-blue)](https://bernard357.github.io/duckdb-vectors/docker-agent-guide)
```

## Snippets
Install and search, in 3 lines:

```shell
$ pip install duckdb-vectors
$ duckdb-vectors index ./docs
$ duckdb-vectors search "my question"
```

A short social post:

```text
Your agent needs semantic search over a few thousand documents? Skip the vector database. duckdb-vectors keeps the index in one DuckDB file inside the agent's container: hybrid vector + BM25 search, tens of milliseconds, local and offline. https://bernard357.github.io/duckdb-vectors/
```

A line for an awesome-list:

```markdown
- [duckdb-vectors](https://github.com/bernard357/duckdb-vectors) - Frugal hybrid semantic search for agents over a local DuckDB file, with an MCP server. No external vector database.
```

## Catalog fields

| Field | Value |
| --- | --- |
| Name | `duckdb-vectors` |
| One-line pitch | A frugal, embeddable semantic-search building block for agentic systems: hybrid vector + exact-token search over a local DuckDB file, no external vector database. |
| Keywords | duckdb, vectors, embeddings, semantic-search, rag, bm25, agents, mcp, llm, vector-search |
| Install | `pip install duckdb-vectors` (add `[bedrock]` for the Amazon Titan embedder) |
| MCP tool | `duckdb-vectors mcp`, an MCP-over-stdio server with seven read-only tools, `search(query, top_k=5, filters)`, `report()`, `schema()`, `stat(attributes)`, `find(filters, limit, cursor, order)`, `count(filters, group_by, limit, cursor)` and `vocabulary()`, plus `index()` when a folder is configured |
| License | MIT |
| PyPI | <https://pypi.org/project/duckdb-vectors/> |
| Documentation | <https://bernard357.github.io/duckdb-vectors/> |
| Repository | <https://github.com/bernard357/duckdb-vectors> |
| Agent instructions | [AGENTS.md](https://github.com/bernard357/duckdb-vectors/blob/main/AGENTS.md) |
| MCP manifest | [server.json](https://github.com/bernard357/duckdb-vectors/blob/main/server.json) |

## Live listings
This page lists only venues where the entry is live.

- [PyPI](https://pypi.org/project/duckdb-vectors/): the published package.
- [LangChain docs](https://docs.langchain.com/oss/python/integrations/vectorstores): DuckDBVectorsStore listed as a vector store integration.
- [Glama](https://glama.ai/mcp/servers/bernard357/duckdb-vectors): the MCP server directory.
- [Official MCP registry](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.bernard357/duckdb-vectors): `io.github.bernard357/duckdb-vectors` version 261212.171028.

## Tell us
Did you mention `duckdb-vectors` somewhere, or do you know a venue where it belongs? [Open an issue](https://github.com/bernard357/duckdb-vectors/issues) or a pull request, and we will add it here.

## Automated discovery

The project serves `llms.txt`, `AGENTS.md`, `server.json` and two agent skills for crawlers and agentic tools. The [agents reference](agents-reference) describes each one, so most venues can point at it rather than restate the content.
