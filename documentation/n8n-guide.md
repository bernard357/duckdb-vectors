---
description: "Give an n8n workflow the search of duckdb-vectors, over HTTP."
level: intermediate
time: 15 minutes
path: MCP
---

# n8n

Wire an [n8n](https://docs.n8n.io/) workflow to [`duckdb-vectors`](https://pypi.org/project/duckdb-vectors/).
The official n8n image has no Python, so the package runs next to n8n rather
than inside it: `duckdb-vectors mcp --http` serves the index on your machine,
and n8n calls it with its own MCP Client node.

## What you will build

A workflow whose MCP Client node calls the `search` tool with the incoming
question, and passes the ranked chunks to the next node, an LLM node that
answers from them.

```mermaid
flowchart LR
    Trigger[question] --> Client[MCP Client node]
    Client -->|HTTP| MCP[duckdb-vectors mcp --http]
    MCP --> DB[(vectors.duckdb)]
    Client -->|ranked chunks| Model[LLM node]
    Model -->|grounded answer| Out[response]
```

## Step 1: build the index

<!--@include: ./_include-install.md-->

<!--@include: ./_include-build-index.md-->

## Step 2: serve it over HTTP

The server listens on the loopback address only. When n8n runs in Docker
Desktop, it reaches your machine under the name `host.docker.internal`, which
the server refuses unless you allow it:

```shell
$ export DUCKDB_VECTORS_DATABASE="$PWD/vectors.duckdb"
$ export DUCKDB_VECTORS_ALLOWED_HOSTS="127.0.0.1:*,localhost:*,host.docker.internal:*"
$ duckdb-vectors mcp --http --port 8765
```

When n8n runs directly on your machine, the second line is not needed.

There is no authentication: any program of this machine that reaches the port
can search the index. See [Serve over HTTP](mcp-reference#serve-over-http).

## Step 3: add the MCP Client node

Add an __MCP Client__ node after the trigger, with these values:

| Field | Value |
| --- | --- |
| Server Transport | HTTP Streamable |
| MCP Endpoint URL | `http://host.docker.internal:8765/mcp`, or `http://127.0.0.1:8765/mcp` when n8n is not in a container |
| Authentication | None |
| Tool | `search` |
| Input Mode | JSON |
| JSON | `{"query": "how is a search answered?", "top_k": 5}` |

Replace the text of `query` with an expression that reads the question from
your trigger. The [MCP reference](mcp-reference) describes the result: each
chunk has its `text`, its `title` and the `locator` of its document.

## Step 4: ground the answer

Feed the chunks to an LLM node as context, and ask the model to answer the
question from them. To let a model decide when to search, give an AI Agent node
the __MCP Client Tool__ node with the same endpoint.

## Verify the server

Check that the server answers before you run the workflow:

```shell
$ curl -s http://127.0.0.1:8765/health
{"status":"ok"}
```

## What was tested?

The MCP Client node was run with n8n 3.6.8 in Docker Desktop on macOS. The AI
Agent route and Docker on Linux were not. On Linux, a container reaches the
loopback address of its host only with `--network host`.

## Next steps

- The [Connect overview](connect-guide) compares the SDK and the MCP paths.
- To ship an image that carries both an agent and a frozen index, follow the
  [containerized agent guide](containerized-agent-guide.md).
