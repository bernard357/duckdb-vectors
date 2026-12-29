---
description: "What a tag is, how the prefix is built, how metadata is merged and which keys are reserved."
budget: 2650
---
# Tags

This page is the reference of concepts of tagged retrieval in `duckdb-vectors`: what a tag is, how the prefix is built, how the metadata of a document is merged, and which keys are reserved. It does not say what to do when a search fails. The [troubleshooting procedure](troubleshoot-retrieval-procedure) does, and it leads to the procedures that apply the concepts, in the order of their cost: [project tags](project-tags-in-embeddings-procedure), [evaluate retrieval](evaluate-retrieval-procedure) and [generate contextual tags](generate-contextual-tags-procedure).

## What is tagged retrieval?

Tagged retrieval puts context back in front of a chunk before it is embedded. It is a deterministic variant of Anthropic's [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval): the context comes from the front matter of the page, and no language model runs while you index. Indexing stays offline and repeatable.

Three terms are used consistently in the documentation:

- A __tag__ is a short `label: value` pair taken from the front matter of a page.
- A __section context__ is a sentence that situates one section in its page. It is stored as metadata of that section, and it is indexed like any other tag.
- The __prefix__ is the block of tag lines put in front of the chunk text before embedding.

Adopters meet the practice in four layers, ordered by cost: project the metadata that you already have, measure on your own questions, generate contextual tags with a model where the metadata is thin, and keep the tags fresh in continuous integration. The procedures of the follow-up section carry them.

## What is a tag for?

Chunking removes context. A chunk that says "the refund window is 30 days" no longer says which product or which audience it belongs to, so a search for the enterprise plan can return the consumer chunk. A tag restores that context. With tagged retrieval each chunk is embedded as its tags followed by its text:

```text
product: Atlas
audience: finance, support
The refund window is 30 days from the invoice date.
```

Only the embedded text changes. The chunk stored in the index, and the text returned to the caller, stay the raw chunk.

A tag helps when its value is something a searcher says, or something that separates chunks the searcher would confuse: a product, a company, a news source. A tag that every document shares adds noise, because it separates nothing. A tag shared by several documents that have something in common is what you want. A tag with a different value on every document does no harm by itself: a title can match words in a query, while an opaque code such as `REF-001` cannot.

## How are tags declared?

Tagging is off by default, and an index built without it is the same as before. A tag is declared as a `label: $.path` pair, where the path is a JSONPath expression evaluated over the metadata of the document. Each pair goes either before the chunk text, in the prefix, or after it, in the suffix:

| Placement | Manifest key | Flag | `Settings` argument | Environment variable |
| --- | --- | --- | --- | --- |
| Before the text | `prefix.fields` | `--prefix-field` | `prefix_fields` | `DUCKDB_VECTORS_PREFIX_FIELDS` |
| After the text | `suffix.fields` | `--suffix-field` | `suffix_fields` | `DUCKDB_VECTORS_SUFFIX_FIELDS` |

