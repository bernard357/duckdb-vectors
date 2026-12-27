---
description: "What duckdb-vectors does and the ideas behind it, defined once: chunks, embeddings, hybrid search, the two ways to fill an index, and a glossary."
---
# Core concepts

`duckdb-vectors` answers a question with passages of your documents. You give it a folder, it writes one file, and it returns the passages most likely to hold the answer, ranked, in tens of milliseconds. It stops there: your agent, or the framework around it, writes the answer.

This page defines the ideas and the words that the other pages use. To see them at work, follow the [five-minute quickstart](quickstart-tutorial).

## How does it fit together?

```mermaid
flowchart LR
    subgraph build[When you index]
        Docs[your documents] --> Chunks[chunks]
        Chunks --> DB[(vectors.duckdb)]
    end
    subgraph run[When the agent asks]
        Q[question] --> Store[search]
        DB --> Store
        Store --> Hits[ranked chunks]
    end
```

Indexing cuts each document into chunks, embeds them and writes them to the file. A search embeds the question, ranks the chunks in two ways, merges the two rankings and returns the best chunks with their sources. With the default model, both happen on your machine. [Run in production](production-workbook#what-leaves-the-machine) lists what still uses the network.

## One file, one index

An index is a single DuckDB file, `vectors.duckdb` by default. It holds everything that search needs: the text of the chunks, their metadata and their embeddings. There is no server to run. Copy the file, and you have copied the index. Bake it into a container image, and the agent carries its knowledge base with it.

## Chunks and metadata

Indexing reads your files and splits them into chunks. A chunk is a passage of text, small enough to be a useful answer, such as one section of a Markdown page or one page of a PDF. Each chunk keeps its source file, its title and its metadata. The metadata comes from the front matter of the page, for example `kind: policy`, and is returned with every hit. You can also use it to filter a search.

## Embeddings and model choice

An embedding is a list of numbers that places a chunk, or a question, on a map of meaning. Chunks that talk about the same thing land close together, even when they share no word. The embedding model draws that map. The default model is small, runs on your machine and works offline, so the index stays compact and the first search needs no account. A larger local model, a model from Hugging Face or a cloud model trade speed and file size for relevance. Choose the model by name when you index, and use the same one when you search. The database records the model, and refuses a search with another one. The [embedders reference](embedders-reference) lists the choices.

## Hybrid search

A search runs two methods, then merges their results.

- __By meaning.__ The question is embedded, and the closest chunks win. This finds a paraphrase.
- __By exact token.__ A keyword search, called BM25, finds chunks that contain the very same words. It does not stem words and does not know any language, so acronyms, codes and identifiers match as written. A word is a run of letters and digits: `E404` finds `E404`, and neither `E500` nor `404`. Punctuation cuts words, so `ISO-9001` is searched as `ISO` and `9001`, and a passage with both ranks first.

Each method ranks the chunks. The two rankings are fused by rank, with Reciprocal Rank Fusion, so that a chunk that both methods like rises to the top. Every hit carries its score, and the rank that each method gave it. The reasons for these choices are in [Design decisions](design-decisions-workbook).

## Build then freeze, or append at runtime

There are two ways to fill an index.

- __Build then freeze.__ Index a folder when you build, then only query it when the agent runs. A file that the process cannot write is opened read-only, with no setting. This suits a corpus that changes at each release. See [Set up a RAG agent](build-knowledge-base-procedure).
- __Runtime append.__ Open the store for writing when the agent starts, and add items, for example a registry of tools or skills. See [Search over skills](setup-skills-search-procedure).

A DuckDB file has a single writer, so keep writes to one process. While a file can be written, processes take turns to open it. A read-only file is read by all of them at the same time. See [Can I run several replicas?](production-workbook#can-i-run-several-replicas)

## SDK, CLI and MCP

The same index answers through three doors.

- __The SDK.__ `VectorStore` is the Python class that your harness calls. Use it when your code owns the agent.
- __The CLI.__ The `duckdb-vectors` command has the verbs `index`, `status` and `search`, among others. Use it to build an index and to check it by hand.
- __MCP.__ `duckdb-vectors mcp` serves tools to search, list, count and read the same index over the Model Context Protocol, on standard input and output or over HTTP; the [MCP reference](mcp-reference) lists them all. Use it when an editor or an agent runtime launches the server for you.

## Where is each task explained?

| You want to | Read |
| --- | --- |
| Install, index and ask for the first time | [Try it in 5 minutes](quickstart-tutorial) |
| Choose, prepare and index documents | [Build a knowledge base](build-knowledge-base-procedure) |
| Know which files are read, and how they are cut | [Chunkers](chunkers-reference) |
| Choose a model | [Embedders](embedders-reference) |
| Keep the index up to date | [Refresh the index](refresh-documents-procedure) |
| Search from Python, with filters | [Python API](python-api-reference#query) |
| Rank with your own SQL | [Ranking SQL](ranking-sql-reference) |
| Connect an agent or an editor | [Connect to your agent or editor](connect-guide) |
| Fix wrong passages | [Troubleshoot wrong passages](troubleshoot-retrieval-procedure) |

## Glossary

- __Chunk__ — a passage of text, with its locator, title and metadata, that is indexed and returned as a unit.
- __Index__ — the DuckDB file that holds chunks, metadata and embeddings.
- __Embedding__ — a fixed-size list of numbers that represents the meaning of a text.
- __Hybrid search__ — a search that fuses a ranking by meaning with a ranking by exact token.
- __BM25__ — the keyword ranking that scores how well a chunk matches the words of the question.
- __RRF__ — Reciprocal Rank Fusion, the way two rankings are merged into one by rank.
- __DuckDB__ — an in-process analytical database engine that runs inside the Python process.
- __ARRAY__ — the DuckDB fixed-size list column type that stores an embedding, for example `FLOAT[256]` for 256 dimensions.
- __VSS__ — the DuckDB vector similarity search extension, with HNSW indexing. It is optional here.
- __FTS__ — the DuckDB full-text search extension that provides BM25 scoring.
- __markdown extension__ — a DuckDB community extension that parses Markdown into SQL rows.
- __Front matter__ — the block of key-value pairs at the top of a Markdown page. It becomes the metadata of the chunks.
- __Harness__ — the agent framework or runtime that calls the search.
- __MCP__ — the Model Context Protocol, which lets a client call tools served by another process.

## Next steps

- [Try it in 5 minutes](quickstart-tutorial): index three pages and search them.
- [Is it for me?](fit-workbook): the decision, in a few minutes.
- [Design decisions](design-decisions-workbook): why it works this way.
