---
description: "What duckdb-vectors is, the problem it solves, and the concepts the rest of the documentation builds on."
---
# Introduction

*This page explains what `duckdb-vectors` is, the problem it solves, and the concepts the rest of the documentation assumes. It introduces no API, only the model.*

## What is `duckdb-vectors`?

`duckdb-vectors` is a **frugal, embeddable retrieval building block for
agents**. Give it a folder of documents and a question in plain language, and
it answers with the passages most likely to hold the answer, ranked, in tens
of milliseconds. Everything it knows lives in a single DuckDB file: the text
of the passages, their metadata and their embeddings.

It is not an agent framework, and it is not a vector database service. It does
retrieval only, storing, indexing and searching, and leaves generation and
orchestration to the harness around it. Three surfaces expose the same
retrieval: a Python SDK, a command-line interface, and an MCP server for
editors and agent runtimes.

## What problem does it solve?

The reflex answer to "my agent needs semantic search" is large: stand up a
vector database, run it as a service, wire the agent to it over the network,
then add credentials, monitoring and a bill. For a few thousand documents
that travel with one agent, that is a lot of machinery around a function
call.

Two smaller problems hide inside the same request:

- **Meaning alone is not enough.** A question phrased differently from the
  document finds nothing in a keyword index; an acronym, a product code or an
  identifier finds nothing in a pure vector index. An agent needs both.
- **The corpus must travel.** An agent is a container. Its knowledge should be
  an artifact inside that container, not a service somewhere else.

`duckdb-vectors` answers all three: one file instead of a service, a hybrid
ranking instead of one method, and a local call instead of a network hop.

## What are the key concepts?

Five concepts underpin everything in `duckdb-vectors`, and this documentation.

### 1. One file, one index

An index is a single DuckDB file, `vectors.duckdb` by default. It holds the
chunks, their metadata and their embeddings, and there is no server to run.
Copy the file, and you have copied the index. Bake it into a container image,
and the agent carries its knowledge base with it. See
[core concepts](concepts-workbook#one-file-one-index) for the vocabulary.

### 2. Chunks, metadata and embeddings

Indexing reads documents and splits them into **chunks**: passages small
enough to be a useful answer, such as one section of a Markdown page or one
page of a PDF. Each chunk keeps its source, its title and its metadata, taken
from the front matter of the page and returned with every hit.

An **embedding** is a list of numbers that places a chunk, or a question, on a
map of meaning: texts about the same thing land close together even when they
share no word. The embedding model draws that map. The default model is small,
runs on your machine and works offline; larger local models, Hugging Face
models and cloud models trade speed and file size for relevance. Index and
search with the same model; a search with another one is refused.

### 3. Hybrid search

A search runs two methods, then merges their results.

- **By meaning.** The question is embedded, and the closest chunks win. This
  finds a paraphrase.
- **By exact token.** A keyword search, BM25, finds chunks that contain the
  very same words. It does not stem and knows no language, so acronyms, codes
  and identifiers match as written.

Each method ranks the chunks, and the two rankings are fused by rank with
**Reciprocal Rank Fusion**: a chunk that both methods like rises to the top.
Every hit carries its score and the rank each method gave it.

### 4. Build then freeze, or append at runtime

There are two ways to fill an index.

- **Build then freeze.** Index a folder at build time, then open the file when
  the agent runs. This suits a corpus that changes at each release.
- **Runtime append.** Open the store for writing when the agent starts, and
  add items, for example a registry of tools or skills.

A DuckDB file has a single writer, so keep writes to one process. Any number
of readers can follow, one at a time.

### 5. SDK, CLI and MCP

The same index answers through three doors.

- **The SDK.** `VectorStore` is the Python class your harness calls, when your
  code owns the agent.
- **The CLI.** The `duckdb-vectors` command has the verbs `index`, `status`,
  `search` and `mcp`, among others, to build an index and check it by hand.
- **MCP.** `duckdb-vectors mcp` serves search and reporting tools over the
  Model Context Protocol, when an editor or an agent runtime launches the
  server for you.

## How does it fit together?

```mermaid
flowchart LR
    subgraph build[docker build]
        Docs[documentation/*.md] --> IndexBuild[index folder]
        IndexBuild --> DB[(vectors.duckdb)]
    end
    subgraph run[docker run]
        Q[search query] --> Store[VectorStore]
        DB --> Store
        Store --> Hits[ranked chunks]
    end
```

At build time, the indexer chunks each document, embeds the chunks and writes
them to the file. At run time, the store opens that file, embeds the question
once, ranks the chunks by vector distance and by BM25, fuses the two rankings
and returns the hits. Nothing leaves the process, unless you choose a cloud
embedding backend.

## Next steps

- **Want to run something immediately?** [Try it in 5 minutes](quickstart-tutorial) indexes three pages and searches them.
- **Want the vocabulary?** [Core concepts](concepts-workbook) defines every term used across the site.
- **Want the full workflow?** The [user guide](duckdb-vectors-guide) goes from content to a connected agent.
- **Want to know if it fits?** [Is it for me?](fit-workbook) names the boundary and compares the alternatives.
- **Want the internals?** [Architecture](duckdb-vectors-primitive) shows the building blocks and the design decisions.
