---
description: "Give your agent your documents, your code and a memory, in one DuckDB file with no database server to run: local RAG, air-gapped knowledge bases and agent memory."
layout: home
title: duckdb-vectors

hero:
  name: duckdb-vectors
  text: Give your agent your documents, your code and a memory.
  tagline: "A frugal knowledge tool for your laptop, for an autonomous agent, or in a web page. Powered by DuckDB and embeddings."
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
  - title: Search your own files
    details: Ask your coding agent about years of documents, and get the answer with its source. The index stays on your machine.
    link: /manage-knowledge-with-agent-procedure
    linkText: Manage knowledge with an agent
  - title: Understand a legacy system
    details: Explore old code with its specifications and mails, name its parts, and keep what you learn.
    link: /index-code-base-procedure
    linkText: Index a code base
  - title: Build an agent that knows its job
    details: Pack your documents with your agent, in a container or on a small board (preview). It answers with no database server to run.
    link: /package-folder-for-rag-procedure
    linkText: Package a folder
  - title: Put an agent in a web page
    details: Publish your documents as a static site that answers in the browser of the visitor. Search works today, the agent is a preview.
    link: /typescript-sdk-guide
    linkText: Search in a web page
---

![Four use cases, each with one DuckDB file. Search your own files: a coding agent and your documents, on your laptop. Understand a legacy system: a coding agent with code, specifications and mails, on your laptop or in a closed network. Build an agent that knows its job: your agent and your documents, in a container or on a small board (preview). Put an agent in a web page: a search in your documents, in the browser of the visitor, with the agent in preview.](media/use-cases.excalidraw.png)

Two parts are in preview: the agent [on a small board](https://github.com/bernard357/duckdb-vectors/issues/198) and the agent [in a web page](https://github.com/bernard357/duckdb-vectors/issues/199).

## Start with your coding agent

Add this MCP server to Claude Code, Cursor, Copilot, Codex or [another coding agent](coding-agents-guide), with the path of your folder:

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

Then ask a question about your documents, and ask for the source. The server indexes the folder when your agent starts it. The index stays on your machine, and the passages that the agent reads go to its language model.

You can also use the [command line](cli-reference), [Python](python-api-reference) or [TypeScript](typescript-api-reference): [one table](connect-guide#what-can-each-surface-do) says what each can do.

## Pick your door

- __Try it.__ Get a cited answer in your coding agent in five minutes, [with Python](quickstart-tutorial) or [on Windows, offline](windows-offline-tutorial).
- __Decide.__ [Is it for me?](fit-workbook), [how it compares](comparison-workbook), the [design decisions](design-decisions-workbook), and what to know to [run in production](production-workbook).
- __Keep a memory.__ [Give a memory to your agents](setup-agent-memory-procedure): notes that stay on your machine.
- __Work with no network.__ [Prepare an air-gapped machine](setup-air-gapped-procedure). The language model of your agent has to be local too.
- __Improve.__ [Refresh the documents](refresh-documents-procedure), [share them safely](confidential-content-procedure), and [fix wrong passages](troubleshoot-retrieval-procedure).
