---
description: "A frugal, embeddable semantic-search building block for agentic systems, with hybrid vector and exact-token search over a local DuckDB file and no external vector database."
layout: home
title: duckdb-vectors

hero:
  name: duckdb-vectors
  text: Semantic search for agents, in one DuckDB file
  tagline: Hybrid search by meaning and exact token, in tens of milliseconds, with no vector database to run.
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
$ duckdb-vectors status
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
- __Connect your tool.__ Wire it to [Docker Agent](docker-agent-guide), [Hermes](hermes-guide), [LangChain](langchain-guide), [LangGraph](langgraph-guide), [n8n](n8n-guide), [Pydantic AI](pydantic-ai-guide), [Strands Agents](strands-agent-guide), or your editor with the [Kilo Code](setup-kilo-code-knowledge-base-procedure), [Kiro](setup-kiro-knowledge-base-procedure) and [OpenCode](setup-opencode-knowledge-base-procedure) procedures.
- __Search your data.__ [Add a local knowledge base to your agent](setup-rag-procedure), [chat with an LLM wiki](setup-llm-wiki-to-rag-procedure) or [let an agent pick its skills](setup-skills-search-procedure).
- __Build your knowledge base.__ [Build it](build-knowledge-base-procedure), [index Word and PowerPoint files](transcode-to-markdown-procedure), then [inspect it](inspect-knowledge-base-procedure) and [troubleshoot wrong passages](troubleshoot-retrieval-procedure).
- __Prepare retrieval annotations.__ Pick a method by symptom in the [annotations hub](annotations-workbook), and measure it with the [evaluation standard](evaluation-workbook).
- __Deploy your agent.__ Package it with [Your first agent](containerized-agent-guide), then go to [AWS Lambda](aws-lambda-guide), [Bedrock AgentCore](aws-bedrock-agentcore-guide) or [Kubernetes](agent-sandbox-kubernetes-guide).
- __Share it.__ Copy pitches, facts and badges from the [communication kit](communication-kit).

Not sure it fits your corpus? [Is it for me?](fit-workbook) names the boundary, and [Embedded search alternatives](embedded-search-alternatives-workbook) compares the engines.
