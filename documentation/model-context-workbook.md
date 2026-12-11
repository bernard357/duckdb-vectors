---
sidebar_label: Model contexts
description: "A short context written by a model for each section: when it helps, what it costs, and what it was measured to give."
---
# Model contexts

A language model reads each page once and writes, for every section, one or two sentences that situate it in its page. Projected before the chunk, the context gives back what the section loses when it is cut out. This page says when to use it, what it costs and what it gave on four corpora. The [annotations hub](annotations-workbook) compares it with the other methods.

## How does a section context work?

`duckdb-vectors annotate` sends each page to the model of `annotation.model`, with Anthropic's [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval) prompt, and writes the answer under `context` in the entry of each section, in the sidematter. The model runs once per page, offline. Nothing calls a model at indexing or search time.

```yaml
# retry-policy.md.sidematter.yaml, excerpt
sections:
  retry-policy/backoff:
    context: The backoff rules of the payment gateway's retry policy, which
      apply to card authorizations only.
```

A projection puts it before the chunk text and in the keyword index:

```yaml
prefix:
  fields:
    - "context: $.context"
bm25: true
```

Every page keeps a `crc` of its text, so a second run calls the model only for the pages that changed.

## When should I use it?

- Pages carry little front matter, and their sections are short.
- The failing questions name the page, the product or the period, and the passage does not.
- Near-identical passages exist on several pages: two runbooks, two contracts, two versions of a policy.

Do not start here. Breadcrumbs and the title cost nothing and answer part of the same symptom; try them first with the [breadcrumbs page](breadcrumbs-workbook).

## How do I write the contexts?

The [generation procedure](generate-contextual-tags-procedure) is the canonical sequence. In short:

1. Set `annotation.model` in the manifest, for example `bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0`, and install the provider extra.
2. Run `duckdb-vectors annotate`. With a `batch` section and a Bedrock model, it runs as batch jobs and exits with status 3 until they finish.
3. Add the projection to the manifest, or to a scenario manifest, and run `index`.
4. Run `annotate --check` in review: it lists the pages whose context is stale.

The annotation skill, `skills/annotate-duckdb-vectors/`, runs the same steps and writes the `context.yaml` scenario for a campaign.

## How do I tune the prompt?

Anthropic's prompt asks for a short, succinct context, and models answer with 50 to 100 words. A small embedder handles chunks of a similar length, so the context can weigh as much as the text it situates. Write your own prompt under `prompts.generate-section-context` in the manifest. `init` lists that key commented out, set to the path of the default prompt, `contextual-header.v1.md`: copy that file beside the manifest and edit it, or write the text in place:

```yaml
prompts:
  generate-section-context: |
    <document>
    {document}
    </document>

    Situate this section within the page in one sentence of at most 20 words,
    in the language of the page. Answer with the sentence only.

    <chunk>
    {chunk}
    </chunk>
```

The value may also be the path of a file, relative to the manifest. Keep `{document}` before `{chunk}`, and end the paragraph that holds `{document}` before the instructions about the section: everything up to there is sent once per page as a cached prefix.

The same section tunes the prompts of the question commands, for instance to write questions in the language of the pages. Each key has its own placeholders:

| Key | Packaged prompt | Placeholders |
| --- | --- | --- |
| `generate-section-context` | `contextual-header.v1` | `{document}`, then `{chunk}` |
| `generate-local-questions` | `query-local.v2` | `{passage}`, `{count}` |
| `generate-contextual-questions` | `query-contextual.v2` | `{page}`, `{passage}`, `{confuser_page}`, `{confuser}` |
| `generate-footnote-questions` | `query-footnote.v1` | `{page}`, `{passage}`, `{label}`, `{note}` |
| `judge-passage-relevance` | `relevance-judge.v1` | `{question}`, `{answer}`, `{page}`, `{passage}` |

`validation.json` logs the label of the prompt behind each step, so two reference sets built with different prompts are not compared by mistake.

