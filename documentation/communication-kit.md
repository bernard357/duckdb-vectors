---
description: "Pitches, facts, badges and catalog fields to copy when you mention duckdb-vectors."
---
# Communication kit
You are about to mention `duckdb-vectors` in a post, a talk, an awesome-list or a catalog? Copy what you need from this page. Each block has a copy button.

## Pitch
In 8 words:

```text
RAG, knowledge and memory in one file.
```

In 1 sentence:

```text
duckdb-vectors turns a folder of documents or code into one local DuckDB file that agents search, organize and use as a memory, through MCP, the command line, Python or TypeScript, with no vector database to run.
```

In 1 paragraph:

```text
duckdb-vectors indexes a folder of documents or code into a single DuckDB file, and answers questions by meaning and by exact word in tens of milliseconds. The file ships with the agent, in a container, a web page or a desktop application, so there is no external vector database to run, pay for, or keep alive. Through the MCP server, an agent also groups the documents, writes the labels that you approve and keeps notes for later sessions. Everything can run on a machine with no network.
```

## Quotable facts
Each fact links to the page that backs it.

```text
1. One DuckDB file is one index, baked into the agent's container image: no vector database service and no network hop on the query path.
```

[Core concepts](concepts-workbook#one-file-one-index)

```text
2. Retrieval takes about 26 ms at p50 over a 1,000-chunk index and about 105 ms over 100,000 chunks, fully in-process, on a MacBook Pro M1 (2021).
```

[How fast is a query?](performance-workbook#how-fast-is-a-query) and [How does query time grow with the corpus?](performance-workbook#how-does-query-time-grow-with-the-corpus)

```text
3. Search is hybrid: an exact cosine scan fused with a BM25 exact-token scan through Reciprocal Rank Fusion.
```

[How is a search answered?](design-decisions-workbook#how-is-a-search-answered)

```text
4. There is no ANN index by default, because measurement shows HNSW is not worth its recall and persistence cost at this scale.
```

[Why an exact scan and no approximate index?](design-decisions-workbook#why-an-exact-scan-and-no-approximate-index)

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
[![MCP](https://img.shields.io/badge/MCP-stdio-blue)](https://bernard357.github.io/duckdb-vectors/coding-agents-guide)
```

## Snippets
Install and search, in 3 lines:

```shell
$ pip install duckdb-vectors
$ duckdb-vectors index ./docs            # sub-folders included
$ duckdb-vectors search "my question"
```

A short social post:

```text
A folder of documents, an agent, and no wish to run a vector database? duckdb-vectors packages the folder in one DuckDB file: hybrid search in tens of milliseconds, local and offline. Your agent can also label the documents and keep a memory. MCP, CLI, Python, TypeScript. https://bernard357.github.io/duckdb-vectors/
```

A line for an awesome-list:

```markdown
- [duckdb-vectors](https://github.com/bernard357/duckdb-vectors) - RAG over a folder of documents, air-gapped knowledge bases and agent memory in one local DuckDB file. MCP server, CLI, Python and TypeScript.
```

## Catalog fields

| Field | Value |
| --- | --- |
| Name | `duckdb-vectors` |
| One-line pitch | RAG over a folder of documents, air-gapped knowledge bases and agent memory, in one local DuckDB file, with no vector database to run. |
| Keywords | duckdb, rag, mcp, agent-memory, air-gapped, knowledge-base, semantic-search, hybrid-search, code-search, embeddings, agents, typescript |
| Install | `pip install duckdb-vectors` (add `[bedrock]` for the Amazon Titan embedder) |
| TypeScript | `npm install duckdb-vectors`, a [read-only SDK](typescript-api-reference) for web pages and desktop applications |
| MCP tool | `duckdb-vectors mcp`, an MCP server over stdio or local HTTP, with tools to search, organize and read the documents of the index, and to keep notes; the [MCP reference](mcp-reference) lists them all |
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
- [Official MCP registry](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.bernard357/duckdb-vectors): `io.github.bernard357/duckdb-vectors`, updated at each release.

## Tell us
Did you mention `duckdb-vectors` somewhere, or do you know a venue where it belongs? [Open an issue](https://github.com/bernard357/duckdb-vectors/issues) or a pull request, and we will add it here.

## Automated discovery

The project serves `llms.txt`, `AGENTS.md`, `server.json` and five agent skills for crawlers and agentic tools. The [agents reference](agents-reference) describes each one, so most venues can point at it rather than restate the content.
