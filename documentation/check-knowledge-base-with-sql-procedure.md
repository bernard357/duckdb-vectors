---
sidebar_label: Check with SQL
description: "Query a knowledge base in SQL, keep checks next to the pages, and run them as quality gates in a CI pipeline."
---
# Check with SQL

A search tells you what one question finds. SQL tells you what the whole knowledge base holds: which pages have no title, which sections carry no topic, which chunks repeat each other, and which fields the index was embedded with. This procedure takes a knowledge manager from a first query to checks that run on every change of the pages, in a CI pipeline, and stop a bad knowledge base before agents read it.

## What do you need?

- A knowledge base built with the [build procedure](build-knowledge-base-procedure), with a [manifest](manifest-reference) that names its `pages` and its `database`. Without a manifest, pass `--database` to every command below.
- `duckdb-vectors` itself. The `sql` command runs the queries, so the `duckdb` binary is not needed. If it is installed, it reads the same views.
- Some SQL: a `SELECT` with a `WHERE` and a `GROUP BY` is enough.

## Step 1: run a first query

Ask for the documents of the knowledge base, with their chunks and their words:

```shell
$ duckdb-vectors sql "SELECT locator, chunks, words FROM kb_documents ORDER BY locator"
| locator | chunks | words |
| --- | --- | --- |
| file://billing.md | 2 | 41 |
| file://shipping.md | 2 | 37 |
(2 rows)
```

The database is opened read-only, so nothing you type can damage it. Query the `kb_*` views rather than the `chunks` table: the views are kept stable from one release to the next, and the [SQL reference](sql-reference#views) lists their columns. `--format csv`, `json` or `yaml` gives the rows to a spreadsheet or a script.

## Step 2: run a reference statement

`duckdb-vectors` comes with reference statements for the common questions. List them, then run one by its name:

```shell
$ duckdb-vectors sql --list
$ duckdb-vectors sql annotation-coverage
| path | chunks | percent | distinct_values |
| --- | --- | --- | --- |
| $.document.locator | 4 | 100.0 | 2 |
| $.document.title | 4 | 100.0 | 2 |
| $.section_path | 4 | 100.0 | 4 |
| $.title | 2 | 50.0 | 1 |
| $.topics[*] | 2 | 50.0 | 1 |
(5 rows)
```

Each line is a metadata path, written like a field of `prefix.fields`, with the share of the chunks that carry it. Here half of the chunks carry a topic: before you project `$.topics[*]`, ask whether the other half should carry one too.

## Step 3: copy the statements next to the pages

Copy the reference statements into the `.sql` folder at the root of the pages:

```shell
$ duckdb-vectors sql --init
wrote 13 statements to /home/me/kb/pages/.sql
```

The folder sits next to `.skos.ttl` and `.topics.yaml`. Its leading dot keeps it out of the index, and the statements travel with the pages, under review in git. From now on, a statement of the folder replaces the reference statement of the same name, and `sql --check` runs the checks of the folder only. Delete the checks that do not apply to your collection, and change the thresholds that do not fit it, such as the 30% of `check-dominant-topics.sql`.

## Step 4: write a check of your own

A check is a file named `check-*.sql`. Each row that it returns is a finding, and it passes when it returns none. Its first comment line describes it. Say that every page under `policies/` must name an owner in its front matter; write `pages/.sql/check-policies-without-owner.sql`:

```sql
-- Policy pages without an owner: nobody keeps them current.
SELECT DISTINCT locator
FROM kb_chunks
WHERE locator LIKE 'file://policies/%'
  AND metadata->>'$.owner' IS NULL
ORDER BY locator;
```

Return the rows that a person can act on: the locator, the chunk, the value at fault. A check can also guard the index itself. This one fails when the index was built without the topics in the prefix, for instance after someone changed the manifest and forgot to index again:

```sql
-- The index embeds the topics before each chunk.
SELECT 'topics are not in the prefix' AS finding
WHERE NOT EXISTS (
    SELECT 1 FROM kb_projection
    WHERE placement = 'prefix' AND path = '$.topics[*]'
);
```

## Step 5: run the checks

Run every check of the folder:

```shell
$ duckdb-vectors sql --check
FAIL check-chunks-without-topics: 2 findings - Chunks with no topic, once the collection uses topics at all.
FAIL check-dominant-topics: 1 finding - Topics carried by more than 30% of the chunks: they separate nothing.
PASS check-duplicate-chunks
PASS check-empty-chunks
PASS check-oversized-chunks
PASS check-subjects-without-labels
PASS check-untitled-documents
5 passed, 2 failed
```

The rows of each failed check follow on stdout, as a table. The command exits with status 1 when a check fails, 0 when all pass, and 2 on an SQL error or a missing database. Name one check to run it alone, such as `duckdb-vectors sql check-empty-chunks --check`. `--format json` gives one report per check, for a dashboard or a ticket.

Fix the findings at the source: the front matter, the sidematter, the vocabulary, or the page itself. Then run `index` and the checks again.

## Step 6: add the checks to a CI pipeline

Run the same two commands on every change of the pages. This GitHub Actions workflow indexes the pages and runs the checks on each pull request; a failed check fails the build:

```yaml
name: knowledge base
on:
  pull_request:
    paths: ["pages/**", ".duckdb-vectors.yaml"]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
      - run: uvx duckdb-vectors index
      - run: uvx duckdb-vectors sql --check
```

Any CI system does the same with a shell step, since the gate is only an exit code. Run the checks after `index` has finished, never alongside it: DuckDB lets one process write a file at a time. The first `index` downloads the embeddings model; cache it, or point `embeddings.models_folder` at a folder that the runner keeps, as the [embedders reference](embedders-reference#offline-use) explains.

## Why check the database and not the files?

The pages, the sidematter files and the vocabulary are what people write and review. The database is the only place where they meet: the front matter wins over the sidematter, the sections are merged into their chunks, and the SKOS subjects are resolved into labels. A check on the database sees what agents will search, which a check on each file cannot. Keep the checks of the vocabulary files themselves, `assess-skos --check` and `assess-topics --check`, in the same pipeline: they catch an error before `index` runs.

## Next steps

- [SQL reference](sql-reference): the views, the statement files, the reference statements and the options of `sql`.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): review the coverage and the values of each tag, and try searches.
- [Improve retrieval step by step](improve-retrieval-workbook): what to try for wrong passages.
- [Organize concepts with SKOS](organize-concepts-with-skos-procedure): the concepts behind `kb_subjects`.
