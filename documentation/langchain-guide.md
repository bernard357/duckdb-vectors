---
description: "Wire a LangChain agent to duckdb-vectors as a retrieval tool."
level: intermediate
time: 20 minutes
path: SDK
---

# LangChain

Wire a [LangChain](https://python.langchain.com/docs/introduction/) agent to
[`duckdb-vectors`](https://pypi.org/project/duckdb-vectors/) as a retrieval tool. The agent owns the model and the loop;
`duckdb-vectors` plugs in as one tool that opens a local, read-only index and
returns ranked chunks. The primary path imports the SDK and calls it in the
same process; the alternative reuses the stdio MCP server.

## What you will build

A LangChain tool named `search` that wraps `store.query` and returns the
grounding chunks for a question. The index is a local DuckDB file opened
read-only once at import; every tool call reuses it.

```mermaid
flowchart LR
    User[question] --> Agent[LangChain agent]
    Agent -->|call search tool| Tool["@tool search"]
    Tool --> DB[(vectors.duckdb)]
    Tool -->|ranked chunks| Agent
    Agent -->|grounded answer| User
```

## What do you need?

`duckdb-vectors` carries the retrieval code; add LangChain and a model
provider of your choice:

```shell
$ pip install duckdb-vectors langchain langchain-openai
```

## Step 1: build an index

Point the CLI at a folder of markdown to produce a single DuckDB file. Here we
index this project's own documentation:

<!--@include: ./_include-build-index.md-->

## Step 2: wrap store.query as a tool

The `@tool` decorator turns a plain function into a LangChain tool: the
function name becomes the tool name and the docstring becomes the description
the model reads. Open the store once at module scope and retrieve per call:

```python
from langchain_core.tools import tool

from duckdb_vectors import VectorStore

store = VectorStore(
    db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M"
)

@tool
def search(query: str, top_k: int = 5) -> str:
    """Search the duckdb-vectors documentation and return ranked chunks."""
    hits = store.query(query, top_k=top_k)
    return "\n\n".join(
        f"[{hit.chunk.locator}] {hit.chunk.title}\n{hit.chunk.text}"
        for hit in hits
    )
```

Each `hit` is a `SearchResult`: `hit.score` is the fused rank and `hit.chunk`
carries `locator` (and the deprecated `source`), `title`, and `text`.

## Step 3: give the tool to an agent

Bind the tool to a model and let the agent decide when to retrieve:

```python
from langchain.agents import create_agent

agent = create_agent(model="openai:gpt-4o-mini", tools=[search])
result = agent.invoke(
    {"messages": [{"role": "user", "content": "how is a search answered?"}]}
)
print(result["messages"][-1].content)
```

The agent calls `search`, grounds its answer in the returned chunks, and
replies. Retrieval runs in-process against the local file — no external vector
service.

## Verify the tool on its own

Call the tool directly to confirm it retrieves before wiring it to a model:

```shell
$ python -c "from app import search; print(search.invoke({'query': 'how is a search answered?'}))"
```

The top chunk should come from the primitive's "how a search is answered"
section — the retrieval is working.

## The MCP alternative

Instead of importing the SDK, you can reach the same retrieval through the
stdio MCP server with
[langchain-mcp-adapters](https://github.com/langchain-ai/langchain-mcp-adapters).
Its `MultiServerMCPClient` spawns `duckdb-vectors mcp` and adapts its `search`
and `report` tools into LangChain tools:

```python
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient(
    {
        "duckdb-vectors": {
            "command": "duckdb-vectors",
            "args": ["mcp"],
            "transport": "stdio",
            "env": {"DUCKDB_VECTORS_DATABASE": "vectors.duckdb"},
        }
    }
)
tools = await client.get_tools()
```

<!--@include: ./_include-mcp-entry.md-->

<!--@include: ./_include-db-path.md-->

## The VectorStore adapter

When the rest of your pipeline already speaks LangChain, use the adapter
instead of a bare tool. Install the extra and wrap the store:

```shell
$ pip install "duckdb-vectors[langchain]"
```

```python
from duckdb_vectors import VectorStore
from duckdb_vectors.integrations.langchain import DuckDBVectorsStore

store = VectorStore(db_path="vectors.duckdb")
vectorstore = DuckDBVectorsStore(store=store)

vectorstore.add_texts(["the agent searches its own documents"], ids=["a"], locator="memory://notes.md")
documents = vectorstore.similarity_search("documents", k=3)
```

`DuckDBVectorsStore` is a `langchain_core` `VectorStore`: `add_texts`,
`similarity_search`, `similarity_search_with_score`,
`similarity_search_by_vector`, `get_by_ids` and `delete` delegate to the
DuckDB store, and `filter=` reaches the hybrid query. The store owns
embedding, so the LangChain `Embeddings` accepted by `from_texts` is ignored:
configure the embedder on the `VectorStore` (see the
[embedders reference](embedders-reference.md)).

Close the store when the pipeline ends: `store.close()` releases the file
lock and rebuilds the keyword index.

## Next steps

- The [LangGraph guide](langgraph-guide.md) turns the same `store.query` call
  into a retrieval node inside a graph.
- To ship a self-contained image carrying both the agent and a frozen index,
  follow the [containerized agent guide](containerized-agent-guide.md).
