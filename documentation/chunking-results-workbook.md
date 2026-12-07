---
description: "Semantic chunking strategies for books transcoded to Markdown, and how they are measured."
---
# Chunking results

::: info
This page records measurements. It is not required reading: the [chunkers reference](chunkers-reference) states how the package cuts pages today, and the [manifest reference](manifest-reference) lists the `chunking` options.
:::

Books transcoded to Markdown are the largest and least regular pages of a knowledge base. This page compares several ways of cutting them, on a French book of 268,000 words, then checks the recommended way on other knowledge bases. The strategies are prototypes in `scripts/benchmark_chunking_strategies.py`: the package is unchanged until a strategy wins.

## Which book is measured?

*Homo sapiens var. hortus* by Stéphane Champely, version 3.0.2, transcribed to Markdown and split into 23 chapter pages by `scripts/benchmark_footnotes_corpus.py`. The book is licensed CC BY-NC-SA 4.0, so pages, questions and results stay outside the repository; the [benchmark data notes](https://github.com/bernard357/duckdb-vectors/blob/main/fixtures/benchmarks/README.md) record the source. The questions are those of the footnote measure: local, contextual and footnote strata, split into dev and test by whole pages.

## How big is the text behind each heading?

`scripts/benchmark_chunking_profile.py` reports, for each heading level and outside fenced code, the words of each section's own text and including its sub-sections, and the `#` lines found inside fences.

```shell
$ .venv/bin/python -m scripts.benchmark_chunking_profile \
    ~/Public/pot42/fixtures/knowledge/HSVH-3.0.2.md
```

On the 23 chapter pages, in words outside fences (own text, then text including sub-sections):

| Level | Count | Own median | Own p90 | Own max | Total median | Total p90 | Total max | Under 50 | Over 1,000 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| H2 | 6 | 310 | 3,769 | 6,722 | 8,410 | 11,073 | 11,239 | 0% | 83% |
| H3 | 21 | 21 | 1,296 | 2,928 | 12,809 | 18,931 | 22,500 | 0% | 100% |
| H4 | 143 | 291 | 1,278 | 6,386 | 1,166 | 3,674 | 9,665 | 5% | 59% |
| H5 | 221 | 562 | 1,489 | 6,860 | 562 | 1,489 | 6,860 | 0% | 18% |

The chapters are the H3 headings. No heading level gives sections of a size that suits embedding: 59% of the H4 sections and 18% of the H5 sections are over 1,000 words, so every strategy still has to cut inside sections. The book also holds 105 `#` lines inside fenced code, mostly comments of listings.

## How many chunks does each strategy make?

On the 23 chapter pages, with `max_depth: 5`:

| Strategy | Chunks | Words indexed | Median words | Max words |
| --- | --- | --- | --- | --- |
| `baseline` | 1,166 | 297,496 | 300 | 300 |
| `baseline`, `headings=prefixed` | 1,166 | 324,809 | 320 | 340 |
| `adaptive:budget=400,min_words=80` | 921 | 265,259 | 329 | 498 |
| `paragraph:budget=300` | 1,204 | 265,256 | 248 | 498 |
| `parent:child_words=120` | 2,816 | 265,256 | 101 | 498 |

The baseline's windows overlap by 40 words, so it indexes 12% more words than the book holds. A chunk over the budget is a single sentence or code listing, never cut.

## Which strategies are compared?

Fixed-size chunking is out of scope: every strategy cuts on the structure of the page or on its meaning.

| Strategy | Spec | How it cuts | Parameters |
| --- | --- | --- | --- |
| Baseline | `baseline` | today's `MarkdownChunker`: one section per heading up to `max_depth`, deeper headings folded into their parent, long sections in overlapping word windows | `max_depth` (5) |
| A, fixed depth | `depth` | the same chunker with a shallower `max_depth` | `max_depth` (3 or 4) |
| B, adaptive | `adaptive` | descends the heading tree until a section and its sub-sections fit a word budget, and merges runs of tiny sibling sections into one chunk | `budget`, `min_words` |
| C, paragraphs | `paragraph` | one section per heading up to `max_depth`, packed paragraph by paragraph up to a budget; a paragraph over the budget is cut between sentences | `max_depth`, `budget` |
| D, breakpoints | `breakpoint` | cuts where the embedding distance between neighbouring sentences is above a percentile (Kamradt's semantic chunker), then packs up to a budget | `max_depth`, `budget`, `min_words`, `percentile`, `embedder` |
| E, parent-child | `parent` | small children of whole paragraphs for matching, each carrying its parent section in `chunking.parent_text` and `chunking.parent_section` | `max_depth`, `child_words` |
| F, model boundaries | `llm` | a model returns the sentences that start a passage in sections over the budget | `max_depth`, `budget`, `min_words`, `model`, `pages`, `cache` |

No strategy cuts inside a sentence or inside fenced code. A chunk that merges sections lists them in `chunking.merged_sections`, so that a golden passage keyed on a section can be mapped to it.

Strategy F sends only the pages listed in `pages` to the model, caches the answers on disk, and packs as C does otherwise; the default `fake` model cuts at paragraphs, offline. Propositions, where a model rewrites each passage, are left out: they change the text that is returned.

## Which strategies are measured?

Four strategies are measured, each one testing a distinct idea: the baseline as the reference, C for whether cutting between sentences and paragraphs matters with everything else unchanged, B for whether following the headings beats a fixed size, and E for whether returning more context than is matched helps. The other three stay as prototypes, unmeasured:

- A changes one setting of the baseline, and B covers the same question better, since it picks the depth section by section.
- D embeds every sentence, and on pages with headings it rarely beats packing paragraphs.
- F runs on two chapters only, so its result cannot decide for the whole book.

Judging is the cost of a strategy: a judgment takes 768 input and 88 output tokens on average, about $0.0006 with Claude Haiku 4.5 in batch.

## Does the heading belong in the chunk?

Today the text of a chunk is the section body, and its headings go to the `section.headings` metadata, not to the embedded text. Every strategy takes a `headings` option:

- `none`, today's behaviour: the body only.
- `as-is`: the chunk starts with its own heading, as written (`### Where the story is becoming interesting`).
- `prefixed`: the chunk starts with the headings that contain it, from the top down, as Markdown heading lines (`# Book title`, `## A section that is framing some topic`, `### Where the story is becoming interesting`).

The top line of a prefix is the document title when the page has no H1, and every chunk of a split section repeats the same heading lines. The prefix is a free form of contextual retrieval, measured against `none` with every strategy.

## How is a strategy run through the evaluation commands?

The manifest's `chunking` section only sets options of the markdown chunker. The runner replaces the `markdown` factory of the chunker registry with the prototype for the time of one command, so `pool-passages`, `judge-passages` and `evaluate-retrieval` see it through the composite chunker, then restores it:

```shell
$ .venv/bin/python -m scripts.benchmark_chunking_strategies \
    --strategy adaptive:budget=400,min_words=80,headings=prefixed \
    -- --manifest adaptive-prefixed.yaml evaluate-retrieval --split dev
```

`scripts/make_chunking_manifests.py` writes one manifest per strategy and heading variant in `tmp/footnotes/chunking/`, 8 in all, with `local:minishlab/potion-multilingual-128M`, `chunking.footnotes: keep`, and a work folder under `~/Public/pot42/fixtures/questions/HSVH-3.0.2/`. The runner reads the strategy from the first line, `# strategy: <spec>`, unless `--strategy` is given:

```shell
$ .venv/bin/python -m scripts.make_chunking_manifests
$ .venv/bin/python -m scripts.benchmark_chunking_strategies \
    -- --manifest tmp/footnotes/chunking/parent-none.yaml pool-passages
```

Two options of the runner save judge calls:

- `--split dev` makes `pool-passages` pool the questions of one split only, so `judge-passages` grades those only.
- `--reuse-grades NONE PREFIXED` copies the judged questions of a `none` manifest to its `prefixed` twin, and refuses when a chunk differs by more than its heading lines.

```shell
$ .venv/bin/python -m scripts.benchmark_chunking_strategies --split dev \
    -- --manifest tmp/footnotes/chunking/adaptive-none.yaml pool-passages
$ .venv/bin/python -m scripts.benchmark_chunking_strategies --reuse-grades \
    tmp/footnotes/chunking/adaptive-none.yaml \
    tmp/footnotes/chunking/adaptive-prefixed.yaml
```

Strategy E is matched on its children and returns their parent: the runner maps every hit and golden chunk of `evaluate-retrieval` to `source#parent_section`, so a parent is ranked once, at the rank of its first child, and is relevant when one of its judged children is.

## How is a strategy scored?

Questions are generated once, from the baseline chunking, and copied into the work folder of every strategy with `import-questions --from`. Golden passages are pooled and judged per strategy; the judge cache is content-addressed, so a passage shared by two strategies is judged once. Each manifest is scored with Pass@k and MRR, per stratum, and compared with `compare-results` and its paired bootstrap interval, next to the words per returned passage.

The recommendation is a strategy and a heading variant: the simplest pair whose interval on test does not overlap below the best, at a context budget no larger than the baseline.

## What do the strategies score on dev?

The dev split holds 180 questions, from 8 whole chapters. Three Bedrock batch jobs judged 15,739 new passages for B, C and E, for about $9.50; the baseline reused the grades of #103, and each `prefixed` manifest those of its twin.

Pass@k, the share of golden passages found in the top k, with the words an agent receives at k = 5, `none` headings:

| Strategy | Words per passage | Hybrid @1 | Hybrid @5 | Vector @1 | Vector @5 | Words at k = 5 |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 255 | 0.366 | 0.638 | 0.206 | 0.438 | 1,275 |
| B adaptive | 288 | 0.380 | 0.673 | 0.191 | 0.418 | 1,440 |
| C paragraphs | 220 | 0.330 | 0.613 | 0.197 | 0.389 | 1,100 |
| E parent-child | 737 | 0.492 | 0.791 | 0.335 | 0.608 | 3,685 |

Against the baseline at k = 5, B ties in hybrid search, +0.024 [−0.025, 0.071], for 13% more words, and C trails in vector search, −0.052 [−0.104, 0.000]. E leads by +0.137 [0.084, 0.192] because it returns whole sections, three times the words.

With `--word-budget`, the runner reads the values of k as word budgets: a strategy is scored on its ranked passages, whole, up to the first one that would go over the budget, and E is charged the words of its parent sections. Pass@k in hybrid search, `none` headings:

| Strategy | 750 words | 1,500 words | 3,000 words |
| --- | --- | --- | --- |
| baseline | 0.511 | 0.658 | 0.817 |
| B adaptive | 0.513 | 0.660 | 0.830 |
| C paragraphs | 0.522 | 0.656 | 0.850 |
| E parent-child | 0.226 | 0.363 | 0.576 |

At an equal budget, E trails the baseline by 0.29 to 0.31, every interval clear of zero: the sections that attract hits are long, so a budget holds few of them. B and C tie with the baseline, and the heading prefix stays within noise. E is left out of the test split.

## What do the strategies score on test?

The test split holds 348 questions, from the 15 other chapters. Two batch jobs judged 20,551 new passages for B and C in about 70 minutes, for about $12.30; #103 had judged those of the baseline. Pass@k, hybrid search unless stated:

| Manifest | Chunks | @1 | @5 | Vector @5 | 750 words | 1,500 words | 3,000 words |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline, `none` | 1,166 | 0.297 | 0.608 | 0.405 | 0.450 | 0.620 | 0.779 |
| baseline, `prefixed` | 1,166 | 0.284 | 0.595 | 0.402 | 0.406 | 0.568 | 0.744 |
| B adaptive, `none` | 921 | 0.334 | 0.619 | 0.410 | 0.446 | 0.593 | 0.746 |
| B adaptive, `prefixed` | 921 | 0.304 | 0.609 | 0.400 | 0.402 | 0.573 | 0.713 |
| C paragraphs, `none` | 1,204 | 0.317 | 0.598 | 0.417 | 0.479 | 0.632 | 0.797 |
| C paragraphs, `prefixed` | 1,204 | 0.313 | 0.590 | 0.407 | 0.444 | 0.600 | 0.747 |

Against the baseline with `none` headings, hybrid search, with the 95% paired bootstrap interval:

| Strategy | k = 1 | k = 5 | 750 words | 1,500 words | 3,000 words |
| --- | --- | --- | --- | --- | --- |
| B adaptive | +0.048 [0.014, 0.084] | +0.015 [−0.019, 0.049] | +0.001 [−0.031, 0.033] | −0.024 [−0.057, 0.010] | −0.035 [−0.065, −0.005] |
| C paragraphs | +0.019 [−0.015, 0.054] | −0.006 [−0.037, 0.025] | +0.035 [0.004, 0.067] | +0.014 [−0.017, 0.046] | +0.021 [−0.007, 0.049] |

- B wins at k = 1 only because its passages are longer, and loses that lead at an equal budget.
- C gains in vector search at every budget, +0.035 to +0.051, but in hybrid search at 750 words only; after a Holm correction over its six budget comparisons, only vector search at 750 words remains.
- At an equal budget, the heading prefix costs the baseline 0.035 to 0.052 in hybrid search, every interval clear of zero: the heading lines take words and find nothing more.

Chunking does not change the cost of running: indexing takes 3.8 to 4.4 seconds, the index weighs 6.0 to 6.3 MB, and a hybrid search takes a median of 23 to 27 ms.

## Which strategy is recommended for this book?

The baseline, with `none` headings, as shipped. A strategy replaces the baseline only if it beats it in hybrid search, the default of an agent, at an equal word budget on the test split, with an interval clear of zero at 750, 1,500 and 3,000 words. No strategy passes: B loses at 3,000 words, and C wins at 750 words only. The heading prefix is rejected, since it loses at every budget. C stays a candidate for vector-only search, not ported.

Footnotes are attached, the default set by #103: on the same test split and with the same baseline, attaching them gains about 0.02 of Pass@10 over keeping them in place, as the [footnotes results](footnotes-results-workbook) record. The whole comparison cost about $22 of Claude Haiku 4.5 in batch.

## What does the strategy change on other knowledge bases?

Not measured yet. The recommended strategy is compared with the baseline on an engineering knowledge base of 295 notes and on the Anthropic and LegalBench-RAG pages of `scripts/benchmark_kb_datasets.py`. Both reference sets are cut at a fixed size by construction (one section per published chunk, one section per 250-word window), and their golden passages are keyed on `part-N` in `section_path`: they are a no-regression check rather than a test of the strategy.

## Next steps

- Read the [performance workbook](performance-workbook) for the cost of indexing and search.
- Read the [tagged retrieval results](tagged-retrieval-results-workbook) for the contextual tags that the heading prefix competes with.
- Follow the [evaluation procedure](evaluate-retrieval-procedure) to measure retrieval on your own pages.
