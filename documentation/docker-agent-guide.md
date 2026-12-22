---
description: "Wire a Docker Agent to duckdb-vectors through its MCP tools."
level: intermediate
time: 20 minutes
path: MCP
---

# Docker Agent

Wire an agent running on [Docker Agent](https://docs.docker.com/ai/docker-agent/) to [`duckdb-vectors`](https://pypi.org/project/duckdb-vectors/) through the Model Context Protocol (MCP). Docker Agent spawns `duckdb-vectors mcp` as a local subprocess and calls its `search` tool over stdio — no bespoke glue, no external vector service.

This is the __integrate into an existing agent runtime__ path. It is complementary to the [containerized agent guide](containerized-agent-guide.md), which bakes a self-contained image that embeds both the retrieval code and a frozen index. Here, Docker Agent owns the agent loop and the model, and `duckdb-vectors` plugs in as one retrieval tool.

## What is Docker Agent?

Docker Agent (the `cagent` multi-agent runtime) runs agents defined in a YAML file: an agent references a model and a set of __toolsets__. One toolset type is `mcp` — it connects the agent to any MCP server. The __local-stdio__ flavour runs the server as a subprocess identified by a `command` and `args`, and talks to it over stdin/stdout. That is exactly how an MCP client is meant to spawn `duckdb-vectors mcp`.

```mermaid
flowchart LR
    User[question] --> Agent[Docker Agent]
    Agent -->|spawn: duckdb-vectors mcp| MCP[MCP stdio server]
    MCP --> DB[(vectors.duckdb)]
    MCP -->|ranked chunks| Agent
    Agent -->|grounded answer| User
```

## The tools exposed

The configuration below lets the agent call four of the tools of `duckdb-vectors mcp`:

- __`describe_database`__ tells what the index covers: its title, its numbers of documents and chunks, its largest folders and topics, and the embedding model.
- __`search`__ takes a question and returns the best passages, each with its text, its `locator`, its title and its score.
- __`list_documents`__ returns every document that matches a filter, page by page.
- __`read_document`__ returns the text of one document, to quote it exactly.

The [MCP reference](mcp-reference) describes the others. Add their names to `tools:` to offer them, or drop the key to offer them all. No tool changes your documents. A server started with `--index FOLDER`, or with a manifest that names its `pages`, also has an `index` tool, which indexes that folder again; a baked index is served without it.

At the `initialize` handshake, the server also gives the title and the description of the knowledge base, and tells which tool answers which question.

## The Docker Agent configuration

The local-stdio `mcp` toolset accepts `command`, `args`, `tools`, `env`, and `working_dir` (verified against the [Docker Agent MCP tool reference](https://docs.docker.com/ai/docker-agent/tools/mcp/)). Point `command` at `duckdb-vectors`, pass `mcp` as the argument, and set the index location through `env`:

```yaml
version: "15"

models:
  claude:
    provider: anthropic
    model: claude-sonnet-4-6

agents:
  root:
    model: claude
    description: Answers questions about duckdb-vectors from a baked index.
    instruction: |
      You answer questions about duckdb-vectors.
      Always call the `search` tool to retrieve relevant documentation chunks
      before answering, and ground your answer in the returned text. Use the
      `describe_database` tool when asked what the index contains, and
      `list_documents` when asked for every document that matches.
    toolsets:
      - type: mcp
        command: duckdb-vectors
        args: ["mcp"]
        tools: ["describe_database", "search", "list_documents", "read_document"]
        env:
          DUCKDB_VECTORS_DATABASE: ${env.DUCKDB_VECTORS_DATABASE}
```

The runnable config and a companion README live in [`fixtures/docker-agent/`](https://github.com/bernard357/duckdb-vectors/blob/main/fixtures/docker-agent/agent.yaml).

## What do you need?

<!--@include: ./_include-install.md-->

## Step 1: build an index

Point the CLI at a folder of markdown to produce a single DuckDB file. Here we index this project's own documentation:

```shell
$ duckdb-vectors index ./documentation --database vectors.duckdb
Indexed 13 files, 98 chunks (98 embedded, 0 reused, 0 pruned).
```

The counts reflect this repository at the time of writing; yours will differ. The first run downloads the fastembed model; later runs reuse the cache.

## Step 2: point the YAML at the index

Docker Agent reads the index path from the environment variable referenced in the config. Export it to the absolute path of the file you just built:

```shell
$ export DUCKDB_VECTORS_DATABASE="$PWD/vectors.duckdb"
```

## Step 3: run the agent and ask a question

```shell
$ docker agent run fixtures/docker-agent/agent.yaml "how is a search answered?"
```

Docker Agent spawns `duckdb-vectors mcp`, the agent calls the `search` tool, and the model grounds its answer in the returned chunks. Ask what the index holds to exercise the `describe_database` tool:

```shell
$ docker agent run fixtures/docker-agent/agent.yaml "what does the index contain?"
```

## Verify the server on its own

You can confirm the server starts and registers its tools without a client:

```shell
$ duckdb-vectors mcp --help
```

A full session needs an MCP client to drive the stdio handshake; Docker Agent is that client.

## Next steps

- To ship a self-contained image that carries both the agent and a frozen index, follow the [containerized agent guide](containerized-agent-guide.md).
- The same `duckdb-vectors mcp` command works with any MCP client — Claude Desktop, Claude Code, and Cursor all spawn local-stdio servers the same way.
