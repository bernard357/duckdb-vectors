---
description: "The kb_* views of a knowledge base, the .sql folder of statements, the reference statements and the sql command that runs them."
---
# SQL

A knowledge base is one DuckDB file, and SQL reads it directly. The `kb_*` views give a stable surface over the chunks and their annotations, the reference statements answer the common questions, and a `.sql` folder next to the pages keeps the statements of a collection. `duckdb-vectors sql` runs them all, with no `duckdb` binary needed. The [SQL check procedure](check-knowledge-base-with-sql-procedure) shows how to use them as quality gates.

## Views

Write your SQL against the views, not the tables: the `chunks` table and its `metadata` JSON can change from one release to the next, and the views are kept stable. Every view is read-only.

| View | One row per | Columns |
| --- | --- | --- |
| `kb_chunks` | Chunk | `chunk_id`, `locator`, `position`, `title`, `section_path`, `document_title`, `words`, `characters`, `text`, `tags`, `metadata`, `stamped_at`, `source` |
| `kb_documents` | Document | `locator`, `document_title`, `chunks`, `words`, `stamped_at`, `source` |
| `kb_annotations` | Leaf value of the metadata of a chunk | `chunk_id`, `path`, `value`, `type` |
| `kb_topics` | Topic of a chunk | `chunk_id`, `topic` |
| `kb_subjects` | SKOS subject of a chunk | `chunk_id`, `subject` |
| `kb_clusters` | Cluster of the metadata of a chunk | `cluster`, `label`, `documents`, `chunks` |
| `kb_projection` | Field the index was embedded with | `placement`, `label`, `path`, `bm25` |

Some columns need a word:

