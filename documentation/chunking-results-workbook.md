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

LLM-driven chunking costs a model call per long section, which does not fit a book of 268,000 words on every re-index. Strategy F sends only the pages listed in `pages` to the model, two dev chapters (`05-4-vent.md` and `17-16-legumes-dete.md`, 21,000 words and 46 questions); every other page is packed as strategy C does, so a difference with C comes from those two chapters only. Answers are kept on disk under the hash of the prompt (`cache`, `tmp/chunking/llm-cache` by default), so pooling, judging and scoring the same pages ask the model once. An answer that is not usable JSON falls back to packing. The default `fake` model starts a passage at each paragraph and costs nothing: use it to check the path end to end. Propositions, where a model rewrites each passage, are left out: they change the text that is returned.

## Which strategies are measured?

Four strategies are measured, each one testing a distinct idea: the baseline as the reference, C for whether cutting between sentences and paragraphs matters with everything else unchanged, B for whether following the headings beats a fixed size, and E for whether returning more context than is matched helps. The other three stay as prototypes, unmeasured:

- A changes one setting of the baseline, and B covers the same question better, since it picks the depth section by section.
- D embeds every sentence, and on pages with headings it rarely beats packing paragraphs.
- F runs on two chapters only, so its result cannot decide for the whole book.

Judging is the cost of a strategy. A judgment of #103 takes 768 input and 88 output tokens on average, about $0.0012 with Claude Haiku 4.5. An offline pool of the 528 questions with each strategy shows that only the baseline reuses the grades of #103 (73 new judgments out of 15,966 pooled pairs): every other strategy cuts elsewhere, so 12,000 to 16,000 of its pairs are new, about $19 each, or half that through the batch API. Two options of the runner bring this down, described in the next section: the sweep pools the dev questions only, and a `prefixed` manifest reuses the grades of its `none` twin. The sweep then needs about 5,250 new judgments for each of B, C and E, about 15,700 in all: $19 online, or $9.50 through the batch API.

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

- `--split dev` makes `pool-passages` pool the questions of one split only; the other questions keep their pool. `judge-passages` grades what is pooled, so the sweep pays for the 180 dev questions. A question with no pool has no golden chunk, so `evaluate-retrieval --split dev` leaves it out, and the test split is pooled and judged later, for the tuned strategies only.
- `--reuse-grades NONE PREFIXED` copies the judged questions of a `headings=none` manifest into the work folder of its `prefixed` twin. Chunk ids are `source:position`, and the heading lines do not move a cut, so a twin has the same chunks. The copy is refused when a chunk differs by more than the heading lines in front of it, or when the twin already has questions. The judge has graded the passage without its headings, which add nothing it needs.

```shell
$ .venv/bin/python -m scripts.benchmark_chunking_strategies --split dev \
    -- --manifest tmp/footnotes/chunking/adaptive-none.yaml pool-passages
$ .venv/bin/python -m scripts.benchmark_chunking_strategies --reuse-grades \
    tmp/footnotes/chunking/adaptive-none.yaml \
    tmp/footnotes/chunking/adaptive-prefixed.yaml
```

Strategy E is matched on its children and returns their parent. While E is in place, the runner maps every hit and every golden chunk of `evaluate-retrieval` to `source#parent_section`: a parent is ranked once, at the rank of its first child, and is relevant when one of its judged children is, with the best grade of them. The search goes five times deeper than `k` so that `k` distinct parents are usually found. The judge grades children, the passages that were pooled; the words per returned passage are those of the parent. The result file adds `parents`, the count of parent sections, next to `chunks`.

## How is a strategy scored?

Questions are generated once, from the baseline chunking, and copied into the work folder of every strategy with `import-questions --from`. Golden passages are pooled and judged per strategy; the judge cache is content-addressed, so a passage shared by two strategies is judged once. Each strategy and heading variant is scored with Pass@k and MRR at k = 1, 5 and 10, per stratum, with the paired bootstrap interval of `evaluate-retrieval`, and compared with `compare-results`. Next to quality: chunk count, words per returned passage, index size and indexing time.

The recommendation is a strategy and a heading variant: the simplest pair whose interval on test does not overlap below the best, at a context budget no larger than the baseline.

## Which strategy is recommended for this book?

Not measured yet.

## What does the strategy change on other knowledge bases?

Not measured yet. The recommended strategy is compared with the baseline on an engineering knowledge base of 295 notes and on the Anthropic and LegalBench-RAG pages of `scripts/benchmark_kb_datasets.py`. Both reference sets are cut at a fixed size by construction (one section per published chunk, one section per 250-word window), and their golden passages are keyed on `part-N` in `section_path`: they are a no-regression check rather than a test of the strategy.

## Next steps

- Read the [performance workbook](performance-workbook) for the cost of indexing and search.
- Read the [tagged retrieval results](tagged-retrieval-results-workbook) for the contextual tags that the heading prefix competes with.
- Follow the [evaluation procedure](evaluate-retrieval-procedure) to measure retrieval on your own pages.
