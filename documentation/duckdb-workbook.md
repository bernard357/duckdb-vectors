---
description: "Frequent questions about DuckDB: the schema, the hybrid ranking and the RRF fusion under duckdb-vectors."
---
# Frequent questions

Questions and answers about DuckDB, the stepping stone component for `duckdb-vectors`. It explains the engine underneath the component so you can reason about performance, extend the ranking SQL, or query the index directly.

## What is DuckDB?

[DuckDB](https://duckdb.org) is an in-process analytical database for fast SQL
on local data. Created in 2018 at CWI Amsterdam, it is often described as
"SQLite for analytics" — embedded, zero-configuration, columnar.

It runs inside the host process, so there is no network hop and no server to
operate. That property is exactly why it fits an embeddable, read-mostly vector
index baked into a container image.

```mermaid
graph LR
    A[Python process] --> B[DuckDB engine]
    B --> C[DuckDB file]
    B --> D[Parquet / CSV / JSON]
    B --> E[In-memory tables]
```

## Glossary

The terms of DuckDB and of the package are defined in the [glossary of the core concepts](concepts-workbook#glossary).
## How to query data?

DuckDB runs standard SQL and can read files directly, without a load step.

```python
import duckdb

con = duckdb.connect("vectors.duckdb")

# Count chunks per document.
rows = con.execute("""
    SELECT locator, COUNT(*) AS n
    FROM chunks
    GROUP BY locator
    ORDER BY n DESC
""").fetchall()

# Parameterized lookup.
row = con.execute(
    "SELECT text FROM chunks WHERE chunk_id = ?", ["docs/intro.md:0"]
).fetchone()
```

A `duckdb-vectors` database is an ordinary DuckDB file: you can open it with
the `duckdb` CLI or the Python client and inspect the `chunks` table directly.

## How to parse Markdown with DuckDB?

The [markdown](https://github.com/teaguesterling/duckdb_markdown) community
extension parses markdown into structured rows. `duckdb-vectors` uses it inside
`MarkdownChunker` to split documents on headings.

```python
import duckdb

con = duckdb.connect()
con.execute("INSTALL markdown FROM community")
con.execute("LOAD markdown")

sections = con.execute(
    """
    SELECT section_id, section_path, level, title,
           md_to_text(content) AS text
    FROM read_markdown_sections('path/to/doc.md')
    WHERE level BETWEEN 1 AND 3
      AND length(md_to_text(content)) >= 1
    ORDER BY start_line
    """
).fetchall()
```

`read_markdown_sections` returns one row per heading-scoped section with its
breadcrumb (`section_path`), level, title, and content. `md_to_text` strips
markdown formatting to plain text — the string that gets embedded. The
`content_mode` option controls nesting: `minimal` stops at the next heading,
`full` includes subsections, `smart` adapts to length.

## How to perform vector search?

Store embeddings in a fixed-size `FLOAT[dim]` ARRAY column and rank by
`array_cosine_distance`. At the few-to-tens-of-thousands-of-chunks scale this
component targets, a brute-force scan answers in single-digit to low tens of
milliseconds — no index required.

```sql
SELECT chunk_id
FROM chunks
ORDER BY array_cosine_distance(embedding, $query::FLOAT[384])
LIMIT 10;
```

The embedding dimension is fixed when the table is created (384 for the local
fastembed default, 1024 for Bedrock Titan v2). DuckDB also offers
`array_inner_product` and `array_distance` (Euclidean) if you prefer a
different metric in a custom ranking SELECT.

The schema is HNSW-ready: when a corpus outgrows brute force, the
[VSS extension](https://duckdb.org/docs/stable/core_extensions/vss) can build
an HNSW index on the same ARRAY column. Note that persisting an HNSW index to a
file still requires the experimental persistence flag, which is why the default
path stays brute-force and trivially read-only.

`duckdb-vectors` is not the VSS extension: VSS is an optional HNSW index inside
DuckDB, while `duckdb-vectors` is a retrieval pipeline (chunking, embeddings,
hybrid BM25 and vector search, MCP server) that uses DuckDB as its store and
stays exact by default. See [Is it for me?](fit-workbook#alternatives) for
the engine-by-engine comparison.

## How to add an exact-token BM25 index?

The [FTS extension](https://duckdb.org/docs/stable/core_extensions/full_text_search)
provides BM25 scoring via `match_bm25`, backed by an index built with
`PRAGMA create_fts_index`. `duckdb-vectors` builds it with no stemming and no
stopwords, so matching is literal — strong on acronyms, codes, and
single-keyword queries, and free of any language tie.

```sql
PRAGMA create_fts_index(
    'chunks', 'chunk_id', 'text', 'title',
    stemmer = 'none', stopwords = 'none', overwrite = 1
);

SELECT chunk_id, score
FROM (
    SELECT chunk_id, fts_main_chunks.match_bm25(chunk_id, 'ESRS') AS score
    FROM chunks
)
WHERE score IS NOT NULL
ORDER BY score DESC;
```

With stemming off, `run` does not match `running`; only the exact token does.
The index lives in the `fts_main_chunks` schema created by the pragma.

## How does the store open the database?

`duckdb-vectors` opens the file writable and ensures its schema, so the same store serves reads and accepts updates (indexing and
incremental re-indexing). Because the default ranking is a plain
`array_cosine_distance` scan with no persisted vector index, opening needs no
experimental flags.

There is no setting to choose the mode. A file that the process may not write,
such as an index baked into an image, is opened read-only instead: searches and
reads work, and a write raises `ReadOnlyDatabaseError`. The schema cannot be
updated there, so bake the file with the release that serves it.

## How to troubleshoot DuckDB issues?

Out of memory — raise the limit or spill to disk:

```python
con.execute("SET memory_limit = '4GB'")
con.execute("SET temp_directory = '/tmp/duckdb'")
```

Profile a slow query:

```python
con.execute("PRAGMA enable_profiling")
con.execute("SELECT ...")
```

Type mismatch on the embedding cast — the ARRAY dimension must match the column
exactly (`$v::FLOAT[384]` for a 384-dim column); a wrong dimension raises a bind
error. Keep the embedder's `dimensions` and the table dimension in sync; the
store does this for you.

## Next steps

- [DuckDB documentation](https://duckdb.org/docs/)
- [DuckDB Python API](https://duckdb.org/docs/stable/clients/python/overview)
- [VSS extension](https://duckdb.org/docs/stable/core_extensions/vss)
- [FTS extension](https://duckdb.org/docs/stable/core_extensions/full_text_search)
- [markdown extension](https://github.com/teaguesterling/duckdb_markdown)
- [The technical design of `duckdb-vectors`](duckdb-vectors-primitive.md) — how the package is making good use of DuckDB capabilities
