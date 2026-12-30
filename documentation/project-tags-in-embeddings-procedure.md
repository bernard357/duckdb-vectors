---
sidebar_label: Add the metadata you have
description: "Put titles, headings, products, footnotes or topics next to each chunk before it is embedded, with no model."
---
# Add the metadata you have

Your search returns the right kind of passage from the wrong document, and your pages already say which document is which: a title, a product, a company, a contract. This procedure puts that metadata in front of each chunk before it is embedded, with no model call. It takes minutes, and these are the first steps of [the ladder](improve-retrieval-workbook). The [troubleshooting procedure](troubleshoot-retrieval-procedure) tells you when this is what you need.

## What do you need?

- Markdown pages or PDF files, and the `duckdb-vectors` package.
- The file of failing questions of the [troubleshooting procedure](troubleshoot-retrieval-procedure#step-1-collect-the-failing-questions). You need it for the check at the end, and for the `tags` report.
- The definitions of tag, prefix and sidematter are in the [tags reference](tags-reference). This page does not repeat them.

## Step 1: declare the tags

A tag is a `label: $.path` pair, where the path is a JSONPath expression evaluated over the metadata of the page. Declare as many pairs as you need, and index:

```shell
$ duckdb-vectors index ./pages --recursive --database knowledge.duckdb \
    --prefix-field "product: $.product.name" \
    --prefix-field "audience: $.audience[*]" \
    --bm25
```

The same list, from the environment and from Python:

```shell
$ export DUCKDB_VECTORS_PREFIX_FIELDS="product: $.product.name; audience: $.audience[*]"
$ export DUCKDB_VECTORS_BM25=true
```

```python
from duckdb_vectors import VectorStore, index_folder
from duckdb_vectors.config import Settings

settings = Settings(
    db_path="knowledge.duckdb",
    prefix_fields=["product: $.product.name", "audience: $.audience[*]"],
    bm25=True,
)
store = VectorStore(settings=settings)
index_folder(store, "pages", recursive=True)
store.close()
```

The order of the list is the order of the lines in the prefix. A tag whose path finds nothing in a page is left out of the prefix of that page. When you index again after a change of tags or of a value, only the chunks whose prefix changed are embedded again.

Without `--bm25`, the tags change the embedding only. With it, a question that names a product also finds chunks whose text never says it. We recommend `--bm25`: in our runs the keyword index carried a large share of the gain, as the [results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/64-tagged-retrieval/tagged-retrieval-results-workbook.md#what-else-do-the-runs-show) shows. Note that a search follows whatever index the file holds. If you index again with the other setting, then the keyword index is rebuilt, even when no page changed.

The [reference](tags-reference#which-jsonpath-expressions-work) lists the JSONPath expressions that work. The most useful ones are `$.title`, `$.product.name`, and `$.audience[*]` for a list.

## Where do the values come from?

There are four sources, from the most to the least effort. Try them in this order.

__Front matter that people write.__ The values are right and they use the words of your searchers. Use them first. Where they are sparse, ask the authors to fill them in for the few pages that matter.

__Metadata that every page has.__ The chunkers add three reserved keys to every chunk, with no work on your side: `document.title`, `document.locator` and the deprecated `document.path`. `duckdb-vectors annotate` adds two more to the sidematter of every Markdown page, without a model: `breadcrumbs`, the titles of the headings above each section, one per line, and `notes`, the footnotes that each section calls. They are the answer when your pages have no front matter at all, and they help with the second symptom of the troubleshooting procedure, the right document and the wrong section. Put the breadcrumbs before the text. The notes showed no gain, so [leave them out at first](#what-about-footnotes). Run `annotate` before `index`, and again after a page or `chunking.max_depth` changes, since `index` only reads what the sidematter holds:

```shell
$ duckdb-vectors annotate
$ duckdb-vectors index ./pages --recursive --database knowledge.duckdb \
    --prefix-field "title: $.document.title" \
    --prefix-field "breadcrumbs: $.breadcrumbs" \
    --bm25
```

__Sidematter files written by a script.__ If the value lives outside the page, then write it in a sidematter file next to the page. The folder of the page, the system that exported it, the name of the conversion that produced it are examples. The sidematter file is a YAML file named after the page with `.sidematter.yaml` added, and the indexer merges it in the metadata of the page:

```yaml
# cedar/deploy-runbook.md.sidematter.yaml
product: Cedar
exported_from: confluence
```

A few lines of shell or Python are enough to generate one file per page. The merge rules and the collisions are described once, in the [reference](tags-reference#where-can-tags-live-besides-the-front-matter).

__The document information of a PDF file.__ A PDF file has no front matter, but it exposes its `title`, `author`, `subject` and `keywords` when the file declares them. The paths `$.title` and `$.author` work on PDF and Markdown files alike. Check them before you rely on them: many PDF files carry the name of a template, or nothing.

## Which values deserve a tag?

Ask one question for each candidate: do people name this value in their questions?

If the answer is 'Yes', as for a company, a product, a year or a contract, then the tag restores what chunking removed, in the words of the searcher. If the answer is 'No', as for a repository, a directory or a file extension, then the tag adds noise. In our runs, the repository, the directory and the extension of the code set gained nothing, and cost one embedder 0.095 of Pass@20 in vector search. The company, the document type and the period of SEC filings gained 0.105 and 0.127 for two embedders. Both results are in the [results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/64-tagged-retrieval/tagged-retrieval-results-workbook.md#what-else-do-the-runs-show).

Three more rules, from the same runs:

- A tag that every page shares separates nothing. Drop it.
- A tag with a different value on every page does no harm by itself. A title can match words of a question, while an opaque code such as `REF-001` cannot.
- Write the same thing in the same way. `Enterprise`, `enterprise plan` and `Ent.` are three values, and they split a group that should be one. The [inspection procedure](inspect-knowledge-base-procedure#step-3-review-the-values-of-each-tag) lists the values of each tag.

## How to read the tags report?

The `tags` verb computes the figures of every declared tag over the whole index, and gives a verdict. Pass your questions, because the verdict relies on them:

```shell
$ duckdb-vectors tags --database knowledge.duckdb \
    --prefix-field "product: $.product.name" \
    --prefix-field "kind: $.kind" \
    --queries failing-questions.txt
```

| Field | What it tells you |
| --- | --- |
| `coverage` | Share of documents that carry the tag. Low coverage means most chunks get no help from it. |
| `cardinality` | Number of distinct values. |
| `entropy` | How evenly the values are spread, from 0 (one value everywhere) to 1 (every value equally common). |
| `documents_per_value` | How many documents share a value. About one adds a note: a title helps if queries use titles, an opaque code does not. |
| `query_mention` | With `--queries`: share of the queries that contain at least one value of the tag as whole words. |
| `verdict`, `reasons` | `effective` or `decorative`, and why. |
| `margin_*`, `d_*`, `value_*` | How much the tag raises the similarity of chunks of one document or of chunks that share its value, with and without the tag. Reported, not used for the verdict. |

A tag is __decorative__ when its coverage is below 50%, when it has a single value, or, with queries, when fewer than 20% of the queries contain one of its values. Every other tag is __effective__. Without `--queries`, only sparse and constant tags are screened out.

The query-mention threshold is provisional. It was fitted on 17 tags from validation sets that later proved unable to show what tags restore, and the later runs did not re-test it. Use the verdict as a hint, and not as a decision. The report also judges page tags only: a section context differs on every section, so it counts one value per page and is always called decorative. Ignore the verdict for contexts.

Its `warnings` list says how many chunks exceed the input window of the model with the tags in front, and how many exceed it with no tag at all, which never get a suffix field embedded. It reads the window of the loaded model, with fastembed 0.9.0, 128 tokens for paraphrase-multilingual-MiniLM-L12-v2, 512 for potion, paraphrase-multilingual-mpnet-base-v2, multilingual-e5-large and the bge models, and 2,048 for embeddinggemma-300m, and counts tokens with the tokenizer of the model; for another backend, it estimates four characters per token. A long prefix pushes the end of the chunk out of the window. Keep the prefix to the few tags that matter.

## Step 2: check the prefix

The `tags` column of each chunk stores the prefix as it was embedded. Read a few, and find the longest:

```sql
SELECT chunk_id, tags, length(tags) AS prefix_characters
FROM chunks
ORDER BY prefix_characters DESC
LIMIT 5;
```

Then replay your failing questions with `duckdb-vectors search`, and compare the rank of the expected chunk with the ranks that you noted before. Five questions show a problem, but they do not measure a gain. For a measure, go to the [evaluation procedure](evaluate-retrieval-procedure). Keep a tag on evidence, and drop it otherwise.

## What about footnotes?

`annotate` writes, for each section, the footnotes that it calls, under `notes`. Put them after the text, so that the chunk still opens with its own words:

```yaml
suffix:
  fields:
    - "notes: $.notes"
bm25: true
```

__No gain shown.__ On a French book of 268,000 words and 665 footnotes, Pass@10 moved by -0.011 [-0.025, +0.003] with the default model and by +0.009 [-0.012, +0.031] with mpnet, as the [footnotes results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/103-footnote-chunking/footnotes-results-workbook.md#do-projected-annotations-help-on-this-book) report. Try them only if the answers of your pages are in the notes. Only footnotes written as `[^1]` are recognized.

## What about a list of topics?

A theme such as "billing" can run through many pages that never write the word. A topic list names up to 50 themes with their other names, and `annotate` finds them in each section, with no model.

```shell
$ duckdb-vectors assess-topics pages
$ duckdb-vectors assess-topics --check
$ duckdb-vectors annotate
```

The first command reads the pages and proposes 20 topics in `.topics.yaml`, at the root of the pages. It never replaces an existing file without `--force`:

```yaml
version: 1
topics:
  - id: returns
    label: Returns
    aliases: [return, refund]
    description: Taking an item back and giving the money back.
```

A person then reviews the list: drop what is layout rather than subject, merge near-duplicates, add the words that searchers use, and rewrite each description. Count about an hour for 20 topics. Freeze your [test questions](evaluate-retrieval-procedure) before, so that the list is not made for them. A `topics` list in the front matter of a page wins over the list found by `annotate`. An agent can also propose topics from [clusters of similar passages](document-clustering-workbook#how-do-groups-become-labels), and give those that you approve. Project it with `topics: $.topics[*]`: the `[*]` joins the labels with commas.

__No gain shown.__ On the same book, with 26 reviewed topics, Pass@10 moved by -0.006 [-0.016, +0.004] and -0.003 [-0.023, +0.018]. Topics remain useful as a [filter](filters-reference), written `{"topics": {"in": ["Returns"]}}`, and to see what a collection is about. When the hierarchy matters, use a [concept scheme](organize-concepts-with-skos-procedure).

## How much slower is indexing?

Title and headings take at most 12% longer to embed with the default model. The [ladder](improve-retrieval-workbook) gives the measured gains.

## Next steps

- [Measure a change](evaluate-retrieval-procedure): keep a tag on evidence.
- [Add contexts written by a model](generate-contextual-tags-procedure): the next step, where the metadata is thin.
- [Tags reference](tags-reference): tags, prefix, JSONPath, sidematter.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): review the values of each tag.
