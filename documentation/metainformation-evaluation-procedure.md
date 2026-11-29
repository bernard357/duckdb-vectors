# Evaluate the tags that cost nothing

This procedure measures whether the metainformation that every knowledge base already has improves retrieval: the title of a page, the chain of headings of a section, the path of a file, and the front matter that people wrote. No language model writes these tags and none runs at indexing time. The result decides whether `duckdb-vectors` projects some of them by default, so that a new user gets part of the gain of [tagged retrieval](tagged-retrieval-workbook) with no configuration.

It is also the record of the evaluation: the preconditions, the pre-registered rule, the commands, and the results as they come in. The measure builds on [the tag measurement of the evaluation procedure](evaluate-retrieval-procedure#step-5-measure-the-variants) and uses its scripts.

- [What are the tags and the conditions?](#what-are-the-tags-and-the-conditions)
- [What do you need?](#what-do-you-need)
- [What is registered before the test?](#what-is-registered-before-the-test)
- [Step 1: explore on the development splits](#step-1-explore-on-the-development-splits)
- [Step 2: time the embedding](#step-2-time-the-embedding)
- [Step 3: score the test splits once](#step-3-score-the-test-splits-once)
- [Step 4: apply the decision rule](#step-4-apply-the-decision-rule)
- [Results](#results)

## What are the tags and the conditions?

The chunkers add three reserved keys to the metadata of each chunk, so a tag field can project them. The [user guide](duckdb-vectors-guide#chunkers) gives their fallback order.

| Key | Value |
| --- | --- |
| `document.title` | Front matter `title`, else the first H1, else the file name without extension |
| `document.path` | Path relative to the indexed folder, without extension |
| `section.headings` | Text of the headings of the section, from H1 down, joined with ` > ` |

Each condition adds a set of tags to the embedded text and to the keyword index (the `both` placement of `kb-evaluate`).

| Condition | Tags |
| --- | --- |
| B | none, the baseline |
| T | `document.title` |
| H | `section.headings` |
| P | `document.path` |
| TH | title and headings |
| F | the page-level front matter keys of the corpus |
| THF | title, headings and F |
| C | section tags written by a model, measured before, for reference |
| THC | title, headings and C |

F is defined by one rule, so that it cannot be tuned: every page-level key of the front matter or sidematter of the corpus, except `sections`. That gives `repo`, `directory`, `extension` and `path` for the code set, `collection` and `document` for LegalBench-RAG, `company`, `doc_type`, `period` and `sector` for FinanceBench, and `topic` for the engineering pages.

## What do you need?

- A clone of this repository with `make setup` done, and no AWS account: this evaluation calls no model.
- The four corpora prepared as pages under `tmp/kb/<corpus>/pages`, with their section tags (condition C) and their validation set `tmp/kb/<corpus>/validation.json`, as in the [reproduction procedure](reproduce-tagged-retrieval-procedure). The engineering pages are private, so their figures cannot be checked by anyone else.
- The frozen splits of the earlier measurement, identified by their digests: code set `da768fde2106de04`, LegalBench-RAG `3a12ea0599e4425b`, FinanceBench `a67fb18cc0c6ca02`, engineering pages `b0389e706464bead`. A run that reports another digest is not comparable.
- The three embedding models through fastembed, downloaded once: `minishlab/potion-multilingual-128M` (potion-256, the default), `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (MiniLM-384) and `BAAI/bge-small-en-v1.5` (bge-small-384).
- A committed working tree for the test run. Each result file records the git SHA and whether the tree was dirty, so a test run on a dirty tree is not accepted.
- A quiet machine for the timing step. Other processes change the time to embed.
- Time. The MiniLM and bge runs on FinanceBench (27,922 chunks, nine conditions) take hours on a MacBook Pro M1.

## What is registered before the test?

The conditions, the corpora, the metric and the decision rule are written in a comment of the issue before any test split is scored with the new conditions. The comment is the pre-registration; this section restates it.

- Metric: Pass@20 in hybrid search, on the primary stratum of each corpus (`contextual` where it exists, otherwise all queries), compared with B by a paired bootstrap interval of 95% and a sign-flip p-value.
- One Holm correction over every test of the evaluation: each corpus, model and condition.
- A gain counts when Holm rejects and the interval is above zero. A loss counts when Holm rejects and the interval is below zero.
- A tag set becomes a default when, on the test splits, its gain counts on at least three of the four corpora with at least two of the three models, no corpus and no model shows a counted loss, and the time to embed with potion-256 grows by less than 20% against B on every corpus.
- Otherwise no default changes, and the results are guidance.
- The test splits were scored once with the earlier conditions. Scoring them again is acceptable because no choice of this evaluation is tuned on them: every choice is made on the development split.

## Step 1: explore on the development splits

Run every condition on the development split of each corpus and model. `--index-dir` keeps one index per model and condition, named `<model>-<condition>.duckdb`. The questions of the dev and test splits differ, but the chunks do not, so a later run on the other split finds every etag in the kept indexes and embeds nothing. The same holds after a failed run: the next run embeds only what is missing. `--free-tags` adds the conditions T, H, P, TH, and THF and THC from the sets named F and C.

```shell
$ .venv/bin/python -m scripts.kb_evaluate tmp/kb/legalbench/pages --work tmp/kb/legalbench \
    --backend fastembed:minishlab/potion-multilingual-128M --split dev \
    --free-tags --placements both --index-dir tmp/kb/legalbench/index \
    --tags 'F=collection: $.collection;document: $.document' \
    --tags 'C=context: $.retrieval.context' \
    --output tmp/kb/legalbench/results/free-dev-potion.json
```

The script `tmp/run-free-tags.sh dev` runs the four corpora with the three models. Print the tables with the analysis script, on development files only:

```shell
$ .venv/bin/python -m scripts.benchmark_kb_analyze tmp/kb/*/results/free-dev-*.json \
    --conditions T:both H:both P:both TH:both F:both THF:both C:both THC:both
```

Nothing in the conditions or in the rule changes because of what this step shows.

## Step 2: time the embedding

Time to embed is not read from the evaluation runs: the runs share a caching embedder between conditions, which hides the cost of longer texts. With `--time-embedding`, the script embeds the texts of each condition again with the wrapped model, with no cache, and keeps the best of three runs. Run it with potion-256 on each corpus and with nothing else busy on the machine.

```shell
$ .venv/bin/python -m scripts.kb_evaluate tmp/kb/legalbench/pages --work tmp/kb/legalbench \
    --backend fastembed:minishlab/potion-multilingual-128M --split test \
    --free-tags --placements both --time-embedding \
    --index-dir tmp/kb/legalbench/index \
    --tags 'F=collection: $.collection;document: $.document' \
    --tags 'C=context: $.retrieval.context' \
    --output tmp/kb/legalbench/results/free-test-potion.json
```

This command is also the test run of potion-256 in step 3, so the timing and the score come from one file.

## Step 3: score the test splits once

On a committed tree, run the command of step 2 for potion-256, and the same command without `--time-embedding` and with `--backend` set to MiniLM and bge, for each corpus. Name the files `free-test-<model>.json`. Run each test once. If a run fails, fix the cause and run it again with the same `--index-dir`; the result file of a failed run is not kept.

## Step 4: apply the decision rule

```shell
$ .venv/bin/python -m scripts.benchmark_kb_analyze tmp/kb/*/results/free-test-*.json \
    --conditions T:both H:both P:both TH:both F:both THF:both C:both THC:both
```

The script prints a table per corpus, then one line per condition: `default` or `no default`, the number of models with a gain, the number of counted losses, and the growth of the time to embed. Change the default of `tag_fields` in `src/duckdb_vectors/config.py` only for a condition that says `default`.

## Results

### Run log

All test runs are at commit `1674f3d`, with `--index-dir`, in the order potion-256, MiniLM-384, bge-small-384, on one MacBook Pro M1. The result files record `dirty: true`: the tree held one uncommitted edit of `documentation/reproduce-tagged-retrieval-procedure.md`, a page that this evaluation does not use. No other file differed from the commit. The split digests are those of the registration.

| Corpus | Chunks | Test queries | potion-256 | MiniLM-384 | bge-small-384 |
| --- | --- | --- | --- | --- | --- |
| Code set | 738 | 162 | 2 min | 4 min | 14 min |
| LegalBench-RAG | 7,199 | 374 | 8 min | 29 min | 126 min |
| Engineering pages | 5,293 | 418 | 7 min | 23 min | 98 min |
| FinanceBench | 27,922 | 110 | 10 min | 93 min | 511 min |

The potion runs include the timing pass. The development runs of the exploration step are kept as `free-dev-*.json` for the code set, LegalBench-RAG and the engineering pages with potion-256 and MiniLM-384, and for FinanceBench with potion-256. The dev runs were stopped when the test runs began, because nothing they show can change the registered conditions or rule. They are on a dirty tree and do not enter the decision.

### Test results

Pass@20 in hybrid search against B, on the primary stratum (`contextual` for the engineering pages, all queries elsewhere), with the 95% paired bootstrap interval. `*` marks a gain that Holm over the 96 tests of this evaluation rejects, with an interval above zero. No test shows a counted loss.

__Code set__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.810 | +0.033 [+0.011, +0.060] | +0.040 [+0.014, +0.070] | +0.023 [-0.004, +0.052] | +0.044 [+0.017, +0.077] | +0.003 [-0.032, +0.038] | +0.042 [+0.009, +0.079] | +0.062 [+0.018, +0.108] | +0.076 [+0.029, +0.125] |
| MiniLM-384 | 0.768 | +0.043 [+0.004, +0.085] | +0.032 [-0.012, +0.077] | +0.068 [+0.023, +0.114] | +0.071 [+0.026, +0.116] | +0.037 [-0.013, +0.089] | +0.041 [-0.014, +0.094] | +0.129 [+0.079, +0.182] * | +0.117 [+0.067, +0.170] * |
| bge-small-384 | 0.898 | +0.017 [+0.001, +0.039] | +0.010 [-0.011, +0.034] | -0.003 [-0.037, +0.031] | +0.014 [-0.008, +0.039] | -0.013 [-0.048, +0.020] | -0.002 [-0.031, +0.027] | +0.050 [+0.016, +0.086] | +0.050 [+0.016, +0.087] |

__LegalBench-RAG__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.583 | +0.035 [+0.013, +0.058] | +0.066 [+0.039, +0.095] * | +0.053 [+0.030, +0.078] * | +0.096 [+0.063, +0.130] * | +0.071 [+0.044, +0.099] * | +0.108 [+0.071, +0.145] * | +0.037 [+0.000, +0.074] | +0.150 [+0.109, +0.192] * |
| MiniLM-384 | 0.616 | +0.100 [+0.066, +0.135] * | +0.116 [+0.079, +0.155] * | +0.109 [+0.075, +0.146] * | +0.151 [+0.112, +0.190] * | +0.110 [+0.072, +0.149] * | +0.176 [+0.135, +0.219] * | +0.147 [+0.101, +0.192] * | +0.219 [+0.174, +0.265] * |
| bge-small-384 | 0.714 | +0.142 [+0.107, +0.178] * | +0.140 [+0.105, +0.175] * | +0.130 [+0.095, +0.166] * | +0.150 [+0.113, +0.187] * | +0.135 [+0.098, +0.171] * | +0.168 [+0.133, +0.204] * | +0.121 [+0.081, +0.162] * | +0.173 [+0.131, +0.214] * |

__Engineering pages__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.632 | +0.030 [+0.015, +0.046] * | +0.055 [+0.035, +0.074] * | +0.022 [+0.009, +0.036] * | +0.066 [+0.041, +0.090] * | +0.018 [+0.006, +0.031] | +0.077 [+0.051, +0.102] * | +0.088 [+0.064, +0.112] * | +0.121 [+0.092, +0.151] * |
| MiniLM-384 | 0.655 | +0.061 [+0.034, +0.088] * | +0.071 [+0.041, +0.101] * | +0.052 [+0.026, +0.079] * | +0.064 [+0.034, +0.095] * | +0.050 [+0.028, +0.074] * | +0.058 [+0.025, +0.090] * | +0.071 [+0.041, +0.102] * | +0.048 [+0.015, +0.082] |
| bge-small-384 | 0.746 | +0.045 [+0.023, +0.069] * | +0.056 [+0.032, +0.080] * | +0.033 [+0.009, +0.059] | +0.048 [+0.019, +0.078] | +0.040 [+0.021, +0.061] * | +0.045 [+0.015, +0.075] | +0.074 [+0.046, +0.103] * | +0.059 [+0.027, +0.089] * |

__FinanceBench__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.209 | +0.009 [-0.018, +0.045] | +0.014 [-0.018, +0.045] | +0.009 [-0.018, +0.045] | +0.032 [-0.023, +0.086] | -0.009 [-0.055, +0.036] | +0.045 [-0.009, +0.100] | +0.050 [+0.014, +0.095] | +0.050 [-0.005, +0.109] |
| MiniLM-384 | 0.262 | +0.041 [-0.005, +0.091] | +0.045 [-0.005, +0.095] | +0.041 [-0.005, +0.091] | +0.064 [+0.005, +0.123] | +0.105 [+0.041, +0.173] | +0.147 [+0.071, +0.226] * | +0.242 [+0.150, +0.335] * | +0.242 [+0.153, +0.335] * |
| bge-small-384 | 0.380 | +0.132 [+0.064, +0.205] * | +0.155 [+0.091, +0.223] * | +0.136 [+0.073, +0.209] * | +0.150 [+0.082, +0.223] * | +0.127 [+0.045, +0.209] | +0.082 [-0.005, +0.168] | +0.124 [+0.032, +0.218] | +0.120 [+0.026, +0.214] |

### Time to embed

Growth of the time to embed the texts of each condition with potion-256, against B, uncached, best of three runs. The time of B is in the first column.

| Corpus | B (seconds) | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Code set | 0.1 | +1% | +5% | +4% | -1% | +5% | +11% | +18% | +31% |
| LegalBench-RAG | 1.8 | +5% | +8% | +4% | +12% | +9% | +23% | +17% | +36% |
| Engineering pages | 0.9 | +4% | +4% | +2% | +9% | +1% | +8% | +21% | +28% |
| FinanceBench | 6.9 | +3% | +6% | +1% | +5% | +4% | +7% | +19% | +24% |

The time of B on the code set is 0.1 second, so its percentages are noise (TH is below B). The figure that counts for the rule is the largest growth over the four corpora, in the next table.

### Decision

| Condition | Models with a gain on 3 or more corpora | Corpora with a gain, per model | Counted losses | Largest time growth | Default |
| --- | --- | --- | --- | --- | --- |
| T | 1 of 3 | potion-256: 1; MiniLM-384: 2; bge-small-384: 3 | 0 | +5% | no |
| H | 1 of 3 | potion-256: 2; MiniLM-384: 2; bge-small-384: 3 | 0 | +8% | no |
| P | 0 of 3 | potion-256: 2; MiniLM-384: 2; bge-small-384: 2 | 0 | +4% | no |
| TH | 0 of 3 | potion-256: 2; MiniLM-384: 2; bge-small-384: 2 | 0 | +12% | no |
| F | 0 of 3 | potion-256: 1; MiniLM-384: 2; bge-small-384: 2 | 0 | +9% | no |
| THF | 1 of 3 | potion-256: 2; MiniLM-384: 3; bge-small-384: 1 | 0 | +23% | no |
| C | 1 of 3 | potion-256: 1; MiniLM-384: 4; bge-small-384: 2 | 0 | +21% | no |
| THC | 1 of 3 | potion-256: 2; MiniLM-384: 3; bge-small-384: 2 | 0 | +36% | no |

__No tag set becomes a default, and the default of `tag_fields` does not change.__ The rule asks for a counted gain on at least three corpora with at least two models. H comes closest: three corpora with bge-small-384, and two with potion-256 and MiniLM-384, no loss, and 8% more time to embed. T, P and TH fall further short. THF, C and THC also fail on time, with growth above 20%.

What the figures show, for guidance and not for the decision:

- The point estimates of T, H and TH are positive on all twelve combinations of corpus and model, and those of P on eleven. No interval lies entirely below zero.
- For T, H, P and TH, the gain runs from +0.035 to +0.151 on LegalBench-RAG, where it is counted for nearly every model, from +0.022 to +0.066 on the engineering pages, counted for T and H with all three models, from -0.003 to +0.071 on the code set, where none is counted, and from +0.009 to +0.150 on FinanceBench, counted only with bge-small-384.
- The rule misses because of the number of tests and of questions. The code set has 162 test questions and FinanceBench 110, and Holm covers 96 tests. A rule with fewer conditions, or more questions on these two corpora, could have a different outcome. Changing the rule now, after seeing these results, would not be a pre-registered test.
- Titles, headings and paths cost 4% to 12% more time to embed with potion-256. Section tags written by a model (C) gain more on most corpora, and cost 17% to 21% more, plus the cost of the model.

## Where do the numbers come from?

- Code: the commit of each row of the run log, with `scripts/kb_evaluate.py` and `scripts/benchmark_kb_analyze.py`.
- Data and splits: the corpora and digests of [the reproduction procedure](reproduce-tagged-retrieval-procedure).
- The method and the pre-registration are recorded in the issue that tracks this evaluation.
