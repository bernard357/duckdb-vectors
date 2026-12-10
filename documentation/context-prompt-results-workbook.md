---
description: "Shorter prompts for section contexts, measured against Anthropic's prompt on three corpora with two small embedders."
---
# Context prompt results

::: info
This page records measurements. It is not required reading: the [model-context workbook](model-context-workbook) tells how to write and tune the contexts.
:::

The contexts of `annotate` follow Anthropic's prompt, and the [tagged retrieval results](tagged-retrieval-results-workbook#how-much-do-tags-improve-retrieval) measure their gain. This page measures whether a shorter context keeps that gain.

## What was registered?

__Registered on Dec 10, 2026, before any run.__ Anthropic's prompt, `contextual-header.v1`, gets contexts of 50 to 100 words. [Issue #123](https://github.com/bernard357/duckdb-vectors/issues/123) measures two shorter prompts against it, with `--prompt` of `scripts/benchmark_annotations.py`:

| Prompt | Asks for |
| --- | --- |
| `contextual-header.v1` | Anthropic's prompt, word for word: the reference |
| `short` | One sentence of at most 20 words, naming the page topic and what the section adds |
| `short-page-language` | The same, in the language of the page |

The design, fixed before any context is written:

- __Corpora and embedders.__ The code set and the engineering pages, with the three prompts; the French book of the [footnotes results](footnotes-results-workbook), with v1 and `short-page-language`. potion-256 and bge-small-384 on each.
- __Model.__ Claude Haiku 4.5 on Bedrock, on demand, at temperature 0, for every prompt. The v1 contexts are those already cached for the earlier runs.
- __Metric.__ Pass@20 on the test split, hybrid search, the context in the embedding and the keyword index (`context.yaml`), against the same index without it. The 95% paired bootstrap interval and the sign-flip p-value of the campaign.
- __Family.__ The ten candidate tests: two prompts × two embedders on two corpora, and one prompt × two embedders on the book. Holm over these ten. The v1 tests are measured again as the reference and are not part of the family.
- __Decision rule.__ A candidate matches v1 on a corpus and embedder when its gain survives the correction and its point estimate lies within the 95% interval of v1. On the book, where v1 loses, a candidate matches when it shows no counted loss. A candidate becomes the default when it matches v1 on every test of the family and its `median_words` and time to embed are lower; otherwise v1 stays the default and the best candidate is documented as a recipe.
- __Also recorded.__ `median_words` and the output tokens of `context-report.json`, the time to embed of `--time-embedding`, and Pass@10 on the book, for comparison with its earlier loss.

## Next steps

- [Model contexts](model-context-workbook): how to write the contexts and tune their prompt.
- [Tagged retrieval results](tagged-retrieval-results-workbook): the gain of Anthropic's prompt on the same corpora.
- [Evaluation workbook](evaluation-workbook): how a campaign scores a scenario.
