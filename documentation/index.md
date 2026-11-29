---
description: "A frugal, embeddable semantic-search building block for agentic systems, with hybrid vector and exact-token search over a local DuckDB file and no external vector database."
layout: home
title: duckdb-vectors

hero:
  name: duckdb-vectors
  text: Semantic search for agents, in one DuckDB file
  tagline: Hybrid search by meaning and exact token, in tens of milliseconds, with no vector database to run.
  image:
    src: /duckdb-vectors.excalidraw.png
    alt: Two ways to add semantic search to an agent. The usual external vector database needs a network round trip. A DuckDB file baked into the agent's own container does not.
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

Install the package, index a folder, and search it:

::: code-group

```shell [CLI]
$ pip install duckdb-vectors
$ duckdb-vectors index ./docs
$ duckdb-vectors report
$ duckdb-vectors search "my question"
```

```python [Python]
from duckdb_vectors import VectorStore

store = VectorStore()
for hit in store.query("my question", top_k=3):
    print(hit.score, hit.chunk.source, hit.chunk.text)
```

:::

## Pick your path

- __Try it.__ Follow the [five-minute quickstart](quickstart-tutorial), which builds its own tiny corpus.
- __Understand it.__ Read the [core concepts](concepts-workbook), then the [user guide](duckdb-vectors-guide) and the [architecture](duckdb-vectors-primitive).
- __Connect it.__ Wire it to [Docker Agent](docker-agent-guide), [LangChain](langchain-guide), [LangGraph](langgraph-guide), [Strands Agents](strands-agent-guide), [n8n](n8n-guide), or your editor with the [Kilo Code](setup-kilo-code-knowledge-base-procedure), [Kiro](setup-kiro-knowledge-base-procedure) and [OpenCode](setup-opencode-knowledge-base-procedure) procedures.
- __Build with it.__ Follow a recipe: [answer questions over a Markdown folder](setup-rag-procedure), [chat with an LLM wiki](setup-llm-wiki-to-rag-procedure) or [let an agent pick its skills](setup-skills-search-procedure).
- __Deploy it.__ Package it with [Your first agent](containerized-agent-guide), then go to [AWS Lambda](aws-lambda-guide) or [Bedrock AgentCore](aws-bedrock-agentcore-guide).
- __Share it.__ Copy pitches, facts and badges from the [communication kit](communication-kit).

Not sure it fits your corpus? [Is it for me?](fit-workbook) names the boundary, with the alternatives.
