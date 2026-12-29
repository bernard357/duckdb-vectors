---
description: "Give an agent written with LangChain, LangGraph, Strands Agents, Pydantic AI, Hermes or n8n the search of duckdb-vectors."
level: intermediate
time: 20 minutes
path: SDK or MCP
---

# Connect a framework

Your framework runs the agent and the model. `duckdb-vectors` gives it one tool, which searches your documents and returns the best passages. The steps are the same for every Python framework, and only the way to declare the tool changes. For [n8n](#n8n), which has no Python, go to its section.

## What you will build

A `search` tool that calls `store.query` in the process of your agent, on a local DuckDB file. No server is involved.

```mermaid
flowchart LR
    User[question] --> Agent[your agent]
    Agent -->|calls search| Tool[search tool]
    Tool --> DB[(vectors.duckdb)]
    Tool -->|ranked passages| Agent
    Agent -->|grounded answer| User
```

## What do you need?

Python 3.12, 3.13 or 3.14, the key of a model provider, and the packages of your framework:

::: code-group

```shell [LangChain]
$ pip install duckdb-vectors langchain langchain-openai
```

```shell [LangGraph]
$ pip install duckdb-vectors langgraph langchain langchain-openai
```

```shell [Strands Agents]
$ pip install duckdb-vectors strands-agents
```

```shell [Pydantic AI]
$ pip install duckdb-vectors pydantic-ai
```

```shell [Hermes]
$ pip install duckdb-vectors hermes-agent
```

:::

## Step 1: index your documents

```shell
$ duckdb-vectors index ./docs --database vectors.duckdb
```

The first run downloads the embedding model. To prepare the documents, see [Build a knowledge base](build-knowledge-base-procedure).

## Step 2: declare the search tool

Save this file as `app.py`. It opens the store once, and each call reuses it. The name of the function, its description and its types tell the model when and how to call it, so describe your own documents there.

::: code-group

```python [LangChain]
from langchain_core.tools import tool

from duckdb_vectors import VectorStore, format_context

store = VectorStore(db_path="vectors.duckdb")

@tool
def search(query: str, top_k: int = 5) -> str:
    """Search the documents of the team, and return the best passages."""
    return format_context(store.query(query, top_k=top_k))
```

```python [LangGraph]
from typing import TypedDict

from duckdb_vectors import VectorStore, format_context

store = VectorStore(db_path="vectors.duckdb")

class State(TypedDict):
    question: str
    context: str
    answer: str

def retrieve(state: State) -> dict:
    hits = store.query(state["question"], top_k=5)
    return {"context": format_context(hits)}
```

```python [Strands Agents]
from strands import tool

from duckdb_vectors import VectorStore, format_context

store = VectorStore(db_path="vectors.duckdb")

@tool
def search(query: str, top_k: int = 5) -> str:
    """Search the documents of the team, and return the best passages.

    Args:
        query: The question to search for.
        top_k: How many passages to return.
    """
    return format_context(store.query(query, top_k=top_k))
```

```python [Pydantic AI]
from pydantic_ai import Agent

from duckdb_vectors import VectorStore, format_context

store = VectorStore(db_path="vectors.duckdb")
agent = Agent("openai:gpt-4o-mini")

@agent.tool_plain
def search(query: str, top_k: int = 5) -> str:
    """Search the documents of the team, and return the best passages.

    Args:
        query: The question to search for.
        top_k: How many passages to return.
    """
    return format_context(store.query(query, top_k=top_k))
```

```python [Hermes]
# ~/.hermes/plugins/duckdb-vectors/__init__.py
import json

from duckdb_vectors import VectorStore, format_context

store = VectorStore(db_path="/absolute/path/to/vectors.duckdb")

SCHEMA = {
    "name": "search",
    "description": "Search the documents of the team.",
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The question."},
            "top_k": {"type": "integer", "description": "How many passages."},
        },
        "required": ["query"],
    },
}

def handle_search(params, **kwargs):
    hits = store.query(params["query"], top_k=params.get("top_k", 5))
    return json.dumps({"success": True, "passages": format_context(hits)})

def register(ctx):
    ctx.register_tool(
        name="search",
        toolset="duckdb_vectors",
        schema=SCHEMA,
        handler=handle_search,
    )
```

:::

`format_context` numbers the passages, gives the document of each one, and asks the model to cite them. To build your own text, use the [fields of a result](python-api-reference#results). To search only some documents, pass a [filter](filters-reference).

- __LangGraph__ needs no tool here: a node of the graph searches for each question, and writes the passages in the state.
- __Hermes__ loads a plugin, which is a folder. Next to `__init__.py`, add a `plugin.yaml` file with three lines: `name: duckdb-vectors`, `version: "1.0"` and a `description`.

## Step 3: run the agent

Add these lines to `app.py`, and ask a question that your documents answer:

::: code-group

```python [LangChain]
from langchain.agents import create_agent

if __name__ == "__main__":
    agent = create_agent(model="openai:gpt-4o-mini", tools=[search])
    question = {"role": "user", "content": "How do we roll back a release?"}
    result = agent.invoke({"messages": [question]})
    print(result["messages"][-1].content)
```

```python [LangGraph]
from langchain.chat_models import init_chat_model
from langgraph.graph import START, StateGraph

def generate(state: State) -> dict:
    model = init_chat_model("openai:gpt-4o-mini")
    prompt = f"{state['context']}\n\nQuestion: {state['question']}"
    return {"answer": model.invoke(prompt).content}

builder = StateGraph(State)
builder.add_node("retrieve", retrieve)
builder.add_node("generate", generate)
builder.add_edge(START, "retrieve")
builder.add_edge("retrieve", "generate")
graph = builder.compile()

if __name__ == "__main__":
    print(graph.invoke({"question": "How do we roll back a release?"})["answer"])
```

```python [Strands Agents]
from strands import Agent

if __name__ == "__main__":
    agent = Agent(tools=[search])
    print(agent("How do we roll back a release?"))
```

```python [Pydantic AI]
if __name__ == "__main__":
    print(agent.run_sync("How do we roll back a release?").output)
```

```shell [Hermes]
$ hermes plugins enable duckdb-vectors
$ hermes
```

:::

## Verify the search on its own

When an answer is wrong, first look at what the search returns, without the model:

```shell
$ duckdb-vectors search "How do we roll back a release?" --database vectors.duckdb
```

If the right passage is missing, [the troubleshooting procedure](troubleshoot-retrieval-procedure) finds the cause. If it is there, the problem is in the prompt or in the model.

## LangChain vector store

When your pipeline already uses the vector stores of LangChain, take the adapter instead of a tool:

```shell
$ pip install "duckdb-vectors[langchain]"
```

```python
from duckdb_vectors import VectorStore
from duckdb_vectors.integrations.langchain import DuckDBVectorsStore

store = VectorStore(db_path="vectors.duckdb")
vectorstore = DuckDBVectorsStore(store=store)
vectorstore.add_texts(["Agents search their own documents."], ids=["a"], locator="memory://notes")
documents = vectorstore.similarity_search("documents", k=3)
store.close()
```

It has `add_texts`, `similarity_search`, `similarity_search_with_score`, `similarity_search_by_vector`, `get_by_ids` and `delete`, and accepts `filter=`. The model is the one of the `VectorStore`: the `Embeddings` object given to `from_texts` is ignored.

## The MCP alternative

Your framework can also start the [MCP server](mcp-reference) and discover all its tools, not only `search`. Choose it when the model should list, count and read documents too. The [comparison of the surfaces](connect-guide#which-one-should-i-use) gives the cost in time. Use an absolute path for the database.

::: code-group

```python [LangChain, LangGraph]
# pip install langchain-mcp-adapters
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient(
    {
        "duckdb-vectors": {
            "command": "duckdb-vectors",
            "args": ["mcp"],
            "transport": "stdio",
            "env": {"DUCKDB_VECTORS_DATABASE": "/absolute/path/to/vectors.duckdb"},
        }
    }
)
tools = await client.get_tools()  # for create_agent, or a LangGraph ToolNode
```

```python [Strands Agents]
from mcp import StdioServerParameters, stdio_client
from strands import Agent
from strands.tools.mcp import MCPClient

server = StdioServerParameters(
    command="duckdb-vectors",
    args=["mcp"],
    env={"DUCKDB_VECTORS_DATABASE": "/absolute/path/to/vectors.duckdb"},
)
mcp = MCPClient(lambda: stdio_client(server))
with mcp:
    agent = Agent(tools=mcp.list_tools_sync())
    print(agent("How do we roll back a release?"))
```

```python [Pydantic AI]
from pydantic_ai import Agent
from pydantic_ai.mcp import MCPServerStdio

server = MCPServerStdio(
    command="duckdb-vectors",
    args=["mcp"],
    env={"DUCKDB_VECTORS_DATABASE": "/absolute/path/to/vectors.duckdb"},
)
agent = Agent("openai:gpt-4o-mini", toolsets=[server])
```

```yaml [Hermes]
# ~/.hermes/config.yaml
mcp_servers:
  duckdb-vectors:
    command: duckdb-vectors
    args: ["mcp"]
    env:
      DUCKDB_VECTORS_DATABASE: /absolute/path/to/vectors.duckdb
```

:::

## n8n

The official image of [n8n](https://docs.n8n.io/) has no Python, so the search runs beside it and answers over HTTP. After step 1, start the server:

```shell
$ export DUCKDB_VECTORS_DATABASE="$PWD/vectors.duckdb"
$ export DUCKDB_VECTORS_ALLOWED_HOSTS="127.0.0.1:*,localhost:*,host.docker.internal:*"
$ duckdb-vectors mcp --http --port 8765
```

The second line lets n8n connect from Docker Desktop, where your machine is named `host.docker.internal`. You do not need it when n8n runs directly on your machine. There is no authentication: any program on this machine that reaches the port can search the index. See [Serve over HTTP](mcp-reference#serve-over-http).

Check that the server answers:

```shell
$ curl -s http://127.0.0.1:8765/health
{"status":"ok"}
```

Then add an __MCP Client__ node after the trigger:

| Field | Value |
| --- | --- |
| Server Transport | HTTP Streamable |
| MCP Endpoint URL | `http://host.docker.internal:8765/mcp`, or `http://127.0.0.1:8765/mcp` when n8n is not in a container |
| Authentication | None |
| Tool | `search` |
| Input Mode | JSON |
| JSON | `{"query": "How do we roll back a release?", "top_k": 5}` |

Replace the text of `query` with an expression that reads the question from your trigger, and give the passages to an LLM node. To let a model decide when to search, give an AI Agent node the __MCP Client Tool__ node with the same address.

## What was tested?

| Example | Status |
| --- | --- |
| LangChain tool, LangChain vector store, Hermes handler | Run on a real index, without a model |
| LangGraph graph | Run on a real index, with a stand-in for the model |
| n8n MCP Client node | Run with n8n 3.6.8 in Docker Desktop on macOS |
| Strands Agents, Pydantic AI, the answers of a real model, the MCP alternatives, the AI Agent node of n8n, and n8n in Docker on Linux | __Not run__ |

These frameworks change often. If an example fails, [open an issue](https://github.com/bernard357/duckdb-vectors/issues) with the version that you use. On Linux, a container reaches the server of its host only with `--network host`.

## Next steps

- [Your first agent](containerized-agent-guide): put the agent and its index in one container image.
- [AWS Bedrock AgentCore](aws-bedrock-agentcore-guide): deploy a Strands agent.
- [Python API](python-api-reference): all the arguments of `query`.