Each list is ordered, and the order is the order of the lines in its block. A flag wins over the environment, which wins over the manifest. The [projection procedure](project-tags-in-embeddings-procedure#step-1-declare-the-tags) shows the forms.

The embedded text is the prefix block, a blank line, the chunk text, a blank line and the suffix block. A block with no value is left out, with its blank line. A value of several lines, such as breadcrumbs or notes, keeps its first line after the label and puts each other line under it, indented by two spaces:

```text
breadcrumbs: Deployment runbook
  Rollback

To roll back a release, ...

notes: [^canary]: The canary step runs on 5% of the hosts.
```

Four rules describe the behavior:

- A tag whose path finds nothing in a document is left out of the block of that document.
- Changing a list, a value or a placement embeds again only the chunks whose embedded text changed. `add_texts` and `put_vectors` tag too, from the metadata that you pass.
- By default the tags only change the embedding. `--bm25`, `bm25: true` in the manifest, or `DUCKDB_VECTORS_BM25=true`, also matches the values of both blocks in the exact-token keyword search.
- The keyword index is built by the process that indexes, and a search follows whatever index the file holds. Indexing again with the other `bm25` setting rebuilds it, even when no page changed.

## Which JSONPath expressions work?

`duckdb-vectors` evaluates paths with the JSON engine of DuckDB, tested on DuckDB 2.0. It supports the common subset of JSONPath, not the whole of [RFC 9535](https://www.rfc-editor.org/rfc/rfc9535).

| Front matter shape | Path | Result |
| --- | --- | --- |
| Top-level key | `$.title` | The value |
| Nested key | `$.product.name` | The value |
| Array | `$.audience[*]` | Every item, joined with commas |
| One array item | `$.audience[0]`, `$.audience[#-1]` | First and last item |
| Array of objects | `$.authors[*].name` | Every `name`, joined with commas |
| Nested arrays | `$.matrix[*][*]` | Flattened, joined with commas |
| Key with a hyphen or a space | `$."my-key"` | The value |
| Any depth | `$..name` | Every `name` below the root |
| Missing key | `$.missing` | No tag for that document |

Dates are ISO text. PDF files expose their document information as `$.title`, `$.author`, `$.subject` and `$.keywords`, when the file declares them, so the same paths work on PDF and Markdown files. Filter expressions such as `$.authors[?(@.name=='x')]` and bracket-quoted keys such as `$['title']` are rejected by DuckDB. Use the quoted dot form instead.

## How to give each section its own context?

Front matter describes a whole page, so its tags are the same for every chunk of the page. A Markdown page can also carry metadata for one section only, under the reserved `sections` key. Each entry is keyed by the section path that the chunker reports in the `section_path` of each chunk:

```yaml
---
title: Deployment runbook
sections:
  deployment-runbook/rollback:
    context: How to roll back a failed Cedar release, after the canary step.
---
```

The chunker merges each entry into the chunks of that section, so `$.context` is a tag like any other:

```shell
$ duckdb-vectors index ./docs --recursive \
    --prefix-field "context: $.context" --bm25
```

A key is matched to a section after both are reduced to their letters and digits: `skill-md-only` finds `skill.md-only`, `duckdb-s3` finds `duckdbs3`, and `destroy-retain` finds `destroyretain`. This lets the sidematter producer keep its dashed spelling and the chunker keep its own slugs, without rewriting either. When both spellings are present, the exact key wins. A key that still matches no section is reported once per document, with a count of such keys, so a renamed heading does not fail silently.

When you rename a heading, its section path changes, and the old key no longer matches. Renaming a heading changes the page body, so `duckdb-vectors annotate --check` lists the page as stale. Run `duckdb-vectors annotate` on it: contexts are written under the slugs of the chunker, and the contexts of sections that no longer exist are dropped. If the contexts come from another producer, then regenerate the sidematter file with that producer, or rename the key by hand. The [generation procedure](generate-contextual-tags-procedure#how-to-keep-tags-fresh) explains how to find stale pages.

Writing a context like this for every section, with a language model that reads each page once, is Anthropic's Contextual Retrieval moved upstream of indexing. The [generation procedure](generate-contextual-tags-procedure) does it, and the [evaluation procedure](evaluate-retrieval-procedure) measures the result on your own questions.

## Where can tags live besides the front matter?

In a sidematter file: a YAML file next to the document, named after it with `.sidematter.yaml` added, such as `deployment-runbook.md.sidematter.yaml`. The indexer merges it into the metadata of the document, so tags written by a model stay out of the file that people edit, and a document that has no front matter, such as a PDF file, can still carry them.

```yaml
# deployment-runbook.md.sidematter.yaml
retrieval:
  product: Cedar
sections:
  deployment-runbook/rollback:
    context: How to roll back a failed Cedar release, after the canary step.
```

The metadata of a document is read in this order: the native metadata (the front matter of a Markdown page, the document information of a PDF file), then the sidematter, then the entry of `sections` for the chunk's section, or of `pages` for a PDF page. The native metadata wins on a collision: when the same key path holds a different value in both places, the native value is kept and a warning names the document and the key. A sidematter file whose document is missing is reported as a warning. So is a front matter or a sidematter file that does not parse, or that holds an impossible value such as `date: 2026-13-45`: it gives no metadata, and the text of the document is indexed. Every field expression and every SQL filter then works the same, whichever file the value came from. The [generation procedure](generate-contextual-tags-procedure) writes its tags to sidematter files by default. This is the only definition of sidematter in the documentation: the other pages link here.

## How are breadcrumbs and notes derived?

`duckdb-vectors annotate` writes two attributes for each section of a Markdown page, under its entry of `sections` in the sidematter, without a language model, on every run:

- `breadcrumbs` holds the titles of the section and of its parent headings, one per line, from the top. A footnote call in a title is left out.
- `notes` holds the footnotes that the section calls, one definition per line, in the order of their first call. A call in the heading comes first, and a note that calls another note brings that note too. A call with no definition, a definition that nothing calls and a `[^label]` in fenced code add nothing.

The sections are those of the chunker, so `chunking.max_depth` sets them, and every window of a section shares its attributes. When the front matter already holds a value for a section, `annotate` does not write it to the sidematter, and the front matter wins. `annotate --check` reports a page whose stored attributes differ from what the page and `chunking.max_depth` give now. The chunk text keeps its calls and its definitions, so the notes reach the embedding only when a field projects them, for example `--suffix-field "notes: $.notes"`.

## Which keys are reserved?

These keys mean something to the chunkers and the scripts; use them for nothing else.

| Key | Where | Meaning |
| --- | --- | --- |
| `sections` | Front matter or sidematter of a Markdown page | Metadata for the chunks of one section, keyed by `section_path`. Never copied into chunk metadata as such. |
| `pages` | Sidematter of a PDF file | Metadata for the chunks of one page, keyed by the 1-based page number. |
| `retrieval` | Front matter or sidematter | Values derived by a model or a script, such as a product; contexts sit at `context`. They stay apart from the tags that people wrote. |
| `assigned` | `assign_labels` | Approved `topics` and `skos.subject`, added to the others. |
| `crc` | Front matter or sidematter | Fingerprint of the page text, written by the curation scripts to tell whether the tags are current. |
| `document.title` | Added by the Markdown and PDF chunkers | The `title` of the front matter, else the first H1 of the page, else the file name without extension. For a PDF, the title of the document information, else the file name without extension. |
| `document.locator` | Added by every chunker | The scheme-prefixed locator of the file, such as `file://faq/billing.md`; `memory://` names content injected by software. |
| `document.path` | Added by every chunker, deprecated | The path of the file relative to the indexed folder, without extension, with its separators. Prefer `document.locator`. |
| `element_path` | Added by the XML chunker | The path of a section element from the document root, such as `article/body/sec[2]`; `[n]` is the position among same-named siblings, written when greater than 1. |
| `tag` | Added by the XML chunker | The local name of the section element, such as `sec`. |
| `breadcrumbs` | Entry of `sections`, written by `annotate` | The titles of the headings above the section and of its own heading, one per line, from the top. |
| `notes` | Entry of `sections`, written by `annotate` | The GFM footnotes that the section calls, one `[^label]: text` per line, the calls of the heading first. |
| `skos` | `annotate`, then `index` | The concepts of a [SKOS scheme](organize-concepts-with-skos-procedure) and their labels. |
| `memory` | [Notes](python-api-reference#keep-notes) | Its id and attributes, such as `memory.tags` or `memory.sources`. |
| `topics` | Front matter, or `annotate` | Labels from `.topics.yaml`; a section adds to its page. |

The name `document` is reserved: it wins over a front matter key of the same name. For example, `--prefix-field "title: $.document.title" --prefix-field "breadcrumbs: $.breadcrumbs"` puts the title and the position of each section in front of its text. A mapping that a page keeps under `document` keeps its other keys. Without a tag field, the embedded text, the etag and the vector of a chunk do not change; only the stored `metadata` of the chunk gains these keys. These keys cost nothing to produce; the [projection procedure](project-tags-in-embeddings-procedure#where-do-the-values-come-from) uses them as tags, and the [results workbook](https://github.com/bernard357/duckdb-vectors/blob/main/specs/64-tagged-retrieval/tagged-retrieval-results-workbook.md#how-much-do-tags-improve-retrieval) measures them.

## Who should write the tags?

People write the best tags, because they know the words that searchers use. Use the existing front matter, and fill it in where sparse.

A language model can write section contexts when pages have little front matter: `duckdb-vectors annotate` does it, and the [generation procedure](generate-contextual-tags-procedure) explains how. Keep what a model writes under its own key, `$.retrieval`, so that derived values never mix with tags written by people. Page-level tags that a model derived did not help on our pages, and the command was removed. Only a run on your own questions shows that a tag helps.

## How to control the tag vocabulary?

Tags only group documents when the same thing is always written the same way. `Enterprise`, `enterprise plan` and `Ent.` count as three values and split a group that should be one. Agree on a list of allowed values for each tag, check the front matter against it in review, and prefer a short fixed list, as [topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics) do.

If a language model proposes tags, compare them with the native tags before you trust them, and discard answers such as "Other" or "None": a tag that says nothing tells a search nothing. The [inspection procedure](inspect-knowledge-base-procedure#step-3-review-the-values-of-each-tag) lists the values of each tag, so you can spot variants.

## How long can the prefix be?

The prefix has no length cap, because truncating it would silently drop a tag you chose. The limit that matters is the input window of the embedding model, and models cut input beyond it. With fastembed 0.9.0, MiniLM cuts at 128 tokens, embeddinggemma at 2,048, and the other models of the [embedders reference](embedders-reference) at 512. A long prefix pushes the end of the chunk out of the window.

The `tags` report warns when prefix plus chunk probably exceeds the window of the active model, estimated at four characters per token. Keep the prefix to the few tags that matter. The benchmark found no reliable difference between putting the tags before or after the chunk text, except for transformers, as the last section explains.

## Can tags be used in SQL queries?

Yes. The front matter of a page is also stored as JSON in the `metadata` column of each of its chunks, and section metadata is merged into the chunks of that section. A plain `SELECT` can filter on any of it, whether or not the tag is embedded:

```sql
SELECT locator, title
FROM kb_chunks
WHERE json_extract_string(metadata, '$.kind') = 'policy';
```

The [ranking SQL reference](ranking-sql-reference) shows how to inject such a filter into a search, or into the ranking itself.

## See also

- [Improve retrieval step by step](improve-retrieval-workbook): the methods, by measured gain.
- [Project tags in embeddings](project-tags-in-embeddings-procedure): declare tags and read the tags report.
- [Generate contextual tags](generate-contextual-tags-procedure): write section contexts.
- [Settings](settings-reference): the settings that control tags.
