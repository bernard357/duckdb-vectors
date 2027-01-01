---
description: "Give OpenClaw or Hermes your documents and a memory of notes, through the MCP server of duckdb-vectors."
level: intermediate
time: 20 minutes
path: MCP
---

# Give your knowledge to OpenClaw or Hermes

[OpenClaw](https://docs.openclaw.ai/) and [Hermes](https://hermesagent.com/docs/) are agents that run on your machine and answer in a terminal or in your chat channels. Here you connect one of them to a knowledge base: it searches your documents, and keeps notes that you can read and correct.

## What do you need?

- OpenClaw or Hermes, installed and connected to a model.
- A knowledge base with a memory: follow step 1 of [Give a memory to an agent](setup-agent-memory-procedure#step-1-turn-the-memory-on).
- The full path of its manifest. The examples use `/home/you/project/.duckdb-vectors.yaml`.
- The command `duckdb-vectors`, installed for the user who runs the agent.

## Step 1: add the server

Both agents can show a part of the tools only. These six are enough to search, to quote and to keep notes:

::: code-group

```shell [OpenClaw]
$ openclaw mcp add kb \
    --arg=--manifest --arg=/home/you/project/.duckdb-vectors.yaml --arg=mcp \
    --include describe_database,search,list_chunks,read_document,recall,remember \
    --command duckdb-vectors
```

```yaml [Hermes]
# ~/.hermes/config.yaml
mcp_servers:
  kb:
    command: duckdb-vectors
    args: ["--manifest", "/home/you/project/.duckdb-vectors.yaml", "mcp"]
    tools:
      include:
        - describe_database
        - search
        - list_chunks
        - read_document
        - recall
        - remember
      resources: false
      prompts: false
```

:::

To organise documents with the agent, add the other [tools](mcp-reference) that you need.

## Step 2: check the connection

::: code-group

```shell [OpenClaw]
$ openclaw mcp probe kb
```

```shell [Hermes]
$ hermes mcp test kb
```

:::

Do not skip this step. When the server cannot start, for example because of a wrong path, OpenClaw answers as usual, without the tools. Stop the OpenClaw Gateway before `probe`, and start it again after.

## Step 3: tell the agent when to use it

This step matters more than it seems. To save room, both agents hide the tools of MCP servers behind a search, and show the model only the first words of each description. OpenClaw gives the instructions of our server only when the model asks for the details of a tool, and Hermes does not give them at all.

So write the rule where both agents always read it, in `AGENTS.md`. For OpenClaw, this file is in the workspace of the agent, `~/.openclaw/workspace` by default. For Hermes, it is in the folder where you start it.

```markdown
# Knowledge and memory

The MCP server `kb` has the documents and the notes of this project.

- Before you answer about the project, call its tool `recall`, then `search`.
- As soon as a person tells a decision, a correction or a lasting preference,
  even in passing, keep it with its tool `remember`, and not in your own memory.
```

The last words are there because both agents also have a memory of their own. Without them, a note can go to the wrong place.

## Step 4: try it

1. Ask a question that your documents answer. The answer names the document.
2. Say a decision in passing: "We move the refund window to 30 days, because support loses too much time on exceptions. Write the email to customers."
3. Look for the new note in the folder `memory` of your pages.
4. Start a new session, and ask why the refund window changed.

If the note is missing, look in the memory of the agent itself: `~/.hermes/memories` for Hermes, the workspace for OpenClaw.

## Can both agents share one memory?

Yes. Each one starts its own server on the same manifest, and the servers take turns to write. Two conditions:

- __The same user.__ The notes belong to the user who wrote them. In the official images, OpenClaw runs as user 1000 and Hermes as user 10000, so Hermes cannot write next to OpenClaw. Start the Hermes container with `-e HERMES_UID=1000 -e HERMES_GID=1000`.
- __A local disk, or a Docker volume.__ A network folder does not always respect the locks.

## Does it work offline?

The server does, once the machine is [prepared](setup-air-gapped-procedure). Without the two DuckDB extensions, a Markdown page is reported as "could not be read", even if the page is correct. The model of the agent is another matter: with a model in the cloud, the passages that the agent reads leave your machine.

## What was tested?

On 1 January 2027, with OpenClaw 2026.12.27 and Hermes 1.1.3, in their official images on Linux arm64:

| Check | Status |
| --- | --- |
| Connection, list of six tools, search, `recall` and `remember` | Run, with scripted calls in place of a model |
| `AGENTS.md` reaches the model | Run, by reading the requests to the model |
| Both agents write 6 notes each at the same time, as the same user | Run: 12 notes kept, and both agents read them all |
| `HERMES_UID`, the Gateway, the chat channels | __Not run__: from the documentation of the agents |
| How often a real model finds a document, or keeps a note | __Not measured__ |

These agents change often. If a step fails, [open an issue](https://github.com/bernard357/duckdb-vectors/issues) with the version that you use.

## Next steps

- [Give a memory to an agent](setup-agent-memory-procedure): review, correct and undo the notes.
- [MCP server](mcp-reference): all the tools and settings.
