---
description: "Look inside a DuckDB knowledge base to check its content, tags and chunks."
---
# Inspect a knowledge base

This sub-procedure details [step 5 of the build procedure](build-knowledge-base-procedure#step-5-check-the-knowledge-base). A knowledge manager looks inside a DuckDB knowledge base to check its content, to review the tags and their distribution, and to try searches before agents rely on it. Run it after each indexing, and again when the pages or the tags change.

## What do you need?

- A knowledge base built with the [build procedure](build-knowledge-base-procedure), here `knowledge.duckdb`.
- The same embeddings model as the one used for indexing, for every verb below. Set it once as `embeddings` in the [manifest](manifest-reference), or pass the same `--embeddings` each time. A different model embeds queries in a different space and returns noise.
- For the SQL steps, the `duckdb-vectors sql` command, which opens the file read-only and needs no `duckdb` binary. Do not run it while another process is indexing the file. The [SQL reference](sql-reference) lists the views and the reference statements.
- A file of real questions, one per line, for steps 4 and 6. Questions taken from a log or from your users are the best. Do not write them after looking at the tags.

## Step 1: check the content

The `status` verb counts the chunks and, with `--documents`, lists the sources. Declare the tags in the environment to see what the current settings expect:

```shell
$ DUCKDB_VECTORS_PREFIX_FIELDS="product: $.product.name; audience: $.audience[*]" \
    duckdb-vectors status --database knowledge.duckdb
```

Check that every page you expect is among the `sources`, that the number of `chunks` is plausible for the volume of text, and that `prefix_fields` shows the tags you meant. A page that is missing was not transcoded, or sits outside the folder that you indexed.

## Step 2: check the coverage of tags

A tag is useful only on the pages that carry it. Count the pages, and those that carry the tag:

```shell
$ duckdb-vectors sql --database knowledge.duckdb "
    SELECT count(DISTINCT source) AS pages,
           count(DISTINCT source) FILTER (
               metadata->>'$.product.name' IS NOT NULL
           ) AS tagged
    FROM kb_chunks"
```

The `metadata` column holds the front matter of each page as JSON, with section metadata merged in, so any path that you give to `--prefix-field` works here too. The reference statement `annotation-coverage` gives the same figure for every path at once. List the pages that lack the tag, and fill in their front matter or leave them out on purpose:

```sql
SELECT DISTINCT source
FROM kb_chunks
WHERE metadata->>'$.product.name' IS NULL
ORDER BY source;
```

A tag that covers fewer than half of the pages helps little: most chunks get no context from it. Run each SQL block of this procedure with `duckdb-vectors sql "..."`, or save it in the `.sql` folder of the pages and run it by name. To turn a rule into a check that runs on every change, follow the [SQL check procedure](check-knowledge-base-with-sql-procedure).

## Step 3: review the values of each tag

Count the pages for each value of a tag. A tag works when values repeat across related pages, and it fails when the same thing is written in several ways:

```sql
SELECT metadata->>'$.product.name' AS value,
       count(DISTINCT source) AS pages,
       count(*) AS chunks
FROM kb_chunks
GROUP BY value
ORDER BY pages DESC;
```

Read the list from top to bottom and look for:

- __Variants__ of one value, such as `Enterprise`, `enterprise plan` and `Ent.`. Pick one spelling, and fix the front matter at the source.
- __A single value__ shared by every page. It separates nothing, so drop the tag.
- __A different value on every page__. A title can still match words of a query, while an opaque code cannot.
- __Empty answers__ such as `Other` or `None`, mostly written by language models. Remove them, since a tag that says nothing tells a search nothing.

Do the same for derived tags, under `$.retrieval`. For section contexts, which differ on every section, read a sample instead: pick ten sections, and check that each context names what its section loses when it is cut from its page.

## Step 4: read the tags report

The `tags` verb computes the figures of every declared tag over the whole index, and gives a verdict for each: `effective` or `decorative`. Run it with your questions, because the verdict relies on them:

```shell
$ duckdb-vectors tags --database knowledge.duckdb \
    --prefix-field "product: $.product.name" \
    --prefix-field "kind: $.kind" \
    --queries my-queries.txt
```

The fields of the report, the rule of the verdict and its limits are described once, in the [projection procedure](project-tags-in-embeddings-procedure#how-to-read-the-tags-report). In short, the report tells you which tags to try and which to drop first. It cannot tell you whether a tag helps your searchers, and its verdict is provisional. Its `warnings` list also says when prefix and chunk probably exceed the input window of the model, which step 5 looks at.

## Step 5: look at the embedded prefix

The `tags` column stores the prefix of each chunk, as it was embedded. Read a few, and find the longest:

```sql
SELECT chunk_id, tags, length(tags) AS prefix_characters
FROM kb_chunks
ORDER BY prefix_characters DESC
LIMIT 5;
```

Models cut input beyond their window: with fastembed 0.9.0, 128 tokens for paraphrase-multilingual-MiniLM-L12-v2, 512 for potion, paraphrase-multilingual-mpnet-base-v2, multilingual-e5-large and the bge models, and 2,048 for embeddinggemma-300m. The `tags` report reads the window of the loaded model and counts tokens with its tokenizer. A prefix of several hundred characters, added to a long chunk, pushes the end of the chunk out of the window. Shorten the prefix by dropping tags that the report calls decorative. See [How long can the prefix be?](tags-reference#how-long-can-the-prefix-be).

## Step 6: try searches

Run the questions of your file, one by one, and read the hits:

```shell
$ duckdb-vectors search "how do we roll back a release?" \
    --database knowledge.duckdb --top-k 5
```

Each hit carries the raw chunk, its metadata, a `score`, and its rank in the vector search (`vector_rank`) and in the keyword search (`text_rank`). Check three things:

- The right passage is among the first hits. If not, note the question, because it is a test case for the next iteration.
- A hit that comes from the keyword search only (no `vector_rank`) shows that an exact term did the work. If tags were meant to do it, check that you indexed with `--bm25`.
- Two near-identical passages from different pages are told apart. This is what tags are for. If the wrong one comes first, the tag that separates them is missing or too weak.

To compare two tag sets on the same pages, index each in its own file, and run the same questions on both:

```shell
$ duckdb-vectors index ./pages --recursive --database plain.duckdb
$ duckdb-vectors index ./pages --recursive --database tagged.duckdb \
    --prefix-field "product: $.product.name" --bm25
$ duckdb-vectors search "refund window for the enterprise plan" --database plain.duckdb --top-k 3
$ duckdb-vectors search "refund window for the enterprise plan" --database tagged.duckdb --top-k 3
```

A handful of questions shows a problem. It does not measure a gain: for that, use the questions and the measure of the [evaluation procedure](evaluate-retrieval-procedure).

## Step 7: walk the concept graph

When the manifest names a SKOS scheme, `index` also writes three tables: `concepts` (IRI, preferred label, definition, scheme), `concept_edges` (from IRI, to IRI, kind, with `broader` from the narrower concept to the broader one) and `chunk_subjects` (chunk id, concept IRI). Draw the tree and the pages linked to it:

```shell
$ duckdb-vectors graph > concepts.mmd
```

List the chunks below a broad concept, two levels down:

```sql
WITH RECURSIVE expanded(iri, depth) AS (
  SELECT 'urn:local:cedar:database', 0
  UNION
  SELECT e.from_iri, x.depth + 1
  FROM concept_edges e JOIN expanded x ON e.to_iri = x.iri
  WHERE e.kind = 'broader' AND x.depth < 2
)
SELECT DISTINCT c.source, c.title
FROM chunk_subjects s
JOIN expanded x ON s.iri = x.iri
JOIN chunks c USING (chunk_id);
```

A concept with no chunk is a word that your pages never use: drop it, or add the label that your pages use. A page linked to no concept is a gap of the scheme. The [SKOS procedure](organize-concepts-with-skos-procedure) explains how to fix both.

## Step 8: iterate

1. Declare the tags you think matter, including doubtful ones.
2. Index, then run steps 1 to 5.
3. Remove the tags that the report marks as decorative, or fix the front matter behind them. A sparse tag may only need to be filled in on more pages.
4. Index again. Only the chunks whose prefix changed are embedded again.
5. Run your questions before and after, and compare the hits.

## Next steps

- [Build a knowledge base](build-knowledge-base-procedure): the parent procedure.
- [Check with SQL](check-knowledge-base-with-sql-procedure): turn these queries into quality gates for a CI pipeline.
- [Troubleshoot a search that returns the wrong passages](troubleshoot-retrieval-procedure): from the symptom to the layer that fixes it.
- [Project tags in embeddings](project-tags-in-embeddings-procedure): declare tags, and read the tags report.
- [Evaluate retrieval on your own queries](evaluate-retrieval-procedure): measure a gain.
- [Generate contextual tags](generate-contextual-tags-procedure): write section contexts offline, and keep them fresh.
- [Organize concepts with SKOS](organize-concepts-with-skos-procedure): a concept scheme, its labels in each chunk, and the graph.
- [Tagged retrieval workbook](tags-reference): why tags help, which JSONPath expressions work, and how to control the vocabulary.
- [Performance workbook](performance-workbook): the measured results.
