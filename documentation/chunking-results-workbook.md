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

`scripts/benchmark_chunking_profile.py` reads the raw Markdown, skips fenced code, and reports for each heading level the words of the section's own text and of the text including its sub-sections: count, median, p90 and max, the share of sections under 50 words and over 1,000 words, and the `#` lines found inside fences that a naive parser would take for headings.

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

The chapters are the H3 headings, and most of them open with a line or two before the first H4. No heading level gives sections of a size that suits embedding: 59% of the H4 sections and 18% of the H5 sections are over 1,000 words, so every strategy still has to cut inside sections. The book also holds 105 heading-like lines inside fenced code, mostly comments of R and Python listings, which a parser blind to fences would take for headings.

## How many chunks does each strategy make?

On the 23 chapter pages, with `max_depth: 5` unless stated, before any retrieval is measured:

| Strategy | Chunks | Words indexed | Median words | Max words |
| --- | --- | --- | --- | --- |
| `baseline` | 1,166 | 297,496 | 300 | 300 |
| `baseline`, `headings=prefixed` | 1,166 | 324,809 | 320 | 340 |
| `depth:max_depth=4` | 1,085 | 303,211 | 300 | 300 |
| `depth:max_depth=3` | 1,035 | 307,227 | 300 | 300 |
| `adaptive:budget=400,min_words=80` | 921 | 265,259 | 329 | 498 |
| `paragraph:budget=300` | 1,204 | 265,256 | 248 | 498 |
| `parent:child_words=120` | 2,816 | 265,256 | 101 | 498 |

The word windows of the baseline overlap by 40 words, so it indexes 12% more words than the book holds; the prototypes cut without overlap. A chunk over the budget is a single sentence or code listing that is never cut. The heading prefix adds about 20 words per chunk on this book.

## Which strategies are compared?

Fixed-size chunking is out of scope: every strategy cuts on the structure of the page or on its meaning.

| Strategy | Spec | How it cuts | Parameters |
| --- | --- | --- | --- |
| Baseline | `baseline` | today's `MarkdownChunker`: one section per heading up to `max_depth`, deeper headings folded into their parent, long sections in overlapping word windows | `max_depth` (5) |
| A, fixed depth | `depth` | the same chunker with a shallower `max_depth` | `max_depth` (3 or 4) |
| B, adaptive | `adaptive` | descends the heading tree until a section and its sub-sections fit a word budget, and merges runs of tiny sibling sections into one chunk | `budget`, `min_words` |
| C, paragraphs | `paragraph` | one section per heading up to `max_depth`, packed paragraph by paragraph up to a budget; a paragraph over the budget is cut between sentences | `max_depth`, `budget` |
| D, breakpoints | `breakpoint` | inside each section, embeds the sentences and cuts where the distance between two neighbours is above a percentile of the section's distances (Kamradt's semantic chunker), then packs the pieces up to a budget | `max_depth`, `budget`, `min_words`, `percentile`, `embedder` |
| E, parent-child | `parent` | small children of whole paragraphs for matching, each carrying its parent section in `chunking.parent_text` and `chunking.parent_section` | `max_depth`, `child_words` |
| F, model boundaries | `llm` | sections up to `max_depth`; a section over the budget is numbered sentence by sentence and a model returns the units that start a passage, then pieces under `min_words` are merged and pieces over the budget are packed | `max_depth`, `budget`, `min_words`, `model`, `pages`, `cache` |

No strategy cuts inside a sentence or inside fenced code. A chunk that merges sections lists them in `chunking.merged_sections`, so that a golden passage keyed on a section can be mapped to it.

Strategy F costs a model call per long section, so it sends only the pages listed in `pages` to the model and packs the others as C does. Answers are cached on disk, an unusable answer falls back to packing, and the default `fake` model cuts at paragraphs, offline. Propositions, where a model rewrites each passage, are left out: they change the text that is returned.

## Which strategies are measured?

Four strategies are measured, each one testing a distinct idea: the baseline as the reference, C for whether cutting between sentences and paragraphs matters with everything else unchanged, B for whether following the headings beats a fixed size, and E for whether returning more context than is matched helps. The other three stay as prototypes, unmeasured:

