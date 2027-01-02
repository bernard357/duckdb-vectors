---
description: "Choose between the MCP server, the command line, Python and TypeScript to connect an agent, an editor, a program or a web page."
level: beginner
time: 10 minutes
path: All
---

# Connect to your agent or editor

There are four ways to use `duckdb-vectors`, and all of them work on the same DuckDB file. An agent or an editor starts the __MCP server__ and calls its tools. A person or a script uses the __command line__. A __Python__ program imports `VectorStore`. A web page or a desktop application opens the file with the __TypeScript__ SDK, and a Node program also keeps notes with it. You can build the file with one and read it with another.

## What can each surface do?

| | MCP | CLI | Python | TypeScript |
| --- | --- | --- | --- | --- |
| Index a folder | Yes, the folder that you configure | Yes | Yes | No |
| Search by meaning and by word | Yes | Yes | Yes | Yes |
| Filter on attributes | Yes | Yes, with `search --filter` and `sql` | Yes | Yes |
| Read, list and count documents | Yes | Yes, with `get` and `sql` | Yes | Read and list |
| Explore the corpus as clusters of passages | Yes, with `cluster_chunks` | Yes, with `explore` | Yes, with `cluster_chunks` | No |
| Label documents | Labels that you approve, with `mcp.write` | Yes, with `annotate` and `assign-labels` | Labels that you approve, as with MCP | No |
| Keep a memory of notes | Yes, with `memory.write` | Finds and checks them, does not write | Yes | In Node: writes and finds them, with no correction or review |
| See formats, copies and pages with no heading | Yes, in `describe_database` | Yes, with `explore --profile` | Yes, with `profile_corpus` | No |
| Check and measure | No | Yes, with `status`, `evaluate-retrieval`, `gaps` and `doctor` | No public function | No |
| Needs Python on the machine | Yes, or the Windows installer | Yes, or the Windows installer | Yes | No |

The references have the details: [MCP](mcp-reference), [CLI](cli-reference), [Python](python-api-reference), [TypeScript](typescript-api-reference).

## Which one should I use?

| Question | MCP | Python | TypeScript |
| --- | --- | --- | --- |
| When to pick it | You use an editor or an agent runtime that speaks MCP, or you want the agent to manage the knowledge base | You write the agent in Python, or you ship the index inside a container image | Your agent runs in a web page or a desktop application, and the knowledge base can be public. Or it is a Node program that searches and keeps notes |
| Who decides when to search | The agent, which sees the tools | Your code | Your code |
| Processes | Two: the client starts the server over stdio, with no network and no port. With `mcp --http`, several local clients share one server | One: your program opens the file | One page, and a worker inside it |
| Speed of a search | About 45 ms after the first, and about 2 s for the first one, which loads the embedding model | A function call: the round trip of MCP adds about 20 ms to it | 64 ms or less for 95% of the questions, on 10,000 passages in Chrome |

Use the command line to build the file, to check it, and in scripts. The [performance workbook](performance-workbook#how-fast-is-search-through-the-mcp-server) and the [TypeScript guide](typescript-sdk-guide#verify-what-the-page-loads) have the measurements.

## Which page covers my tool?

| Your tool | Surface | Page |
| --- | --- | --- |
| Claude Code, Claude Desktop, Cursor, VS Code with Copilot, Codex, Kilo Code, Kiro, OpenCode | MCP | [Connect a coding agent](coding-agents-guide) |
| OpenClaw, Hermes | MCP | [Give your knowledge to OpenClaw or Hermes](personal-agents-guide) |
| LangChain, LangGraph, Strands Agents, Pydantic AI | Python, or MCP | [Connect a framework](frameworks-guide) |
| n8n | MCP over HTTP | [Connect a framework](frameworks-guide#n8n) |
| Docker Agent | MCP | [Docker Agent](docker-agent-guide) |
| A plain Python agent, in a container image | Python | [Your first agent](containerized-agent-guide) |
| A web page, or a desktop application made of web pages | TypeScript | [Web page or desktop application](typescript-sdk-guide) |
| An agent or a plugin in TypeScript, on Node | TypeScript | [Notes from Node](typescript-api-reference#notes-from-node) |

## A generic Python tool

For a framework that is not listed, open the store once at startup, call `query` for each user turn, and hand the chunks to the model as context. The same function becomes a tool in any framework that accepts a Python callable:

```python
from duckdb_vectors import VectorStore

store = VectorStore(db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M")

def retrieve_context(question: str, k: int = 5) -> str:
    hits = store.query(question, top_k=k)
    return "\n\n".join(f"[{h.chunk.locator}] {h.chunk.text}" for h in hits)

# Hand retrieve_context(question) to your LLM call as grounding, then let the
# model answer. duckdb-vectors stops at retrieval; the harness owns generation.
```

The front matter that you attached at index time rides back on every hit as `hit.chunk.metadata`, so the harness can label citations, filter by attribute, or route on it:

```python
def retrieve_context(question: str, k: int = 5) -> str:
    blocks = []
    for h in store.query(question, top_k=k):
        kind = h.chunk.metadata.get("kind", "doc")
        blocks.append(f"[{kind}: {h.chunk.locator}] {h.chunk.text}")
    return "\n\n".join(blocks)
```

## Next steps

- [Manage knowledge with an agent](manage-knowledge-with-agent-procedure) searches your own files from a coding agent.
- [Index a code base](index-code-base-procedure) helps to understand a legacy system.
- [Package a folder for RAG](package-folder-for-rag-procedure) goes from your documents to an agent that knows its job.
- [Web page or desktop application](typescript-sdk-guide) puts the search in a static site.
- [Your first agent](containerized-agent-guide) builds a self-contained agent image around this wrapper.
- [MCP reference](mcp-reference) lists the tools that an MCP client sees.
