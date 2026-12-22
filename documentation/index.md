---
description: "A frugal, embeddable semantic-search building block for agentic systems, with hybrid vector and exact-token search over a local DuckDB file and no external vector database."
layout: home
title: duckdb-vectors

hero:
  name: duckdb-vectors
  text: Semantic search for agents, in one DuckDB file
  tagline: Hybrid search by meaning and exact token, in tens of milliseconds, with no vector database to run.
  image:
    src: /duckdb-vectors-square.png
    alt: A robot and a duck working together in a small blue house, the agent and its DuckDB file in one container.
  actions:
    - theme: brand
      text: Try it in 5 minutes
      link: /quickstart-tutorial
    - theme: alt
      text: Is it for me?
      link: /fit-workbook

features:
  - title: One file, one index
    details: Chunks, metadata and embeddings live in a single DuckDB file. Copy the file, or bake it into the container image of your agent.
  - title: Fast and offline
    details: The default embedding model runs on your machine. A search answers in tens of milliseconds, with no network hop.
  - title: Fits any harness
    details: Call it from Python, from the command line, or as an MCP server for your editor and your agent runtime.
---

## Get started

Install the package, index a folder with its sub-folders, and search it:

::: code-group

```shell [CLI]
$ pip install duckdb-vectors
$ duckdb-vectors index ./docs
$ duckdb-vectors status
$ duckdb-vectors search "my question"
```

```python [Python]
from duckdb_vectors import VectorStore

store = VectorStore()
for hit in store.query("my question", top_k=3):
    print(hit.score, hit.chunk.locator, hit.chunk.text)
```

:::

## Pick your door

- __Try it.__ Get a cited answer in your coding agent in five minutes, [with Python](quickstart-tutorial) or [on Windows, offline](windows-offline-tutorial).
- __Decide.__ [Is it for me?](fit-workbook), [how it compares](comparison-workbook), the [design decisions](design-decisions-workbook), [what was measured](evidence-workbook), and what to know to [run in production](production-workbook).
- __Connect.__ Plug it into a [coding agent](coding-agents-guide), into a [framework](frameworks-guide), or into [another tool](connect-guide).
- __Manage knowledge.__ [Build a knowledge base](build-knowledge-base-procedure), [bring content from SharePoint or Confluence](import-wiki-content-procedure), [keep it up to date](refresh-documents-procedure), [share it safely](confidential-content-procedure), [handle several languages](multilingual-content-procedure), and [fix wrong passages](troubleshoot-retrieval-procedure).
- __Look up a fact.__ The [command line](cli-reference), the [Python API](python-api-reference), the [MCP tools](mcp-reference), the [settings](settings-reference), and the [upgrade notes](upgrade-reference).
