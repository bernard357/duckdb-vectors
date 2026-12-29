# Tagged retrieval background

> This page records measurements and published work. It is not required reading: the [tags reference](https://bernard357.github.io/duckdb-vectors/tags-reference) defines the concepts, and the [troubleshooting procedure](https://bernard357.github.io/duckdb-vectors/troubleshoot-retrieval-procedure) tells what to do.

The published work that frames tagged retrieval, the hypotheses that we fixed before the benchmark, and what tagging and curation cost. The [results workbook](tagged-retrieval-results-workbook.md) holds the measurements.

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

The hypotheses were fixed before the benchmark, each one falsifiable, and negative results are reported. The verdicts come from the [performance workbook](tagged-retrieval-results-workbook.md#how-much-do-tags-improve-retrieval), which gives every run with its intervals.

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
- Models truncate input at their window, with fastembed 0.9.0, 128 tokens for paraphrase-multilingual-MiniLM-L12-v2, 512 for potion, paraphrase-multilingual-mpnet-base-v2, multilingual-e5-large and the bge models, and 2,048 for embeddinggemma-300m. A long prefix pushes chunk text out of the window, and a chunk past the window loses its suffix.

## What does tagging cost?

__Nothing measurable at index time, and a few percent of file size.__ Embedding time per chunk with tags is within the noise of the baseline for every embedder, because a prefix of a few words adds few tokens, and the search time is the same. A 50-word LLM context is not that cheap to embed: it made bge-small 31% slower (69 to 91 ms per chunk), on top of one model call per chunk to write it.

| Embedder | Embedding, baseline | Embedding, with tags | Query embedding | Search, p50 |
| --- | --- | --- | --- | --- |
| potion-256 | 0.2 to 0.3 ms per chunk | 0.2 to 0.6 ms | 0.1 to 0.3 ms | 29 to 42 ms |
| MiniLM-384 | 21 to 29 ms | 21 to 22 ms | 4.6 to 13 ms | 25 to 37 ms |
| bge-small-384 | 69 to 114 ms | 74 to 108 ms | 4.6 to 12 ms | 24 to 36 ms |
| e5-large-1024 | 804 ms | 827 ms | 44 ms | 28 ms |
| bge-large-1024 | 799 ms | 841 ms | 41 ms | 26 ms |

Embedding times come from a fresh embedder on 100 chunks of each condition, because runs share vectors between conditions. The search time excludes the query embedding, which the table lists, and is the median of the hybrid search at top 5, 10 and 20. The index file grew by 0 to 9% with tags, up to 17.8 MB from 17.1 MB on the news set, and 17.1 MB from 15.7 MB for bge-small on engineering pages, since tags add a column and, with keyword matching, a longer keyword index. A set of tags whose words overflow the model's window costs relevance instead: the `tags` report warns when it estimates that prefix and chunk exceed it, and for 137 of the 5,293 engineering chunks it did with the default model.

## What does curation cost?

__About $128 of model calls for four corpora, once.__ Everything ran on Claude Haiku 4.5 through Amazon Bedrock's `eu.` inference profile, and Bedrock billed $128.24: $57.15 on demand and $71.10 in batch jobs. That covered a context for each of 25,005 sections in 658 pages, 617 generated questions, the schema and two tagging passes of 252 pages, and 37,063 relevance judgements. The Anthropic code set, run on demand with the page cached across its sections, cost $1.92 for 737 sections, about $0.0026 per section. Of the batch spend, about $50 went to section contexts, most of it for FinanceBench's filings even with each long filing cut to 12,000 characters of context per section, and the remaining $20 or so to the judge.

| Corpus | Pages | Sections with a context | Chunks | Median context |
| --- | --- | --- | --- | --- |
| Anthropic code set | 90 | 737 | 737 | 50 words |
| LegalBench-RAG | 232 | 7,199 | 7,199 | 62 words |
| FinanceBench | 84 | 11,948 | 27,922 | 60 words |
| Engineering pages, private | 252 | 5,121 | 5,293 | 51 words |

The cost grows with sections times page length, because each section's prompt carries its page. Prompt caching removes most of the repeated page on demand, and batch jobs cost half the on-demand price, with their own quotas: on demand, the curation hit Bedrock's daily token quota, while the batch jobs, the largest with 37,063 requests, all finished within about 30 minutes. Answers are cached by content, so curating again after an edit costs only the pages that changed. The context makes each embedded text about 50 words longer; the timings of these runs are not reported, because two runs shared the machine.

## What does it cost?

The cost grows with the number of sections times the length of their pages, because the prompt of each section carries its page. Caching the page across sections removes most of that on demand, and batch halves the rest. Measured on four corpora, from 737 to 27,922 chunks, Bedrock billed $128.24 once for all of the curation, and the code set of Anthropic cost $1.92 for 737 sections, about $0.0026 per section. The figures are in the [performance workbook](tagged-retrieval-background-workbook.md#what-does-curation-cost).

Embedding the contexts costs more than embedding short tags, because a context is about 50 words where a tag is a few. With bge-small, it made the embedding 31% slower. Run `--dry-run` first, and multiply the number of sections by the cost per section of the workbook, to know the order of magnitude before you start.

## What gain can you expect?

A context written for each section helped on every corpus that we measured. The gains in Pass@20 on the context-dependent questions, with the default static model and bge-small, were +0.088 and +0.074 on engineering pages, up to +0.121 on contracts, and up to +0.124 on SEC filings. With the default static model on the two public corpora, the gain did not survive the correction for multiple tests. The full table, with its intervals, is in the [performance workbook](tagged-retrieval-results-workbook.md#how-much-do-tags-improve-retrieval). The commands that reproduce it on public corpora are in the [reproduction procedure](reproduce-tagged-retrieval-procedure.md). The contexts of Anthropic's code set and of LegalBench-RAG are published as packs, so that you can check the result with no model call.

Compared with the first layer, a context costs model calls and 17% to 21% more time to embed with the default static model. The result for you depends on your pages. Hence the need to measure with your own questions.

## Next steps

- [Results workbook](tagged-retrieval-results-workbook.md): the measurements, with every figure and its interval.
- [Tags reference](https://bernard357.github.io/duckdb-vectors/tags-reference): the concepts behind these results.
- [Generate contextual tags](https://bernard357.github.io/duckdb-vectors/generate-contextual-tags-procedure): the procedure whose cost and gain are measured here.
