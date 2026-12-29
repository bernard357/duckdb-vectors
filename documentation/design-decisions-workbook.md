---
description: "Each design choice of duckdb-vectors: what, why, the evidence behind it, and when it is the wrong choice."
---
# Design decisions

How `duckdb-vectors` is built, and why. Each choice comes with its evidence, and with the case where it is wrong. Where we have measured nothing, the page says so.

## What was decided?

| Choice | What | Why | Evidence | Wrong when |
| --- | --- | --- | --- | --- |
| Storage | One DuckDB file holds text, metadata, vectors and keyword index | One thing to copy, ship and back up | About [2.4 KB per passage](performance-workbook#how-big-is-the-index-file) | Many writers, or rights per user |
| Vector search | An exact scan, with no approximate index | Exact results, and no index to maintain | [HNSW was no faster](#why-an-exact-scan-and-no-approximate-index) at 1,000 passages | Far beyond 100,000 passages |
| Keyword search | BM25 on exact words: no stemming, no stop words | Finds acronyms and codes, in any language | Our [reasoning](#why-no-stemming); no published measure | Users search by keyword only, with inflected words |
| Fusion | Reciprocal Rank Fusion, constant 60, equal weights | Needs no tuning, and compares ranks rather than scores | Hybrid beats vectors alone [on a book](#why-fuse-with-rrf-and-a-constant-of-60); other constants not measured | One of the two rankings is much worse than the other |
| Reranker | None | A second model, more memory and more time | Not measured | The right passage is in the first 20, but not in the first 5 |
| Results | `top_k` is 20 | An agent can read 20 passages, and a missed one is lost | On 511 questions, [9% of the evidence is missed](#why-20-results) at 20 | You pay for each token of the prompt |
| Passage size | Sections of at most 300 words | Follows the headings, and fits the 512 tokens that the default model reads | No other strategy [won at an equal budget](https://github.com/bernard357/duckdb-vectors/blob/main/specs/11-chunking-pipeline/chunking-results-workbook.md#what-do-the-strategies-score-on-test), on one book | Answers need whole chapters |
| Overlap | 0 words | A document can be put together again from its passages | Exact [reassembly](chunkers-reference#reassembling-chunks); effect on relevance not measured | An answer often falls across a cut: set `chunking.overlap_words` |
| Default model | `potion-multilingual-128M`, 256 dimensions | Small vectors, 0.3 ms per question, many languages, no account | [Model comparison](embedders-reference#which-model-and-dimension-should-i-choose), on a small set of questions | Long passages and subtle questions: take a larger model |

The settings that you can change are in the [settings reference](settings-reference). The fusion constant and the 300 words are not settings.

## How is a search answered?

1. The model turns the question into a vector.
2. DuckDB ranks the passages by distance to that vector, reading all of them.
3. DuckDB ranks the passages by BM25 on the words of the question.
4. The two rankings are fused. Each contributes its first 80 passages when you ask for 20: four times `top_k`.
5. The best passages come back, each with its score and its rank in both lists.

```mermaid
flowchart LR
    Q[question] --> E[embedding model]
    E --> V[exact vector scan]
    Q --> K[BM25 on exact words]
    V --> F[RRF fusion]
    K --> F
    F --> H[ranked passages]
```

`hybrid=False` skips steps 3 and 4. You can also replace either ranking with [your own SQL](ranking-sql-reference).

## Why an exact scan and no approximate index?

Because an approximate index gave up exact results and bought no speed. We compared the two over 1,000 passages, with the earlier model of 384 dimensions:

| Method | Median time | Share of the true first 5 that is found |
| --- | --- | --- |
| Exact scan | 30.1 ms | 100% |
| HNSW, from the DuckDB `vss` extension | 29.6 ms | 96% on average, 80% at worst |

The scan costs about 1 ms per 1,000 passages, so it still answers in about 105 ms at 100,000. We have not compared the two at that size. The vectors are in a fixed-size `FLOAT` column, which `vss` can index, so the data does not have to change if you outgrow the scan.

## Why no stemming?

Vectors already handle meaning, synonyms and word forms, across languages. What they miss is the exact short token: an acronym, an error code, a product number. BM25 is there for that, so `ESRS` finds `ESRS`, `E404` does not find `E500`, and `run` does not find `running`.

Stemming would tie the index to one language, and blur the exact tokens. If you want it, build your own full-text index and pass a [custom `text_sql`](ranking-sql-reference).

## Why fuse with RRF, and a constant of 60?

A vector distance and a BM25 score are not on the same scale. Reciprocal Rank Fusion ignores the scores and adds up ranks: a passage at rank `r` of a list receives `1 / (60 + r)`. A passage at the top of both lists scores 2/61, or 0.0328, which is the highest score that a search can print. A score is useful to order results, not to judge how relevant they are.

The constant sets how much the first ranks weigh against the next ones. The value 60 comes from the [paper that introduced the method](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf), and Chroma uses the same default. We have not measured other values.

Fusion itself is measured. On 348 questions about a French book, hybrid search finds 61% of the expected passages in its first 5, and vector search alone 41% ([results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/11-chunking-pipeline/chunking-results-workbook.md#what-do-the-strategies-score-on-test)).

## Why 20 results?

A passage that is not returned cannot be used, while an agent skips a useless one easily. On our 511 reference questions, hybrid search with the default model misses 9% of the evidence in its first 20 results. A caller that pays for each token can ask for fewer, with `top_k`.

## What is in the file?

| Table | Holds |
| --- | --- |
| `chunks` | One row per passage: its text, title, locator, position, metadata, fingerprint and vector |
| `chunk_attributes` | The metadata again, one row per value, so that filters are typed |
| `index_state` | The version of the schema, the model that built the file, the last indexing job, and whether the keyword index is up to date |

Tables can change from one release to the next. Write your own SQL against the [views](sql-reference), which are kept stable.

Two details matter when you write from code:

- __The fingerprint__ (`etag`) covers the text and the model. An unchanged passage is not embedded again.
- __The keyword index is a snapshot.__ A write marks it out of date in the file, and it is rebuilt when the store closes, or at the next keyword search. A writer that crashes leaves the mark, so the next search repairs the index. The index also holds the rule that cuts a text into words, so a question is always cut as the passages were, in Python and in the TypeScript SDK.

## What are the building blocks?

```mermaid
flowchart TD
    CLI[Command line] --> Store[VectorStore]
    App[Your Python code] --> Store
    MCP[MCP server] --> Store
    Store --> Indexer[Indexer and chunkers]
    Store --> Embedder[Embedding model]
    Store --> DB[(DuckDB file)]
```

- __`VectorStore`__ owns one file: its schema, its writes and its searches. See the [Python API](python-api-reference).
- __Chunkers__ cut each type of file into passages. You can [register your own](chunkers-reference).
- __Embedders__ turn text into vectors, locally or in the cloud. You can [register your own](embedders-reference).
- __The indexer__ walks a folder, embeds what changed, and removes what disappeared.
- __The command line and the MCP server__ are thin layers over the same store.

## Next steps

- [What was measured](evidence-workbook): all the measurements, and how far to trust them.
- [Run in production](production-workbook): what these choices mean for operations.
- [Evaluate retrieval](evaluate-retrieval-procedure): test a choice on your own questions.
- [Developer workbook](developer-workbook): change the code.