- `locator` names the document, with its scheme: `file://faq/billing.md` for a file, `memory://notes` for content that software added. `source` is its deprecated name, with the path only (`faq/billing.md`), kept for one release.
- `words` counts the words of the chunk text, split on white space; `characters` counts its characters. Neither counts the title nor the tags.
- `metadata` is the JSON of the chunk: the front matter of its page, the sidematter of its section, and the `document` and `skos` keys that `index` adds. The [tags reference](tags-reference#which-keys-are-reserved) lists the reserved keys.
- `tags` is the text of the prefix and the suffix, as `label: value` lines.
- In `kb_annotations`, `path` writes every array index as `[*]`, the way `prefix.fields` and `suffix.fields` do: the topics of a chunk are under `$.topics[*]`, and its SKOS labels under `$.skos.labels[*]`. `value` is the value as text, and `type` its JSON type, such as `VARCHAR`, `BIGINT` or `BOOLEAN`. The view covers every key of the metadata, the reserved ones included.
- `kb_topics` and `kb_subjects` read `topics` and `skos.subject`, a list or a single value.
- `kb_clusters` sums up `cluster` and `cluster_label`, written by `dv cluster`: one row per cluster value, with its label, its number of documents and its number of chunks. Noise appears as the `noise` row. The [clustering workbook](document-clustering-workbook) shows the queries.
- `kb_projection` records the `prefix.fields`, `suffix.fields` and `bm25` of the last `index`, so a check can compare it with the manifest. It is empty for a database written before this view existed, until the next `index` writes a chunk.

With a SKOS scheme, `index` also writes the tables `concepts`, `concept_edges` and `chunk_subjects`; the [SKOS procedure](organize-concepts-with-skos-procedure) describes them.

## Metadata column

`chunks.metadata` has the DuckDB `JSON` type. The JSON functions and the arrow operators read it with no cast:

```sql
SELECT chunk_id, metadata->>'$.document.title' AS title
FROM chunks
WHERE json_array_length(metadata->'$.topics') > 1;
```

A database written by an older release keeps the same JSON as `TEXT`. The first `index`, `search` or `status` of this release converts the column in place. Until then, `duckdb-vectors sql` reads the file as it is, with the views created as temporary views, which leave the file untouched.

## Statement files

A statement is one `.sql` file. Its name, without the extension, is the name to give to `duckdb-vectors sql`, and its first comment line is the description that `--list` shows:

```sql
-- Chunks of fewer than 3 words: a heading with no body, or a page that did not transcode.
SELECT chunk_id, locator, words, left(text, 80) AS text
FROM kb_chunks
WHERE words < 3
ORDER BY locator, chunk_id;
```

A file may hold several statements; the command prints the result of the last one. A file named `check-*.sql` is a check: each row it returns is a finding, and the check passes when it returns no row. Write a check so that its rows say what to fix: the chunk, the locator, the value.

## The .sql folder

A collection keeps its statements in a `.sql` folder at the root of its pages, next to `.skos.ttl` and `.topics.yaml`. The leading dot keeps the folder out of the index, and the statements travel with the pages and their vocabulary, under review in git like them. `--folder` names another folder.

- A statement of the `.sql` folder replaces the reference statement of the same name.
- With a `.sql` folder, `sql --check` runs the checks of that folder only, so a team removes a check by deleting its file and changes a threshold by editing it.
- Without one, `sql --check` runs the reference checks.

`duckdb-vectors sql --init` copies the reference statements into the folder, and keeps the files already there unless `--force` is given.

## Reference statements

The reference statements ship with the package; their sources are in [`fixtures/sql`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/sql). A check about topics or SKOS subjects finds nothing in a collection that uses none.

| Statement | Check | What it returns |
| --- | --- | --- |
| `check-empty-chunks` | Yes | Chunks of fewer than 3 words |
| `check-oversized-chunks` | Yes | Chunks of more than 1,000 words, whose end falls out of the window of most models |
| `check-duplicate-chunks` | Yes | Chunks whose text appears more than once |
| `check-untitled-documents` | Yes | Documents with no title |
| `check-chunks-without-topics` | Yes | Chunks with no topic, once the collection uses topics |
| `check-dominant-topics` | Yes | Topics carried by more than 30% of the chunks |
| `check-subjects-without-labels` | Yes | Chunks whose SKOS subjects have no label: the subjects are not in the scheme |
| `documents` | No | Chunks and words of each document |
| `chunk-sizes` | No | Chunks per size band, in words |
| `annotation-coverage` | No | Share of the chunks that carry each metadata path |
| `topics` | No | Chunks and documents of each topic |
| `subjects` | No | Chunks and documents of each SKOS subject |
| `projection` | No | The fields the index was embedded with |

## The sql command

`duckdb-vectors sql [STATEMENT]` opens the database of the manifest, or `--database`, read-only, and runs `STATEMENT`. A statement made of letters, digits, dots, dashes and underscores only is a name, looked up in the `.sql` folder and then in the reference statements; anything else is SQL text.

| Option | Meaning |
| --- | --- |
| `--check` | Run as checks: the named statement, else every `check-*` statement. |
| `--list` | List the statements, with their origin, `local` or `reference`, and their description. |
| `--init` | Copy the reference statements into the `.sql` folder; `--force` overwrites. |
| `--folder PATH` | The folder of local statements. Default: `.sql` at the root of the pages, else in the current folder. |
| `--database PATH` | The DuckDB file. |
| `--format` | `table` (a Markdown table, by default), `csv`, `json` or `yaml`. |

The rows go to stdout, and the count of rows, the `PASS` and `FAIL` lines of the checks and the errors go to stderr. With `--check --format json`, stdout holds one report per check, with its `name`, `description`, `origin`, `passed`, `findings` and `rows`.

| Exit code | Meaning |
| --- | --- |
| 0 | The statement ran, or every check passed. |
| 1 | At least one check returned a row. |
| 2 | Invalid usage: an unknown name, an SQL error, a missing database, or a database held by a writer. |

The database is never changed: a `DELETE`, an `UPDATE` or a `CREATE TABLE` fails with exit code 2. DuckDB lets one process write a file at a time, so run the checks after `index` has finished, not alongside it.

## From an agent

The MCP server does not expose SQL. It gives the agent `schema`, `stat`, `find`, `count` and `vocabulary` instead: the first two read attribute statistics built at indexing time, the next two filter and enumerate chunks, and the last reads the SKOS vocabulary. These views and statements remain the CLI contract for power users and CI checks. The [MCP reference](mcp-reference) gives the tool shapes.

## See also

- [Check a knowledge base with SQL](check-knowledge-base-with-sql-procedure): the views and the checks, from a first query to a CI pipeline.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): review the coverage and the values of each tag.
- [Ranking SQL](ranking-sql-reference): the SQL that ranks the chunks of a search.
- [CLI reference](cli-reference): every command and its options.
- [MCP reference](mcp-reference): the typed retrieval tools of the MCP server.
