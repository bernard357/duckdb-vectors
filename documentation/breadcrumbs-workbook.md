---
sidebar_label: Breadcrumbs
description: "The headings above each section, put back in front of its chunk at no cost: when they help and what they were measured to give."
---
# Breadcrumbs

A section titled "Limits" means nothing once it is cut from its page. Its breadcrumbs, the page title and the headings above it, say whose limits. `duckdb-vectors annotate` writes them with no model, and a projection puts them before the chunk. This page says when to use them and what they gave on four corpora. The [annotations hub](annotations-workbook) compares them with the other methods.

## How do breadcrumbs work?

For each section of a Markdown page, `annotate` writes `breadcrumbs`: the titles of the section and of its parent headings, one per line, from the top. It needs no model, runs on every `annotate`, and follows the sections of the chunker, so `chunking.max_depth` sets them. The [tags reference](tags-reference#how-are-breadcrumbs-and-notes-derived) defines the attribute.

```yaml
# deploy-runbook.md.sidematter.yaml, excerpt
sections:
  deploy-runbook/rollback/limits:
    breadcrumbs: |-
      Deploy runbook
      Rollback
      Limits
```

```yaml
prefix:
  fields:
    - "breadcrumbs: $.breadcrumbs"
bm25: true
```

The chunk of the "Limits" section is then embedded with "Deploy runbook / Rollback / Limits" in front of its text, and the keyword index sees the three titles.

## When should I use them?

- The pages have headings, and little or no front matter.
- The failing hits are the right kind of passage from the wrong page, or the right page and the wrong section.
- Section titles repeat across pages: "Overview", "Limits", "Configuration".

They are the first thing to try, because they cost nothing. When they do not close the gap, try a [section context](model-context-workbook).

## How do I add them?

The [projection procedure](project-tags-in-embeddings-procedure#where-do-the-values-come-from) is the canonical sequence. In short:

1. Run `duckdb-vectors annotate`. It needs an `annotation.model` for the contexts, but the breadcrumbs themselves cost no call, and a page whose `crc` is current is not sent to the model again.
2. Add `breadcrumbs: $.breadcrumbs` to `prefix.fields`, with `bm25: true`, and run `index`.
3. Run `annotate --check` in review: it lists the pages whose breadcrumbs no longer match their headings.

The repository ships the scenario `fixtures/scenarios/breadcrumbs.yaml`, and `breadcrumbs-notes-context.yaml` combines them with the notes and a context. The annotation skill writes both for a campaign.

## What gain can you expect?

__Never measurably against, often for, and not often enough to become a default.__ The breadcrumbs were measured through their predecessor, the `section.headings` key, which held the same titles; the issue that renamed it changed the key, not the text. The canonical table, with all 96 tests, is in the [results workbook](tagged-retrieval-results-workbook#do-the-tags-that-cost-nothing-help). In summary, hybrid search, Pass@20, test split, headings against no tag:

| Corpus | potion-256 | MiniLM-384 | bge-small-384 |
| --- | --- | --- | --- |
| Engineering pages, context-dependent questions | +0.055 * | +0.071 * | +0.056 * |
| Contracts and policies, LegalBench-RAG | +0.066 * | +0.116 * | +0.140 * |
| SEC filings, FinanceBench | +0.014 | +0.045 | +0.155 * |
| Code, Anthropic cookbook | +0.040 | +0.032 | +0.010 |

`*` marks a gain that survives the Holm correction over the 96 tests. Every point estimate is positive, and no interval lies below zero. The registered rule for a default asked for a counted gain on three corpora with two embedders: the headings reached three corpora with one embedder, and two with the others, so the default projection stays empty. The title alone gained +0.009 to +0.142, and the title with the headings +0.014 to +0.151, as the [free tags results](metainformation-results-workbook#decision) show.

## What does it cost?

| Item | Measured |
| --- | --- |
| Model calls | None |
| Time to embed | 8% more with potion-256; 12% for the title and the headings together |
| Re-runs | `annotate` refreshes every page in seconds; `index` embeds again only the chunks whose prefix changed |

## What are the limits?

- __Shallow pages.__ A page with one heading gives every chunk the same breadcrumbs, which tell its chunks nothing apart.
- __Generic headings.__ "Overview / Details" carries no information. Breadcrumbs repeat the words of the author, not those of the searcher.
- __Depth.__ The breadcrumbs follow `chunking.max_depth`. Change it, and run `annotate` again before `index`.
- __Markdown only.__ PDF pages have no headings to read.

## Next steps

- Project them with the [projection procedure](project-tags-in-embeddings-procedure).
- Add the footnotes after the chunk with the [notes page](notes-workbook).
- Measure them on your own questions with the [evaluation workbook](evaluation-workbook).
