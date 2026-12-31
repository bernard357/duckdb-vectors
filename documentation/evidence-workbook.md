---
description: "What was measured about duckdb-vectors: what improves the search, how fast it is, and how far each result can be trusted."
---
# What was measured

This page helps you decide what to turn on, and how much to trust our figures. You need none of the full records to use the package.

## What helps the search?

The gain is on Pass@k, the share of questions whose right passage is in the first k results. +0.05 means 5 more questions answered out of 100.

| Choice | Our advice | What we saw |
| --- | --- | --- |
| Search by meaning and by word together | Keep it, it is the default | 61% of the passages in the first 5, against 41% by meaning only, on one French book |
| Titles and headings before each passage | Turn it on first: it costs no model call | +0.010 to +0.155 at 20 for the headings on English pages, and nothing on the French book |
| A context written by a model | Try it when the first step is not enough, and measure | +0.037 to +0.124 at 20 on English pages, and a loss on the French book |
| Another way to cut the pages | Keep the default | No other strategy wins at an equal number of words |
| Footnotes, topics or concepts in the embedding | Leave them out. Use topics and concepts to filter | No gain shown, and a loss of 0.018 to 0.038 at 10 for concepts |

[Improve retrieval step by step](improve-retrieval-workbook) turns this into an order of work.

## Does an agent find every use of a name?

Yes, with a [filter on the text](filters-reference#exact-strings-and-expressions). One agent answered ten questions on our code and pages, three times each:

| The agent has | Answers that miss an item | Mean cost |
| --- | --- | --- |
| Our tools without this filter | 5 of 30 | 0.139 USD |
| Our tools with it | 0 of 30 | 0.039 USD |
| `grep` on the files | 0 of 30 | 0.017 USD |

So an agent that can run `grep` on text files should do it. The filter serves an agent that has only the knowledge base, and documents that `grep` cannot read. It is a small test, with one model.

## How fast is it?

On a MacBook Pro M1 of 2021, with the default model, a search takes 26 ms among 1,000 passages, and about 105 ms among 100,000. The first index of 247 files takes 3.6 seconds. The [performance workbook](performance-workbook) has the other sizes, and the commands to measure your machine.

## How far can I trust it?

The rules were written before most of the runs, the test questions were kept apart, and each gain has its interval. [How gains are measured](evaluation-workbook) explains the method. But:

- __A model wrote part of the questions and judged many of the passages.__ Real users ask in other ways.
- __The gains come from two or three small embedding models.__ A larger one may gain less, or more.
- __Outside English, there is one French book.__ It behaves differently from the English collections.
- __"No gain shown" does not mean that there is none.__ A reranker was not measured.

So the best evidence is yours: [measure a change](evaluate-retrieval-procedure) on your own documents and questions.

## Where are the full figures?

In the repository, with the feature that each one served:

| Record | What it holds |
| --- | --- |
| [Tagged retrieval results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/64-tagged-retrieval/tagged-retrieval-results-workbook.md) | The main benchmark, on four collections |
| [Tagged retrieval background](https://github.com/bernard357/duckdb-vectors/blob/main/specs/64-tagged-retrieval/tagged-retrieval-background-workbook.md) | The published work, the hypotheses and the costs |
| [Reproduce the tagged benchmark](https://github.com/bernard357/duckdb-vectors/blob/main/specs/64-tagged-retrieval/reproduce-tagged-retrieval-procedure.md) | The commands of the main benchmark |
| [Free tags experiment](https://github.com/bernard357/duckdb-vectors/blob/main/specs/108-section-attributes/metainformation-evaluation-procedure.md) and [its results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/108-section-attributes/metainformation-results-workbook.md) | Titles, headings and paths |
| [Chunking results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/11-chunking-pipeline/chunking-results-workbook.md) | Ways to cut a book |
| [Footnotes results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/103-footnote-chunking/footnotes-results-workbook.md) | Footnotes, contexts and topics on the same book |
| [Context prompt results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/120-context-prompt/context-prompt-results-workbook.md) | Shorter prompts for the contexts |
| [Exact names results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/191-exact-matches/agent-comparison-results-workbook.md) | An agent with the former tools, the new ones, and `grep` |

The records keep the option names of their time. The [upgrade notes](upgrade-reference) give the current ones.

## Next steps

- [Improve retrieval step by step](improve-retrieval-workbook): what to try first.
- [Measure a change](evaluate-retrieval-procedure): test on your own questions.
- [Design decisions](design-decisions-workbook): the choices that rest on these measurements.
