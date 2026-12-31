# duckdb-vectors

__RAG over a folder of documents, air-gapped knowledge bases and agent memory, in one local DuckDB file. MCP server, command line, Python and TypeScript. No vector database to run.__

[![Python](https://img.shields.io/pypi/pyversions/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![PyPI](https://img.shields.io/pypi/v/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![Downloads](https://img.shields.io/pypi/dm/duckdb-vectors)](https://pypi.org/project/duckdb-vectors/)
[![Docs](https://img.shields.io/badge/docs-bernard357.github.io-blue)](https://bernard357.github.io/duckdb-vectors/)
[![Tests](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml/badge.svg)](https://github.com/bernard357/duckdb-vectors/actions/workflows/integrate.yml)
[![MCP](https://img.shields.io/badge/MCP-stdio-blue)](https://bernard357.github.io/duckdb-vectors/coding-agents-guide)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

🌐 __[Browse the documentation site](https://bernard357.github.io/duckdb-vectors/)__ — a searchable guide to every use case, harness, and deployment.

`duckdb-vectors` turns a folder of documents into one DuckDB file that agents can search, by meaning and by exact word, in tens of milliseconds. The file ships with your agent, and everything can run on a machine with no network.

People use it to:

- __Package a folder for RAG.__ Markdown, PDF, HTML, office files, mail and code become one file, for a container, a web page or a desktop application. [From a folder to an answer](https://bernard357.github.io/duckdb-vectors/package-folder-for-rag-procedure)
- __Manage an air-gapped knowledge base or code base.__ From your agent, index the documents, group them, approve labels, then search in the part that you choose. [Manage knowledge with an agent](https://bernard357.github.io/duckdb-vectors/manage-knowledge-with-agent-procedure), or [index a code base](https://bernard357.github.io/duckdb-vectors/index-code-base-procedure)
- __Give a memory to coding agents.__ Personal notes that stay on your machine, inspired by [A-MEM](https://arxiv.org/pdf/2502.12110), and shared by all your agents. [Give a memory to an agent](https://bernard357.github.io/duckdb-vectors/setup-agent-memory-procedure)

![Two ways to add semantic search to an agent: the usual external vector database with a network round trip, versus a DuckDB file baked into the agent's own container.](https://raw.githubusercontent.com/bernard357/duckdb-vectors/main/documentation/media/duckdb-vectors.excalidraw.png)

## Quick start

There are four ways to use it. [One table](https://bernard357.github.io/duckdb-vectors/connect-guide#what-can-each-surface-do) says what each can do.

__MCP server__, for Claude Code, Cursor, Copilot, Codex, OpenCode and any other MCP client. The agent indexes the folder, searches it, groups and labels the documents, and keeps notes:

```json
{
  "mcpServers": {
    "knowledge": {
      "command": "uvx",
      "args": ["duckdb-vectors", "mcp", "--index", "/full/path/docs", "--database", "/full/path/docs.duckdb"]
    }
  }
}
```

__Command line.__ `dv` is a short alias for `duckdb-vectors`:

```shell
$ pip install duckdb-vectors
$ duckdb-vectors index ./docs            # index a folder, sub-folders included
$ duckdb-vectors status                  # report on database content
$ duckdb-vectors search "my question"    # hybrid search
```

__Python:__

```python
from duckdb_vectors import VectorStore, index_folder

with VectorStore() as store:
    index_folder(store, "docs", recursive=True)
    for hit in store.query("my question", top_k=3):
        print(hit.score, hit.chunk.locator, hit.chunk.text)
```

__TypeScript__, to search the same file in a web page or a desktop application, with no server and no Python. It only reads. Install it with `npm install duckdb-vectors`:

```typescript
import { openKnowledgeBase } from "duckdb-vectors";

const kb = await openKnowledgeBase({
  database: "knowledge/knowledge.duckdb",
  model: "knowledge/model/",
  engine: "knowledge/engine/",
  worker: "knowledge/worker.js",
});
const hits = await kb.search("my question", { topK: 3 });
```

__Skills__, so that your agent knows when to search, how to keep notes and how to prepare documents. With `gh` 2.90.0 or later:

```shell
$ gh skill install bernard357/duckdb-vectors duckdb-vectors --agent claude-code
```

[The five skills](https://bernard357.github.io/duckdb-vectors/agents-reference#skills), other agents, and how to install with `npx` or by hand.

## Read the documentation

- __Try it.__ Get a cited answer in your coding agent in five minutes, [with Python](https://bernard357.github.io/duckdb-vectors/quickstart-tutorial) or [on Windows, offline](https://bernard357.github.io/duckdb-vectors/windows-offline-tutorial).
- __Decide.__ [Is it for me?](https://bernard357.github.io/duckdb-vectors/fit-workbook), [how it compares](https://bernard357.github.io/duckdb-vectors/comparison-workbook), the [design decisions](https://bernard357.github.io/duckdb-vectors/design-decisions-workbook), and what to know to [run in production](https://bernard357.github.io/duckdb-vectors/production-workbook).
- __Connect.__ Plug it into a [coding agent](https://bernard357.github.io/duckdb-vectors/coding-agents-guide), a [framework or a container](https://bernard357.github.io/duckdb-vectors/connect-guide), or a [web page](https://bernard357.github.io/duckdb-vectors/typescript-sdk-guide).
- __Work with no network.__ [Prepare an air-gapped machine](https://bernard357.github.io/duckdb-vectors/setup-air-gapped-procedure).
- __Look up a fact.__ [MCP](https://bernard357.github.io/duckdb-vectors/mcp-reference), [CLI](https://bernard357.github.io/duckdb-vectors/cli-reference), [Python](https://bernard357.github.io/duckdb-vectors/python-api-reference) and [TypeScript](https://bernard357.github.io/duckdb-vectors/typescript-api-reference).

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

## Code signing policy

The Windows package is not signed yet. The [code signing policy](https://bernard357.github.io/duckdb-vectors/code-signing-policy) says what will be signed, who approves a release, and what the program sends over the network.

## License

MIT.

<!-- mcp-name: io.github.bernard357/duckdb-vectors -->
