---
description: "Pitches, facts, badges and catalog fields to copy when you mention duckdb-vectors."
---
# Communication kit
You are about to mention `duckdb-vectors` in a post, a talk, an awesome-list or a catalog? Copy what you need from this page. Each block has a copy button.

## Pitch
In 8 words:

```text
Give your agent your documents, code and memory.
```

In 2 lines:

```text
Give your agent your documents, your code and a memory.
A frugal knowledge tool for your laptop, for an autonomous agent, or in a web page. Powered by DuckDB and embeddings.
```

In 1 sentence:

```text
duckdb-vectors puts your documents, your code and a memory in one local DuckDB file that your agent searches, organizes and completes, through MCP, the command line, Python or TypeScript, with no database server to run.
```

In 1 paragraph:

```text
duckdb-vectors gives an agent your documents, your code and a memory, in a single DuckDB file. Ask your coding agent about years of documents and get the answer with its source, explore a legacy system with its specifications and mails, pack your documents with an agent in a container, or publish them as a static site with a search in the browser. The agent finds passages by meaning and by exact word in tens of milliseconds, writes the labels that you approve and keeps notes for later sessions. Indexing and search can run with no network; for a system closed from end to end, the language model has to be local too.
```

The four use cases:

```text
Search your own files. Ask your coding agent about years of documents, and get the answer with its source. The index stays on your machine.
Understand a legacy system. Explore old code with its specifications and mails, name its parts, and keep what you learn.
Build an agent that knows its job. Pack your documents with your agent, in a container or on a small board (preview). It answers with no database server to run.
Put an agent in a web page. Publish your documents as a static site that answers in the browser of the visitor. Search works today, the agent is a preview.
```

Keep the word "preview" until the [board](https://github.com/bernard357/duckdb-vectors/issues/198) and the [agent in a web page](https://github.com/bernard357/duckdb-vectors/issues/199) are delivered.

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
The picture shows the four use cases, each with one DuckDB file. Download [the image](/use-cases.excalidraw.png) and use this alternative text:

```text
Four use cases, each with one DuckDB file. Search your own files: a coding agent and your documents, on your laptop. Understand a legacy system: a coding agent with code, specifications and mails, on your laptop or in a closed network. Build an agent that knows its job: your agent and your documents, in a container or on a small board (preview). Put an agent in a web page: a search in your documents, in the browser of the visitor, with the agent in preview.
```

![Four use cases, each with one DuckDB file. Search your own files: a coding agent and your documents, on your laptop. Understand a legacy system: a coding agent with code, specifications and mails, on your laptop or in a closed network. Build an agent that knows its job: your agent and your documents, in a container or on a small board (preview). Put an agent in a web page: a search in your documents, in the browser of the visitor, with the agent in preview.](media/use-cases.excalidraw.png)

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
Give your agent your documents, your code and a memory. One DuckDB file, no database server to run: on your laptop, in a container, or as a static site with a search in the browser. Local RAG with MCP, CLI, Python and TypeScript. https://bernard357.github.io/duckdb-vectors/
```

A line for an awesome-list:

```markdown
- [duckdb-vectors](https://github.com/bernard357/duckdb-vectors) - Give your agent your documents, your code and a memory: local RAG and agent memory in one DuckDB file. MCP server, CLI, Python and TypeScript.
```

## Catalog fields

| Field | Value |
| --- | --- |
| Name | `duckdb-vectors` |
| One-line pitch | Give your agent your documents, your code and a memory: local RAG, air-gapped knowledge bases and agent memory in one DuckDB file, with no database server to run. |
| Keywords | duckdb, rag, mcp, agent-memory, air-gapped, knowledge-base, semantic-search, hybrid-search, code-search, embeddings, agents, typescript |
| Install | `pip install duckdb-vectors` (add `[bedrock]` for the Amazon Titan embedder) |
| TypeScript | `npm install duckdb-vectors`, an [SDK](typescript-api-reference) that searches in web pages and desktop applications, and keeps notes in Node |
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
