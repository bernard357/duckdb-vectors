---
sidebar_label: Improve retrieval step by step
description: "What to try, in which order, when a search returns the wrong passages: each method with its measured gain, its cost and its limits."
---
# Improve retrieval step by step

A chunk cut from its page loses what the page said around it: the product, the chapter, the year. Several methods put some of that back before the chunk is embedded. They do not all work. This page puts them in the order to try them, by measured gain and by cost. Stop at the first step that answers your questions.

First, make sure that this is your problem. The [troubleshooting procedure](troubleshoot-retrieval-procedure) tells it apart from missing content and other causes.

## What should I try, and in which order?

| Step | Method | Measured gain in hybrid search | Cost | How |
| --- | --- | --- | --- | --- |
| 1 | The title and the headings of the page | +0.010 to +0.155 for the headings, positive on 4 collections out of 4 | No model; up to 12% more time to embed | [Add the metadata you have](project-tags-in-embeddings-procedure) |
| 2 | Metadata that people name in their questions: product, company, contract, year | Up to +0.141 on contracts and +0.127 on filings, where questions name it. Nothing on code, where they do not, and nothing on filings with the default model | Filling it in, if the pages lack it | [Add the metadata you have](project-tags-in-embeddings-procedure#which-values-deserve-a-tag) |
| 3 | A short context written by a model for each section | +0.037 to +0.124 on English pages; a loss on a French book | One model call per section, 17% to 21% more time to embed | [Add contexts written by a model](generate-contextual-tags-procedure) |

The gain is on Pass@20: the share of questions whose right passage is in the first 20 results. A gain of +0.05 means 5 more questions answered out of 100. Not every gain in these ranges is large enough to be certain. [What was measured](evidence-workbook) says how sure each one is.

Between two steps, [measure the change on your own questions](evaluate-retrieval-procedure). No method helps everywhere, and none is on by default for this reason.

## Which methods are not worth starting with?

We measured three more, and none showed a gain. They remain available, because one book is not every collection.

| Method | Measured, on one French book | When it may still be worth a test |
| --- | --- | --- |
| [Footnotes](project-tags-in-embeddings-procedure#what-about-footnotes) put after the chunk that calls them | No gain shown: -0.011 and +0.009 with two models | The answers are in notes, far from their call |
| [A list of topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics) put before the chunk | No gain shown: -0.006 and -0.003 | Questions name a theme that the pages never spell out |
| [A concept scheme (SKOS)](organize-concepts-with-skos-procedure) put around the chunk | __A loss__: -0.018 to -0.038, certain with one of two models | Not for ranking. Use it to browse and to filter |

These figures are on Pass@10, from the [footnotes results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/103-footnote-chunking/footnotes-results-workbook.md#do-projected-annotations-help-on-this-book) and the [concept scheme page](organize-concepts-with-skos-procedure#what-does-a-scheme-do-to-the-ranking). A reranker, that is a model that sorts the results again, is not included and not measured.

## Why do the title and the headings come first?

They cost nothing, every Markdown page has them, and they never lost. A section named "Limits" says nothing alone. With "Deploy runbook, Rollback, Limits" in front of it, the search knows whose limits they are.

| Collection | Headings, default model | Headings, bge-small |
| --- | --- | --- |
| Engineering pages, private | +0.055 * | +0.056 * |
| Contracts and policies, LegalBench-RAG | +0.066 * | +0.140 * |
| SEC filings, FinanceBench | +0.014 | +0.155 * |
| Code, Anthropic cookbook | +0.040 | +0.010 |

A star marks a gain that remains after the correction for the number of tests. The full table is in the [results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/64-tagged-retrieval/tagged-retrieval-results-workbook.md#do-the-tags-that-cost-nothing-help).

They cannot help when a page has a single heading, when headings are all "Overview" and "Details", or when the document is a PDF file, which has no headings to read. Go to the next step then.

## When is a context written by a model worth it?

When the pages carry little metadata, their sections are short, and several pages hold nearly the same passage: two contracts, two runbooks, two versions of a policy.

| Collection | Gain with the default model and bge-small | Certain? |
| --- | --- | --- |
| Engineering pages, private | +0.074 to +0.088 | With both |
| Contracts and policies, LegalBench-RAG | +0.037 to +0.121 | With bge-small only |
| SEC filings, FinanceBench | +0.050 to +0.124 | With bge-small only |
| Code, Anthropic cookbook | 33% to 62% fewer missed questions | Reproduces the result that Anthropic published |

Two cautions:

- __Language.__ On a French book, contexts written in English cost 0.030 to 0.034 of Pass@10. Contexts in French lost less, and did not help. See [the prompt](generate-contextual-tags-procedure#how-to-write-your-own-prompt).
- __Privacy.__ Every page is sent to the model provider, unless the model is local.

Writing the contexts of 360 sections of that book cost $2.48 with Claude Haiku 4.5.

## Would another embedding model do better?

Perhaps, and it is a separate test. A larger model helps most with long chunks and subtle questions, and costs time at each indexing. The [embedders reference](embedders-reference#which-model-for-long-chunks) compares them. Change one thing at a time: the model, or the metadata.

## Can an agent do this for me?

Two of the [agent skills](agents-reference#skills) of the repository help here. `skills/annotate-duckdb-vectors/` looks at a folder, proposes the metadata, runs the commands and prepares the variants to compare. `skills/evaluate-duckdb-vectors/` compares them and prints the gains. A person still reviews the questions and the lists of terms. The [skills procedure](setup-skills-search-procedure) shows how to give skills to an agent.

## Next steps

- [Add the metadata you have](project-tags-in-embeddings-procedure): steps 1 and 2.
- [Add contexts written by a model](generate-contextual-tags-procedure): step 3.
- [Measure a change](evaluate-retrieval-procedure): keep what helps, drop the rest.
- [How gains are measured](evaluation-workbook): what a gain means here.
