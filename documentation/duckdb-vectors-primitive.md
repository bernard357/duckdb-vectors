---
description: "How duckdb-vectors is built: its architecture, building blocks and extension points."
---
# Architecture

This page explains how `duckdb-vectors` is built: the architecture, the
building blocks it exposes, and the three surfaces you drive it through — the
Python SDK, the command-line interface, and an MCP server for agents.

## What is the container lifecycle?

A baked-in index makes the container self-contained: no external vector database, no network dependency at query time, and a reproducible artifact that is identical in every environment. The two ways to fill an index, build-then-freeze and runtime append, are explained in [core concepts](concepts-workbook#build-then-freeze-or-append-at-runtime).

Given a search query, the container returns the most
relevant chunks of text. 

```mermaid
flowchart LR
    subgraph build[docker build]
        Docs[documentation/*.md] --> IndexBuild[index folder]
        IndexBuild --> DB[(vectors.duckdb)]
    end
    subgraph run[docker run]
        Initialization[start] --> IndexStart[add items] --> Store[VectorStore]
        Q[search query] --> Store
        DB --> Store
        Store --> Hits[ranked chunks]
    end
```

The solution supports static and dynamic indexing:

- __Build-then-freeze__ — build the index at image-build time, and only
  query it at runtime. The container answers from a baked-in file with no
  external service. See the example [Setup a RAG agent](setup-rag-procedure.md).
- __Runtime append__ — open the store read-write at harness init and append a
  registry (for example a set of tools or skills), then search it. See
  the example [Search over skills](setup-skills-search-procedure.md).

## What is the architecture?

`duckdb-vectors` is a small retrieval building block. One DuckDB file is one
index. You put chunks of text (with metadata) into it, and you query it with a
natural-language string; it answers with ranked chunks in tens of
milliseconds. It does retrieval only — storing, indexing, searching — and
leaves generation and orchestration to the harness around it.

The whole component is a thin, deliberate layer over DuckDB:

```mermaid
flowchart TD
    CLI[CLI: index / report / search] --> Store
    App[Python harness: SDK] --> Store
    MCP[MCP server: stdio] --> Store
    Store[VectorStore] --> Chunker[Chunker]
    Store --> Embedder[Embedder registry]
    Embedder --> Fastembed[local: ONNX]
    Embedder --> HF[huggingface: HuggingFace ONNX]
    Embedder --> Bedrock[bedrock:titan]
    Embedder --> Hashing[hashing: tests only]
    Store --> DB[(DuckDB file)]
    DB --> Vec[vector scan: array_cosine_distance]
    DB --> FTS[BM25: match_bm25]
    Vec --> RRF[RRF fusion]
    FTS --> RRF
    RRF --> Results[ranked SearchResults]
```

## Which data architecture decisions were made?

A few deliberate choices shape how `duckdb-vectors` retrieves, and they are backed by measurement rather than assumption:

- __One DuckDB file is one index__, baked into the agent's container image — no external vector database and no network hop on the query path.
- __Indexes Markdown, PDF, HTML and office files out of the box__: a composite chunker dispatches each file by MIME type — Markdown is split on headings, PDF is read per page with a local OCR fallback for scanned pages — in one pass over a mixed folder (see [Chunkers](chunkers-reference)). Other formats are a small chunker extension point.
- __Hybrid retrieval__: a brute-force exact cosine scan (`array_cosine_distance` over a `FLOAT[256]` ARRAY column at the default dimension — the width follows the chosen embedding model) fused with a BM25 exact-token scan via Reciprocal Rank Fusion. The BM25 index is built without stemming or stopwords on purpose, for language-agnostic exact-token matching.
- __No ANN index by default__: the schema is HNSW-ready (a fixed-size ARRAY column), but the default path is brute force, because measurement shows HNSW is not worth the recall and persistence cost at the package's target scale.
- __Local embedding by default__ (offline, in-process); cloud embedding (Bedrock Titan) is opt-in.

Measured on a MacBook Pro M1 (2021): ~26 ms p50 retrieval over a 1,000-chunk index at the 256-dim default and ~105 ms over 100,000 chunks, fully in-process — versus a network round-trip for a hosted vector database. A first index of a 247-file documentation folder takes ~4 s, and a restart that finds nothing changed ~1 s. Model and dimension are the lever on both latency and storage: the static 256-dim default embeds the query in ~0.3 ms, while a larger `local:` tier or an `huggingface:` model (the loader now runs real models like Qwen3-Embedding and EmbeddingGemma) trades speed and file size for relevance. Index size, query and indexing times, MCP serving, the per-model ladder, the HNSW comparison, and the network-versus-in-process boundary are answered in the [performance workbook](performance-workbook).

## What are the building blocks?

Each block is small and replaceable. You can use the defaults or swap any one.

- __VectorStore__ — the SDK surface. One instance maps to one DuckDB file. It
  owns the schema, the write path (`put_vectors`, `add_texts`,
  `delete_vectors`), and the read path (`query`, `query_vectors`). It opens
  writable, for building and serving alike, and read-only when the file cannot
  be written.
- __Embedder registry__ — turns a backend string into an embedder.
  `local:<model>` (bundled ONNX) is the default — the minimum viable setup
  for users, defaulting to the 256-dim static multilingual
  `minishlab/potion-multilingual-128M`; `huggingface:<repo-id>` loads any Hugging Face
  ONNX repo (for example `huggingface:Qwen/Qwen3-Embedding-0.6B`); `bedrock:titan`
  embeds in the cloud; `hashing` is a deterministic, dependency-free fixture
  for tests and CI, not for relevance. Contributors add more with
  `register_embedder(name, factory)` without touching the core.
- __Chunker__ — splits a source document into indexable chunks. Indexing
  defaults to the composite chunker, which dispatches each file to the
  registered chunker claiming its MIME type; the `MarkdownChunker` uses the
  DuckDB `markdown` extension to split markdown on headings, and the
  `PdfChunker` reads PDFs per page. Supply any object with a
  `chunk(text, source)` method to replace it.
- __Indexer__ — `index_folder` walks a folder and dispatches each file by MIME
  type to the chunker that claims it (markdown to the `MarkdownChunker`, PDF to
  the `PdfChunker`), chunks each file, and embeds only the chunks whose content
  changed since the last run (ETag reuse), then prunes chunks for files that
  disappeared.
- __CLI__ — a thin wrapper over the store and indexer: `index`, `status`,
  `search`, and `mcp` (serve retrieval to an agent, over stdio or HTTP).

## What is the data model?

The store keeps its content in one table, `chunks`, with a fixed-size embedding column:

| Column | Meaning |
| --- | --- |
| `chunk_id` | Stable key; re-indexing the same position upserts it |
| `text` | The chunk text, embedded and full-text indexed |
| `locator` | Document locator: `file://` for a file under the root, `memory://` for injected content |
| `position` | Ordinal of the chunk within its document |
| `title` | Heading breadcrumb, prepended context |
| `metadata` | JSON blob for arbitrary attributes |
| `etag` | Content fingerprint; unchanged etag skips re-embedding |
| `stamped_at` | When the row was last written |
| `embedding` | `FLOAT[dim]` ARRAY column (HNSW-ready) |

Keyword search runs on a DuckDB full-text (BM25) index over `text` and `title`. That index is a snapshot: a row written after it was built is invisible to keyword search, without any error. A second table, `index_state`, therefore records in the file whether the full-text index is current. Every write or delete marks it stale before the first row changes, and only a completed rebuild marks it current again. The rebuild runs once, when the writing store closes or on the first keyword search that finds the index stale, whichever comes first, in any process sharing the file. A writer that crashes mid-batch leaves the marker stale, so the next search repairs the index rather than silently missing matches. A database written before this table existed was rebuilt after every write and counts as current. A rebuild over 50,000 chunks takes about 0.09 s on a MacBook Pro M1 (2021).

The `Chunk` and `SearchResult` models are Pydantic classes; a `SearchResult` carries the chunk, the fused score, the per-signal ranks (`vector_rank`, `text_rank`) and the fragment, a readable `document-slug#N` alias of the chunk that the store fills from the index.

## What are the three surfaces?

The package serves the same retrieval through three surfaces. Each has its own reference page:

- The [Python API reference](python-api-reference) covers `VectorStore` and `index_folder`, for code that runs in-process.
- The [CLI reference](cli-reference) covers the `duckdb-vectors` verbs, for the shell and for build steps.
- The [MCP reference](mcp-reference) covers the `search` and `report` tools, for agents and editors.

## How a search is answered

1. The query string is embedded once with the configured backend.
2. A vector ranking is produced by `array_cosine_distance` over the embedding
   column.
3. A lexical ranking is produced by exact-token BM25 (`match_bm25`).
4. The two rankings are fused with Reciprocal Rank Fusion into one ordered
   list, each result carrying its component ranks.

Set `hybrid=False` on `query` for vector-only ranking. The lexical signal is  deliberately an exact-token match (no stemming) so acronyms and codes are found without a language dependency; see the [design note](#why-does-lexical-search-skip-stemming).

## Why brute force, not an ANN index?

Because at this scale an approximate-nearest-neighbour index buys no speed and gives up exact results. Measured over 1,000 chunks with the DuckDB `vss` extension (HNSW, cosine metric), at the earlier 384-dim default, against the exact top-k as ground truth:

| Approach | Vector-ranking p50 | Recall@5 |
| --- | --- | --- |
| Brute-force exact scan | ~30.1 ms | 1.00 |
| HNSW index (`vss` extension) | ~29.6 ms | 0.96 mean, 0.80 worst-case |

The query plan confirmed `HNSW_INDEX_SCAN`, so this was a genuine HNSW path: ~2% faster, within noise, for 4% lower mean recall. HNSW also needs DuckDB's experimental index-persistence flag. Even at 100,000 chunks the exact scan answers in about a tenth of a second, so the default stays exact. The schema is HNSW-ready — a fixed-size `FLOAT[dim]` array column — for anyone who outgrows that range.

## Why does lexical search skip stemming?

Hybrid search here fuses semantic (vector) retrieval with a BM25 lexical signal, but the BM25 index is built deliberately with `stemmer = 'none'` and `stopwords = 'none'`. This is a considered choice, not an oversight.

Semantic search already covers meaning, paraphrase, and synonyms, and it does so across languages. Traditional stemmed full-text search (Porter stemming plus a per-language stopword list) adds compute and storage, ties the index to one language, and — in our prior benchmarks on comparable corpora — did not improve relevance enough to justify that cost once semantic retrieval was in place.

What vectors do *not* handle well is exact short tokens: acronyms, product codes, identifiers, and single-keyword queries. That is precisely where a lexical signal earns its keep. So the BM25 index is kept, but as a language-agnostic exact-token match: `ESRS` finds `ESRS`, while `run` does not conflate with `running`. The two signals are complementary — vectors for meaning, exact-token BM25 for the literal strings vectors miss.

A developer who wants classic stemmed full-text behavior can still have it: build their own FTS index and supply a custom `text_sql` (see the [guide](duckdb-vectors-guide#how-to-search-for-matching-content)). The default simply does not impose stemming on everyone.

## What about cold start and latency?

Total query latency is the query embedding plus the ranking scan. The scan over a few-to-tens-of-thousands of chunks is single-digit to low-tens of milliseconds, and scales with the vector dimension — the 256-dim default keeps it fastest. With `fastembed` embedding, the one-time model load happens on first use — trigger a warm-up query at startup so the first real request is not the one that pays for it. When using a remote embedding service, e.g., `bedrock`, then this adds a network round-trip per embed.

The [performance workbook](performance-workbook) answers the practical questions with measured figures — index size, the per-query breakdown and how it grows to 100,000 chunks, first-index and restart times, search through the MCP server, sharing one index across sessions, and model choice.

## How do I keep the image small?

- The DuckDB file itself is compact — a few thousand 384-dim chunks is a small
  number of megabytes.
- Use a two-stage build: install and index in the builder stage, copy only the
  agent code and the frozen `.duckdb` into the runtime stage.
- Prefer `python:3.12-slim` as the base.
