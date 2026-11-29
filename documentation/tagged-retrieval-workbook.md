# Tagged retrieval workbook

This workbook is the reference of concepts of tagged retrieval in `duckdb-vectors`: what a tag is, how the prefix is built, how the metadata of a document is merged, and which keys are reserved. It does not say what to do when a search fails. The [troubleshooting procedure](troubleshoot-retrieval-procedure) does, and it leads to the procedures that apply the concepts, in the order of their cost: [project tags](project-tags-in-embeddings-procedure), [evaluate retrieval](evaluate-retrieval-procedure) and [generate contextual tags](generate-contextual-tags-procedure).

- [What is tagged retrieval?](#what-is-tagged-retrieval)
- [What is a tag for?](#what-is-a-tag-for)
- [How are tags declared?](#how-are-tags-declared)
- [Which JSONPath expressions work?](#which-jsonpath-expressions-work)
- [How to give each section its own context?](#how-to-give-each-section-its-own-context)
- [Where can tags live besides the front matter?](#where-can-tags-live-besides-the-front-matter)
- [Which keys are reserved?](#which-keys-are-reserved)
- [Who should write the tags?](#who-should-write-the-tags)
- [How to control the tag vocabulary?](#how-to-control-the-tag-vocabulary)
- [How long can the prefix be?](#how-long-can-the-prefix-be)
- [Can tags be used in SQL queries?](#can-tags-be-used-in-sql-queries)
- [What does published work show?](#what-does-published-work-show)
- [What do we expect, and what did our runs find?](#what-do-we-expect-and-what-did-our-runs-find)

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

Tagging is off by default, and an index built without it is the same as before. A tag is declared as a `label: $.path` pair, where the path is a JSONPath expression evaluated over the metadata of the document. The list of pairs is ordered, and the order is the order of the lines in the prefix. It is given to the indexer with `--tag-field`, to `Settings` as `tag_fields`, or in the environment as `DUCKDB_VECTORS_TAG_FIELDS`. The [projection procedure](project-tags-in-embeddings-procedure#step-1-declare-the-tags) shows the three forms.

Four rules describe the behavior:

- A tag whose path finds nothing in a document is left out of the prefix of that document.
- Changing the list, or a value, embeds again only the chunks whose prefix changed. `add_texts` and `put_vectors` tag too, from the metadata that you pass.
- By default the tags only change the embedding. `--tag-bm25`, or `DUCKDB_VECTORS_TAG_BM25=true`, also matches them in the exact-token keyword search.
- The keyword index is built by the process that indexes, and a search follows whatever index the file holds. Indexing again with the other `--tag-bm25` setting rebuilds it, even when no page changed.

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
    retrieval:
      context: How to roll back a failed Cedar release, after the canary step.
---
```

The chunker merges each entry into the chunks of that section, so `$.retrieval.context` is a tag like any other:

```shell
$ duckdb-vectors index ./docs --recursive \
    --tag-field "context: $.retrieval.context" --tag-bm25
```

An entry whose path matches no section is logged as a warning, so a renamed heading does not fail silently. Writing a context like this for every section, with a language model that reads each page once, is Anthropic's Contextual Retrieval moved upstream of indexing. The [generation procedure](generate-contextual-tags-procedure) does it, and the [evaluation procedure](evaluate-retrieval-procedure) measures the result on your own questions.

## Where can tags live besides the front matter?

In a sidematter file: a YAML file next to the document, named after it with `.sidematter.yaml` added, such as `deployment-runbook.md.sidematter.yaml`. The indexer merges it into the metadata of the document, so tags written by a model stay out of the file that people edit, and a document that has no front matter, such as a PDF file, can still carry them.

```yaml
# deployment-runbook.md.sidematter.yaml
retrieval:
  product: Cedar
sections:
  deployment-runbook/rollback:
    retrieval:
      context: How to roll back a failed Cedar release, after the canary step.
```

The metadata of a document is read in this order: the native metadata (the front matter of a Markdown page, the document information of a PDF file), then the sidematter, then the entry of `sections` for the chunk's section, or of `pages` for a PDF page. The native metadata wins on a collision: when the same key path holds a different value in both places, the native value is kept and a warning names the document and the key. A sidematter file whose document is missing is reported as a warning. Every `--tag-field` expression and every SQL filter then works the same, whichever file the value came from. The [generation procedure](generate-contextual-tags-procedure) writes its tags to sidematter files by default. This is the only definition of sidematter in the documentation: the other pages link here.

## Which keys are reserved?

Some keys of the metadata have a meaning for the chunkers and the scripts, so do not use them for other purposes.

| Key | Where | Meaning |
| --- | --- | --- |
| `sections` | Front matter or sidematter of a Markdown page | Metadata for the chunks of one section, keyed by `section_path`. Never copied into chunk metadata as such. |
| `pages` | Sidematter of a PDF file | Metadata for the chunks of one page, keyed by the 1-based page number. |
| `retrieval` | Front matter or sidematter | Values derived by a model or a script for retrieval, such as `retrieval.context`. They stay apart from the tags that people wrote. |
| `crc` | Front matter or sidematter | Fingerprint of the page text, written by the curation scripts to tell whether the tags are current. |
| `document.title`, `document.path` | Added by the chunkers to every chunk | The title of the page, and its path relative to the indexed folder. |
| `section.headings` | Added by the Markdown chunker | The headings of the section, from H1 down, joined with ` > `. |

The names `document` and `section` are reserved: they win over a front matter key of the same name. The [user guide](duckdb-vectors-guide#chunkers) gives the fallback order of the title. The three keys added by the chunkers cost nothing to produce, and the [projection procedure](project-tags-in-embeddings-procedure#where-do-the-values-come-from) shows how to use them as tags.

## Who should write the tags?

People write the best tags, because they know the words that searchers use. Use the front matter that already exists, and fill it in where it is sparse.

A language model can derive more tags when pages have little front matter. Keep what it writes under its own key, such as `$.retrieval.product`, so that derived values never mix with tags written by people. The [generation procedure](generate-contextual-tags-procedure#option-derive-page-tags) explains how, and reports that on our pages derived page tags did not help. Agreement between two passes shows that a tag is consistent. It does not show that the tag helps, and only a run on your own questions does.

## How to control the tag vocabulary?

Tags only group documents when the same thing is always written the same way. `Enterprise`, `enterprise plan` and `Ent.` count as three values and split a group that should be one. Agree on a list of allowed values for each tag, check the front matter against it in review, and prefer a short fixed list over free text.

If a language model proposes tags, compare them with the native tags before you trust them, and discard answers such as "Other" or "None": a tag that says nothing tells a search nothing. The [inspection procedure](inspect-knowledge-base-procedure#step-3-review-the-values-of-each-tag) lists the values of each tag, so you can spot variants.

## How long can the prefix be?

The prefix has no length cap, because truncating it would silently drop a tag you chose. The limit that matters is the input window of the embedding model, and models cut input beyond it. With fastembed 0.9.1 every model cuts at 512 tokens, the default static model included, and the two paraphrase-multilingual models were trained on 128. A long prefix pushes the end of the chunk out of the window.

The `tags` report warns when prefix plus chunk probably exceeds the window of the active model, estimated at four characters per token. Keep the prefix to the few tags that matter. The benchmark found no reliable difference between putting the tags before or after the chunk text, except for transformers, as the last section explains.

## Can tags be used in SQL queries?

Yes. The front matter of a page is also stored as JSON in the `metadata` column of each of its chunks, and section metadata is merged into the chunks of that section. A plain `SELECT` can filter on any of it, whether or not the tag is embedded:

```sql
SELECT source, title
FROM chunks
WHERE json_extract_string(metadata, '$.kind') = 'policy';
```

The [user guide](duckdb-vectors-guide) shows how to inject such a filter into a search, or into the ranking itself.

## What does published work show?

Four sources frame the practice. Every figure below was read from the cited source on 2026-11-16.

__Contextual Retrieval.__ [Anthropic](https://www.anthropic.com/news/contextual-retrieval) prepends a chunk-specific explanation, written by Claude 3 Haiku, to each chunk before embedding it and before building the BM25 index. The context is usually 50 to 100 tokens. Results are the failure rate at top 20 (1 minus recall@20), averaged over codebases, fiction, ArXiv papers and science papers, with Gemini Text 004 as the best embedder:

| Configuration | Failure rate at top 20 | Reduction |
| --- | --- | --- |
| Baseline (embeddings and BM25) | 5.7% | |
| Contextual embeddings | 3.7% | 35% |
| Contextual embeddings and contextual BM25 | 2.9% | 49% |
| Both, plus a reranker | 1.9% | 67% |

Three details matter. The cost is one language model call per chunk, which prompt caching brings to about $1.02 per million document tokens under the assumptions of the post. The post tried 5, 10 and 20 chunks and found 20 the best, which is the basis for our default top-K of 20. And the authors report that generic document summaries gave very limited gains, so the benefit comes from chunk-specific disambiguation, not from any text about the document. The [cookbook](https://github.com/anthropics/claude-cookbooks/tree/main/capabilities/contextual-embeddings) ships the code set that we reuse: 90 files from 9 repositories, 737 chunks, and 248 queries with golden chunks.

__Metadata as text.__ [Yousuf et al., ECIR 2026](https://arxiv.org/abs/2601.11863) compare metadata flattened into the embedded text as a prefix or a suffix, a dual encoder, late fusion, and metadata-aware query reformulation, on SEC filings. They report that prefixing and the unified embedding consistently beat plain-text baselines. Their embedding-space analysis attributes the gain to higher cohesion within a document, less confusion between documents, and a wider gap between relevant and irrelevant chunks. They tested one corpus type, so how far the result carries is an open question.

__Free structure against a language model call.__ Two preprints from single teams, without independent reproduction as far as we know, compare a model call per chunk with structure that costs nothing:

- [Upgrade the Retriever First](https://arxiv.org/abs/2603.23533) (arXiv v4, October 2026, a confirmatory study with a plan published before indexing, 951 Qasper and 235 FreshStack questions, eight retrievers). Under a hybrid retriever, enrichment by a 7B model beats a free section-path prefix by 5.5 recall points on Qasper, but the gain on FreshStack (2.7) does not survive the Holm adjustment. Under the two strongest retrievers, the intervals fall within the equivalence margins. Under BM25 enrichment gains 8.7 points. The authors withdrew their v1 and v2 results.
- [Structure-aware chunking with title-chain prefixes](https://arxiv.org/abs/2608.00824) reports MRR@5 rising from 0.374 to 0.463 on 1,600 queries over a production Markdown knowledge base, with zero model calls. It warns that a prefix on/off ablation can corrupt the relevance annotation, because stripping the prefix removes the signal that annotators need.

They set the bar: a deterministic prefix has to be compared with a model call, not only with no prefix.

__Other sources.__ [MultiHop-RAG](https://arxiv.org/abs/2401.15391) (Tang and Yang, 2024) has 2,556 multi-hop queries over news articles with metadata (author, category, publication date, source, title), under the ODC-BY licence. It serves as a corpus with native tags. A 2025 paper by Dadopoulos and Ladas is cited in the tracking issue, but the only match found is an SSRN paper on annual reports whose page returned HTTP 403. It stays uncited until someone confirms what it measures.

## What do we expect, and what did our runs find?

The hypotheses were fixed before the benchmark, each one falsifiable, and negative results are reported. The verdicts come from the [performance workbook](performance-workbook#how-much-do-tags-improve-retrieval), which gives every run with its intervals.

| Id | Hypothesis | Verdict |
| --- | --- | --- |
| H1 | Tags reduce failure@20 on tag-rich corpora | Holds when queries use the words the tags carry, and can fail otherwise |
| H2 | Gains are larger for small static embedders than for large transformers | Not supported |
| H3 | Tagged BM25 adds gain on top of tagged embeddings | Holds in part |
| H4 | Tags recover at least 50% of the gain of model-written contexts at near-zero cost | Not supported |
| H5 | Corpus statistics predict which tags help | Holds for the share of queries that mention a tag's values, not for embedding separation |

Two results differ from the published work. Tags placed before the chunk text moved the scores of a transformer far more than tags placed after it, in both directions. And a title-like tag, unique to each document, did no harm.

Constraints on reading the results:

- The code set has native tags only through a join on the evaluation file (repository, path).
- The `engineering-brain` corpus has one front matter key per page, `topic`, which is nearly an identifier, so its useful tags are derived by a language model and live under their own key.
- Every fastembed 0.9.1 model truncates input at 512 tokens, so a long prefix can push chunk text out of the window.

## Follow-up

- [Troubleshoot a search that returns the wrong passages](troubleshoot-retrieval-procedure): the entry point, from the symptom to the layer.
- [Project tags in embeddings](project-tags-in-embeddings-procedure): the first layer, with no model call.
- [Evaluate retrieval on your own queries](evaluate-retrieval-procedure): keep a tag on evidence.
- [Generate contextual tags](generate-contextual-tags-procedure): write section contexts offline, and keep them fresh.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): review tags, their distribution, and search results.
- [Build a knowledge base](build-knowledge-base-procedure): the end-to-end procedure that uses tags.
- [Performance workbook](performance-workbook): the measured results.
- [User guide](duckdb-vectors-guide): the indexing and search reference.
- [Issue #64](https://github.com/bernard357/duckdb-vectors/issues/64): the tracking issue of this work.