- A changes one setting of the baseline, and B covers the same question better, since it picks the depth section by section.
- D embeds every sentence, and on pages with headings it rarely beats packing paragraphs.
- F runs on two chapters only, so its result cannot decide for the whole book.

Judging is the cost of a strategy: a judgment takes 768 input and 88 output tokens on average, about $0.0012 with Claude Haiku 4.5 online. Only the baseline reuses the grades of #103; every other strategy cuts elsewhere, so 12,000 to 16,000 of its pooled pairs are new. Pooling the dev questions only, and reusing the grades of the `none` twin for `prefixed`, bring the sweep down to about 15,700 judgments.

## Does the heading belong in the chunk?

Today the text of a chunk is the section body, and its headings go to the `section.headings` metadata, not to the embedded text. Every strategy takes a `headings` option:

- `none`, today's behaviour: the body only.
- `as-is`: the chunk starts with its own heading, as written (`### Where the story is becoming interesting`).
- `prefixed`: the chunk starts with the headings that contain it, from the top down, as Markdown heading lines (`# Book title`, `## A section that is framing some topic`, `### Where the story is becoming interesting`).

The top line of a prefix is the document title when the page has no H1. A skipped heading level is kept as written, not invented. Every chunk of a split section repeats the same heading lines, and their words count in the words per returned passage. The prefix is a free and deterministic form of contextual retrieval; its effect likely depends on the size of the chunk, so `prefixed` is measured against `none` with every measured strategy. `as-is` sits between the two and is left out.

## How is a strategy run through the evaluation commands?

The manifest's `chunking` section only sets options of the markdown chunker. The runner replaces the `markdown` factory of the chunker registry with the prototype for the time of one command, so `pool-passages`, `judge-passages` and `evaluate-retrieval` see it through the composite chunker, then restores it:

```shell
$ .venv/bin/python -m scripts.benchmark_chunking_strategies \
    --strategy adaptive:budget=400,min_words=80,headings=prefixed \
    -- evaluate-retrieval --manifest adaptive-prefixed.yaml --split dev
```

Options of the manifest's `chunking` section, such as `max_depth`, still reach the prototype.

`scripts/make_chunking_manifests.py` writes one manifest per strategy and heading variant in `tmp/footnotes/chunking/`, 8 in all. Each one indexes the chapter pages with `local:minishlab/potion-multilingual-128M` and `chunking.footnotes: keep`, in its own database and work folder under `~/Public/pot42/fixtures/questions/HSVH-3.0.2/`. The strategy is on the first line of the manifest, as `# strategy: <spec>`, and the runner reads it when `--strategy` is not given; a `--strategy` given on the command line wins, for the sweep of a size limit:

```shell
$ .venv/bin/python -m scripts.make_chunking_manifests
$ .venv/bin/python -m scripts.benchmark_chunking_strategies \
    -- --manifest tmp/footnotes/chunking/parent-none.yaml pool-passages
```

Two options of the runner save judge calls:

- `--split dev` makes `pool-passages` pool the questions of one split only, so `judge-passages` grades the dev questions only. The test split is pooled later, for the tuned strategies.
- `--reuse-grades NONE PREFIXED` copies the judged questions of a `none` manifest to its `prefixed` twin. Chunk ids are `source:position` and heading lines do not move a cut, so the twins share their chunks; the copy is refused when a chunk differs by more than its heading lines.

```shell
$ .venv/bin/python -m scripts.benchmark_chunking_strategies --split dev \
    -- --manifest tmp/footnotes/chunking/adaptive-none.yaml pool-passages
$ .venv/bin/python -m scripts.benchmark_chunking_strategies --reuse-grades \
    tmp/footnotes/chunking/adaptive-none.yaml \
    tmp/footnotes/chunking/adaptive-prefixed.yaml
```

Strategy E is matched on its children and returns their parent. While E is in place, the runner maps every hit and golden chunk of `evaluate-retrieval` to `source#parent_section`: a parent is ranked once, at the rank of its first child, and is relevant when one of its judged children is. The search goes five times deeper than `k` to find `k` distinct parents.

## How is a strategy scored?

Questions are generated once, from the baseline chunking, and copied into the work folder of every strategy with `import-questions --from`. Golden passages are pooled and judged per strategy; the judge cache is content-addressed, so a passage shared by two strategies is judged once. Each manifest is scored with Pass@k and MRR, per stratum, and compared with `compare-results` and its paired bootstrap interval, next to the words per returned passage.

