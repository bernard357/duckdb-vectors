---
description: "What was measured about duckdb-vectors, on which documents, with which result, and how far each result can be trusted."
---
# What was measured

This page sums up our measurements: what helped, what did not, and how sure we are. Each line links to the page with the full figures. You do not need the detailed pages to use the package: they are there so that you can check a claim.

## What helps the search?

The gain is on Pass@k, the share of questions whose right passage is in the first k results. +0.05 means 5 more questions answered out of 100.

| Question | Answer | Sure? | Details |
| --- | --- | --- | --- |
| Is hybrid search better than search by meaning? | Yes: 61% of the passages in the first 5, and 41% by meaning only | One French book, 348 questions | [Chunking](chunking-results-workbook#what-do-the-strategies-score-on-test) |
| Do titles and headings help, put before each passage? | Yes on English pages: +0.010 to +0.155 at 20 for the headings, and never a certain loss. Nothing on the French book | Certain on 3 collections out of 4 | [Free tags](metainformation-results-workbook#test-results) |
| Does a context written by a model help? | On English pages, +0.037 to +0.124 at 20. A loss on the French book | Certain on some pairs of collection and model | [Tagged retrieval](tagged-retrieval-results-workbook#how-much-do-tags-improve-retrieval) |
| Can this context be shorter? | On code, yes. On prose, it keeps a third of the gain or less | Certain with one of two models | [Context prompt](context-prompt-results-workbook#does-a-shorter-context-keep-the-gain) |
| Is there a better way to cut the pages? | None that wins at an equal number of words | One French book | [Chunking](chunking-results-workbook#which-strategy-is-recommended-for-this-book) |
| Do footnotes help, put after the passage that calls them? | Not shown | One French book | [Footnotes](footnotes-results-workbook#do-projected-annotations-help-on-this-book) |
| Does a list of topics help the ranking? | Not shown | One French book | [Footnotes](footnotes-results-workbook#do-projected-annotations-help-on-this-book) |
| Does a concept scheme help the ranking? | No: -0.018 to -0.038 at 10 | The loss is certain with one of two models | [Concepts](organize-concepts-with-skos-procedure#what-does-a-scheme-do-to-the-ranking) |

[Improve retrieval step by step](improve-retrieval-workbook) turns these answers into an order of work.

## How fast is it?

On a MacBook Pro M1 of 2021, with the default model:

| Operation | Time |
| --- | --- |
| A search among 1,000 passages | 26 ms |
| A search among 100,000 passages | about 105 ms |
| A search through the MCP server, after the first | 45 ms |
| The first index of 247 files | 3.6 s |
| Indexing them again with no change | 1 s |

The [performance workbook](performance-workbook) has the other sizes, and the commands to measure your machine.

## On which documents?

| Collection | Language | Can you get it? |
| --- | --- | --- |
| Code of the Anthropic cookbook, 737 passages | English | Yes, public |
| Contracts and policies, LegalBench-RAG | English | Yes, public |
| SEC filings, FinanceBench | English | Yes, public |
| Engineering pages of a team | English | No, private |
| One book, *Homo sapiens var. hortus*, 268,000 words | French | The book has its own license, and is not in the repository |

## How far can I trust it?

The rules were written before most of the runs, the test questions were kept apart, and each gain has its interval, with a correction for the number of tests. [How gains are measured](evaluation-workbook) explains the method.

There are limits:

- __A model wrote part of the questions and judged many of the passages.__ Real users ask in other ways.
- __The gains come from two or three small embedding models.__ A larger one may gain less, or more.
- __Outside English, there is one French book.__ It behaves differently from the English collections.
- __Some results are not decided.__ "Not shown" means that we saw no gain, not that there is none.
- __A reranker and other fusion constants were not measured.__

So the best evidence is yours. [Measure a change](evaluate-retrieval-procedure) shows how to test on your own documents and questions.

## Where are the detailed pages?

| Page | What it holds |
| --- | --- |
| [Tagged retrieval results](tagged-retrieval-results-workbook) | The main benchmark, on four collections |
| [Tagged retrieval background](tagged-retrieval-background-workbook) | The published work, the hypotheses and the costs |
| [Reproduce the tagged benchmark](reproduce-tagged-retrieval-procedure) | The commands of the main benchmark |
| [Free tags experiment](metainformation-evaluation-procedure) and [its results](metainformation-results-workbook) | Titles, headings and paths, which cost no model call |
| [Chunking results](chunking-results-workbook) | Ways to cut a book |
| [Footnotes results](footnotes-results-workbook) | Footnotes, contexts and topics on the same book |
| [Context prompt results](context-prompt-results-workbook) | Shorter prompts for the contexts |

Some of these pages use the names that the options had at the time of the run. The [upgrade notes](upgrade-reference) give the current ones.

## Next steps

- [Improve retrieval step by step](improve-retrieval-workbook): what to try first.
- [Measure a change](evaluate-retrieval-procedure): test on your own questions.
- [Design decisions](design-decisions-workbook): the choices that rest on these measurements.
