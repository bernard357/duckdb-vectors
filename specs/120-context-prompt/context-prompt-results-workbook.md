# Context prompt results

> This page records measurements. It is not required reading: [Add contexts written by a model](https://bernard357.github.io/duckdb-vectors/generate-contextual-tags-procedure) tells how to write and tune them.

The contexts of `annotate` follow Anthropic's prompt, and the [tagged retrieval results](../64-tagged-retrieval/tagged-retrieval-results-workbook.md#how-much-do-tags-improve-retrieval) measure their gain. This page measures whether a shorter context keeps that gain.

## What was registered?

__Registered on Dec 10, 2026, before any run.__ Anthropic's prompt, `contextual-header.v1`, gets contexts of 50 to 100 words. [Issue #123](https://github.com/bernard357/duckdb-vectors/issues/123) measures two shorter prompts against it, with `--prompt` of `scripts/benchmark_annotations.py`:

| Prompt | Asks for |
| --- | --- |
| `contextual-header.v1` | Anthropic's prompt, word for word: the reference |
| `short` | One sentence of at most 20 words, naming the page topic and what the section adds |
| `short-page-language` | The same, in the language of the page |

The design, fixed before any context is written:

- __Corpora and embedders.__ The code set and the engineering pages, with the three prompts; the French book of the [footnotes results](../103-footnote-chunking/footnotes-results-workbook.md), with v1 and `short-page-language`. potion-256 and bge-small-384 on each.
- __Model.__ Claude Haiku 4.5 on Bedrock, on demand, at temperature 0, for every prompt. The v1 contexts are those already cached for the earlier runs.
- __Metric.__ Pass@20 on the test split, hybrid search, the context in the embedding and the keyword index (`context.yaml`), against the same index without it. The 95% paired bootstrap interval and the sign-flip p-value of the campaign.
- __Family.__ The ten candidate tests: two prompts × two embedders on two corpora, and one prompt × two embedders on the book. Holm over these ten. The v1 tests are measured again as the reference and are not part of the family.
- __Decision rule.__ A candidate matches v1 on a corpus and embedder when its gain survives the correction and its point estimate lies within the 95% interval of v1. On the book, where v1 loses, a candidate matches when it shows no counted loss. A candidate becomes the default when it matches v1 on every test of the family and its `median_words` and time to embed are lower; otherwise v1 stays the default and the best candidate is documented as a recipe.
- __Amended on Dec 10, 2026,__ after the code set and the engineering runs of v1 and `short`, before any run on the book. The language test runs on the book only: on English pages, `short-page-language` writes English contexts as `short` does, so it measures the wording and not the language. The family becomes six tests: `short` × two embedders on the code set and the engineering pages, and `short-page-language` × two embedders on the book; Holm over these six. The two prompts differ by one phrase, so the rule judges them as one candidate. The code set run of `short-page-language` stays in the results, outside the family.
- __Also recorded.__ `median_words` and the output tokens of `context-report.json`, the time to embed of `--time-embedding`, and Pass@10 on the book, for comparison with its earlier loss.

## Does a shorter context keep the gain?

__On code, yes; on engineering prose, no.__ Pass@20 on the test split, hybrid search, gain of the context against the same index without it, with its 95% paired bootstrap interval and its p-value before correction. `*` marks a test of the family that survives Holm over the six.

| Corpus (test questions) | Embedder | v1 | `short` | `short-page-language` |
| --- | --- | --- | --- | --- |
| Code, Anthropic cookbook (162) | potion-256 | +0.062 [+0.018, +0.108], p 0.008 | +0.063 [+0.018, +0.110], p 0.011 * | +0.069 [+0.026, +0.115], p 0.003, outside the family |
| | bge-small-384 | +0.050 [+0.016, +0.086], p 0.006 | +0.034 [+0.004, +0.067], p 0.042 | +0.044 [+0.012, +0.079], p 0.011, outside the family |
| Engineering pages, private (272) | potion-256 | +0.065 [+0.042, +0.088], p 0.0001 | +0.023 [+0.006, +0.039], p 0.008 * | not run |
| | bge-small-384 | +0.037 [+0.013, +0.061], p 0.004 | +0.013 [-0.009, +0.035], p 0.26 | not run |
| French book (337) | potion-256 | -0.054 [-0.076, -0.033], p 0.0001 | not run | -0.036 [-0.052, -0.020], p 0.0001 *, a loss |
| | bge-small-384 | -0.051 [-0.078, -0.025], p 0.0002 | not run | -0.009 [-0.027, +0.010], p 0.35 |

On the code set, both short prompts keep the gain of v1 with both embedders. On the engineering pages, `short` keeps a third of it with potion-256 and shows none with bge-small-384: both estimates lie below the interval of v1. A section of code carries its meaning in its names; a section of prose needs more of its page than 20 words can say.

On the French book, every context loses, as in the [footnotes results](../103-footnote-chunking/footnotes-results-workbook.md#do-projected-annotations-help-on-this-book). A context in French loses less than one in English: a third less with potion-256, and nothing counted with bge-small-384. On Pass@10, the metric of the earlier book runs, the French context loses -0.001 with potion-256 and -0.028 with bge-small-384, against -0.042 and -0.109 for v1. The engineering questions are those of the [tagged retrieval results](../64-tagged-retrieval/tagged-retrieval-results-workbook.md#how-were-the-questions-made), converted to quotes: 191 of 617 no longer match the pages, so these runs score fewer questions than the published ones, and v1 was measured again on them.

## What does a shorter context cost?

| Corpus | Prompt | Median words | Time to embed, potion-256 | Time to embed, bge-small-384 | Model cost |
| --- | --- | --- | --- | --- | --- |
| Code set | v1 | 50 | +26% | +23% | $1.92, an earlier run |
| | `short` | 16 | +9% | +21% | $1.72 |
| | `short-page-language` | 16 | +8% | +15% | $1.73 |
| Engineering pages | v1 | 51 | +22% | +3% | cached |
| | `short` | 17 | +7% | -2% | $10.66 |
| French book | v1 | 75 | +24% | +1% | $2.48, an earlier run |
| | `short-page-language` | 19 | +7% | +1% | $2.34 |

A short context cuts the time to embed with potion-256 by two thirds. It saves little on the model: the page is the bulk of every request, and prompt caching already serves most of it. With bge-small-384 the time is dominated by the chunks, so the context changes little. Every context came from Claude Haiku 4.5 on Bedrock, on demand.

## What ships?

__v1 stays the default.__ Under the registered rule, a candidate matches v1 on two of the six tests: `short` on the code set with potion-256, and `short-page-language` on the book with bge-small-384. Neither matches on all six, so no new default ships, and `contextual-header.v1` keeps its cache. The short prompts stay in `fixtures/prompts/` as recipes:

- __`short`__ for code, where it keeps the gain at a third of the length and of the time to embed with potion-256.
- __`short-page-language`__ for pages not in English, where it loses less than v1. On this book, no context helped: measure before you keep one.

## Next steps

- [Add contexts written by a model](https://bernard357.github.io/duckdb-vectors/generate-contextual-tags-procedure): how to write the contexts and tune their prompt.
- [Tagged retrieval results](../64-tagged-retrieval/tagged-retrieval-results-workbook.md): the gain of Anthropic's prompt on the same corpora.
- [How gains are measured](https://bernard357.github.io/duckdb-vectors/evaluation-workbook): how a campaign scores a scenario.