The recommendation is a strategy and a heading variant: the simplest pair whose interval on test does not overlap below the best, at a context budget no larger than the baseline.

## What do the strategies score on dev?

The dev split holds 180 questions, from 8 whole chapters. Each `none` manifest pooled them with `--split dev` and had them judged by Claude Haiku 4.5 through three Bedrock batch jobs: 15,739 new judgments for B, C and E, which completed in about ten minutes, for about $9.50 at the measured size of a judgment. The baseline needed none, since #103 had judged its passages, and each `prefixed` manifest reused the grades of its twin with `--reuse-grades`. Each manifest scores the 168 to 175 dev questions with a golden passage under its chunking.

Pass@k, the share of golden passages found in the top k, with the words an agent receives at k = 5:

| Manifest | Words per passage | Hybrid @1 | Hybrid @5 | Vector @1 | Vector @5 | Words at k = 5 |
| --- | --- | --- | --- | --- | --- | --- |
| baseline, `none` | 255 | 0.366 | 0.638 | 0.206 | 0.438 | 1,275 |
| baseline, `prefixed` | 279 | 0.369 | 0.655 | 0.235 | 0.433 | 1,395 |
| B adaptive, `none` | 288 | 0.380 | 0.673 | 0.191 | 0.418 | 1,440 |
| B adaptive, `prefixed` | 311 | 0.378 | 0.685 | 0.252 | 0.423 | 1,555 |
| C paragraphs, `none` | 220 | 0.330 | 0.613 | 0.197 | 0.389 | 1,100 |
| C paragraphs, `prefixed` | 244 | 0.331 | 0.628 | 0.206 | 0.414 | 1,220 |
| E parent-child, `none` | 737 | 0.492 | 0.791 | 0.335 | 0.608 | 3,685 |
| E parent-child, `prefixed` | 737 | 0.507 | 0.802 | 0.366 | 0.603 | 3,685 |

Against the baseline with `none` headings, at k = 5, with the 95% paired bootstrap interval:

| Strategy | Hybrid | Vector | Reading |
| --- | --- | --- | --- |
| B adaptive | +0.024 [−0.025, 0.071] | −0.030 [−0.082, 0.023] | a tie, for 13% more words |
| C paragraphs | −0.032 [−0.079, 0.012] | −0.052 [−0.104, 0.000] | behind; −0.111 [−0.206, −0.017] on contextual questions in vector search |
| E parent-child | +0.137 [0.084, 0.192] | +0.167 [0.108, 0.226] | ahead at equal k, for three times the words |

Strategy E wins at equal k because it returns whole sections. At an equal budget the gain mostly goes: one section of 737 words finds 0.492 of the golden passages in hybrid search, three baseline chunks of 765 words find 0.555; two sections of 1,474 words find 0.612, five baseline chunks of 1,275 words find 0.638. Its Pass@k is also easier to reach, since a golden section is found as soon as any of its children is.

The heading prefix stays within noise against its `none` twin in every strategy and at every k, with one exception: B in vector search at k = 1, +0.061 [0.019, 0.104]. Hybrid search, the default of an agent, never moves by more than 0.017.

Size limits are not swept yet, and the test split decides.

## Which strategy is recommended for this book?

Not decided. On dev, no strategy beats the baseline at a context budget no larger than the baseline's, and the heading prefix adds nothing measurable to hybrid search. The test split, once `audit-judge` of #103 passes, decides between the baseline and B, with E scored at an equal word budget rather than an equal k.

## What does the strategy change on other knowledge bases?

Not measured yet. The recommended strategy is compared with the baseline on an engineering knowledge base of 295 notes and on the Anthropic and LegalBench-RAG pages of `scripts/benchmark_kb_datasets.py`. Both reference sets are cut at a fixed size by construction (one section per published chunk, one section per 250-word window), and their golden passages are keyed on `part-N` in `section_path`: they are a no-regression check rather than a test of the strategy.

## Next steps

- Read the [performance workbook](performance-workbook) for the cost of indexing and search.
- Read the [tagged retrieval results](tagged-retrieval-results-workbook) for the contextual tags that the heading prefix competes with.
- Follow the [evaluation procedure](evaluate-retrieval-procedure) to measure retrieval on your own pages.
