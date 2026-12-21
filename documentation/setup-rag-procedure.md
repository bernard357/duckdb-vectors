---
description: "Add a local knowledge base to your agent by indexing a Markdown folder with duckdb-vectors."
level: beginner
time: 20 minutes
path: SDK
---

# Add a local knowledge base to your agent

Here we build an answering machine over your own documents with [`duckdb-vectors`](https://pypi.org/project/duckdb-vectors/). Follow the steps in order; each is a concrete action you can replay.

## Step 1: get chunkable documents

Indexing uses the composite chunker by default, dispatching each file to the
registered chunker claiming its MIME type. The markdown chunker is one
registered chunker: it splits markdown on headings. The common formats are read
as they are; the [chunkers reference](chunkers-reference) lists them:

- Already markdown (documentation, wikis, READMEs): use as-is.
- HTML pages: read by the HTML chunker, which drops menus and footers.
- PDFs and scans: handled directly by the PDF chunker (per-page text with a
  local OCR fallback), so no manual markdown conversion is required.
- Word, Excel, PowerPoint and OpenDocument files: read by the office chunker.
- Any other format: convert it to markdown first.

Aim for documents with clear headings and sections of roughly a few hundred
words — that granularity embeds well and keeps retrieved chunks focused.

## Step 2: gather them in one place

Collect the files in a single folder, with sub-folders if you like, that will
be the index input:

```text
documentation/
  getting-started.md
  architecture.md
  faq/billing.md
```

The source can be a local folder, an S3 prefix synced down, a git checkout, or
a wiki export. `duckdb-vectors` only needs files on disk when indexing runs.

## Step 3: chunk and index

Index the folder into a DuckDB file. Choose a chunking strategy and an
embedding backend:

```shell
$ duckdb-vectors index ./documentation --recursive --embeddings local:minishlab/potion-multilingual-128M
```

- __Chunking options.__ Indexing dispatches each file through the composite
  chunker to the registered chunker claiming its MIME type; the `MarkdownChunker`
  splits markdown on headings and windows long sections to ~300 words, and the
  `PdfChunker` handles PDFs per page. Supply a custom `Chunker` (any object with
  `chunk(text, source)`) for other formats or sizes.
- __Embedding options.__ `local:minishlab/potion-multilingual-128M`
  (offline, 256-dim static multilingual) is the default and the minimum viable
  setup for real relevance; other `local:` tiers and `huggingface:<repo-id>` trade
  size for relevance, and `bedrock:titan` embeds through Bedrock. (`hashing` is a deterministic, dependency-free fixture for
  tests and CI, not for relevance.) Re-running the index only re-embeds changed
  chunks (ETag reuse) and prunes chunks for deleted files.

Confirm the result:

```shell
$ duckdb-vectors status
```

## Step 4: integrate in agentic software

Use the Python API against the local `.duckdb` file. Open it once
when the agent starts, retrieve per request, and hand the chunks to your LLM:

```python
from duckdb_vectors import VectorStore

store = VectorStore(db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M")


def answer(question: str) -> str:
    hits = store.query(question, top_k=5)
    context = "\n\n".join(f"[{h.chunk.locator}] {h.chunk.text}" for h in hits)
    # Pass `context` and `question` to your LLM call, then return its answer.
    return context
```

At this point you have a working RAG retrieval layer in python. The container that bundles it with the agent is the subject of the next guide.

## Next steps

- [Build a knowledge base](build-knowledge-base-procedure): prepare better content.
- [Connect to your agent or editor](connect-guide): the SDK and MCP routes.
- [Your first agent](containerized-agent-guide): package the agent and the database in one container.
- [AWS Lambda guide](aws-lambda-guide): ship a single-turn agent as a function.
- [AWS Bedrock AgentCore guide](aws-bedrock-agentcore-guide): run an agentic workload on a managed runtime.