Two such prompts are measured in the [context prompt results](context-prompt-results-workbook#does-a-shorter-context-keep-the-gain): `short-page-language`, close to the one above, and `short`, the same without the language. Their files are in [`fixtures/prompts/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/prompts). On code they keep the gain of the default at a third of its length, and embed in a third of the extra time with potion-256. On engineering prose they lose two thirds of the gain or more. Keep the default for prose, and try a short prompt on code or on pages not in English, then measure it.

Run `duckdb-vectors annotate --force` after a change. Answers are cached by prompt text, so a new prompt calls the model again and an unchanged one costs nothing. `context-report.json` in the work folder names the prompt (`contextual-header.v1`, or `generate-section-context@` and a digest of your text) and gives the `median_words` of the contexts: compare it before and after, then rebuild the index and evaluate both on your questions.

## What gain can you expect?

__It helped on every English corpus measured, and hurt on a French book with English contexts.__ The canonical figures, with their intervals and the registration of each test, are in the [results workbook](tagged-retrieval-results-workbook#how-much-do-tags-improve-retrieval). In summary, hybrid search, Pass@20, test split, context in the embedding and the keyword index against the same index without it:

| Corpus | Embedders | Gain, range of the two | Decision |
| --- | --- | --- | --- |
| Engineering pages, private, context-dependent questions | potion-256, bge-small-384 | +0.074 to +0.088 | helps with both |
| Contracts and policies, LegalBench-RAG | same | +0.037 to +0.121 | helps with bge-small-384 |
| SEC filings, FinanceBench | same | +0.050 to +0.124 | helps with bge-small-384 |
| Code, Anthropic cookbook | same | 33% to 62% less failure@20 | reproduces Anthropic's 35% to 49% |

Four of these six tests help after a Holm correction over the nine registered tests; the results workbook says why a third embedder is left out. The two that do not are the default static model on the two public corpora, where the interval excludes zero but the p-value does not survive the correction.

On a French book of 268,000 words, contexts written in English cost 0.030 to 0.034 of Pass@10 in hybrid search, as the [footnotes results](footnotes-results-workbook#do-contextual-tags-help-on-this-book) show, and 0.090 with mpnet-768 on the [annotation campaign](footnotes-results-workbook#do-projected-annotations-help-on-this-book) of the same book. A context in French, written by the `short-page-language` prompt, lost less: -0.036 of Pass@20 with potion-256 and no counted loss with bge-small-384, against about -0.05 for the default, as the [context prompt results](context-prompt-results-workbook#does-a-shorter-context-keep-the-gain) show. No context helped on this book.

## What does it cost?

| Item | Measured |
| --- | --- |
| Model calls | One per page; 360 sections of a French book cost $2.48 with Claude Haiku 4.5 |
| Time to embed | 17% to 21% more with potion-256, against 4% to 12% for the title, headings or path |
| Re-runs | Only the pages whose text changed, thanks to the `crc` |
| Review | None is required; read a sample before you trust it |

The [background workbook](tagged-retrieval-background-workbook#what-does-tagging-cost) gives the time and file sizes per corpus.

## What are the limits?

- __Language.__ The default prompt is Anthropic's, kept word for word, and does not set a language. On non-English pages, check that the contexts are in the language of the page, or ask for it in your own prompt.
- __Window.__ A page longer than `--max-document-chars` is sent as its opening and the section's neighbours, so a context may miss what the rest of the page says.
- __Embedder.__ The static default model gains least: it averages token vectors, so a 50-word context moves its embedding less than a transformer's.
- __Privacy.__ Every page goes to the provider. Keep private pages with a provider and a region where you are allowed to send them.
- __Input window.__ The context lengthens every chunk. Check the prefix against the window of the model with the `tags` report, as the [tags reference](tags-reference#how-long-can-the-prefix-be) explains.

## Next steps

- Write the contexts with the [generation procedure](generate-contextual-tags-procedure).
- Measure them on your own questions with the [evaluation workbook](evaluation-workbook).
- Compare with the free alternative on the [breadcrumbs page](breadcrumbs-workbook).
