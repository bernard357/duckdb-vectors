---
description: "Package a folder of documents for RAG in one local file, manage an air-gapped knowledge base, and give a memory to agents: MCP server, command line, Python and TypeScript."
layout: home
title: duckdb-vectors

hero:
  name: duckdb-vectors
  text: Your documents, searchable by agents, in one DuckDB file
  tagline: RAG over a folder, air-gapped knowledge bases and agent memory. Hybrid search in tens of milliseconds, with no vector database to run.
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
  - title: Package a folder for RAG
    details: Turn a folder of documents into one file, and ship it with your agent, in a container, a web page or a desktop application.
    link: /package-folder-for-rag-procedure
    linkText: From a folder to an answer
  - title: Manage air-gapped knowledge and code
    details: Index, group and label documents or a code base from your agent, on a machine with no network. Then search in the part that you choose.
    link: /manage-knowledge-with-agent-procedure
    linkText: Manage knowledge with an agent
  - title: Give a memory to your agents
    details: Personal notes that stay on your machine, inspired by A-MEM, and shared by all your coding agents.
    link: /setup-agent-memory-procedure
    linkText: Give a memory to an agent
---

## Four ways to use it

The same file serves an agent, a shell, a Python program and a web page. [What each one can do](connect-guide#what-can-each-surface-do) is in one table.

::: code-group

```json [MCP]
{
  "mcpServers": {
    "knowledge": {
      "command": "uvx",
      "args": ["duckdb-vectors", "mcp", "--index", "/full/path/docs", "--database", "/full/path/docs.duckdb"]
    }
  }
}
```

```shell [CLI]
$ pip install duckdb-vectors
$ duckdb-vectors index ./docs
$ duckdb-vectors search "my question"
```

```python [Python]
from duckdb_vectors import VectorStore, index_folder

with VectorStore() as store:
    index_folder(store, "docs", recursive=True)
    for hit in store.query("my question", top_k=3):
        print(hit.score, hit.chunk.locator, hit.chunk.text)
```

```typescript [TypeScript]
// Reads a file that the package built, in a web page or a desktop application.
import { openKnowledgeBase } from "duckdb-vectors";

const kb = await openKnowledgeBase({
  database: "knowledge/knowledge.duckdb",
  model: "knowledge/model/",
  engine: "knowledge/engine/",
  worker: "knowledge/worker.js",
});
const hits = await kb.search("my question", { topK: 3 });
```

:::

The references have every detail: [MCP](mcp-reference), [CLI](cli-reference), [Python](python-api-reference) and [TypeScript](typescript-api-reference).

## Pick your door

- __Try it.__ Get a cited answer in your coding agent in five minutes, [with Python](quickstart-tutorial) or [on Windows, offline](windows-offline-tutorial).
- __Decide.__ [Is it for me?](fit-workbook), [how it compares](comparison-workbook), the [design decisions](design-decisions-workbook), and what to know to [run in production](production-workbook).
- __Connect.__ Plug it into a [coding agent](coding-agents-guide), a [framework](frameworks-guide), a [web page or a desktop application](typescript-sdk-guide), or [another tool](connect-guide).
- __Work with no network.__ [Prepare an air-gapped machine](setup-air-gapped-procedure), then [index a code base](index-code-base-procedure) or your documents.
- __Improve.__ [Refresh the documents](refresh-documents-procedure), [share them safely](confidential-content-procedure), and [fix wrong passages](troubleshoot-retrieval-procedure).
