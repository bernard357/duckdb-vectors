# Free tags results

> This page records measurements. It is not required reading: you can use the package without it.

These runs projected `section.headings` with `--free-tags`. [Issue #108](https://github.com/bernard357/duckdb-vectors/issues/108) replaced the key with the `breadcrumbs` that `annotate` writes, and the tag sets with scenario manifests.

The results of the [free tags experiment](metainformation-evaluation-procedure.md), which tests tags that cost no model call.

__A third embedder is left out.__ The runs also used paraphrase-multilingual-MiniLM-L12-v2. It reads 128 tokens, and fastembed cuts the rest of each chunk: 55% of the engineering chunks and 92% to 99% of the chunks of the other corpora were cut before any tag was added, so its results measured the start of each chunk only. They are left out of this page, and the result files keep them. potion-256 and bge-small-384 read 512 tokens, and cut 1% to 9% of the chunks. The Holm correction still covers the 96 registered tests, the 32 of the left-out embedder included, which can only make it stricter for the 64 shown here.

## Results

### Run log

All test runs are at commit `1674f3d`, with `--index-dir`, in the order potion-256, the left-out embedder, bge-small-384, on one MacBook Pro M1. The result files record `dirty: true`: the tree held one uncommitted edit of `specs/64-tagged-retrieval/reproduce-tagged-retrieval-procedure.md`, a page that this evaluation does not use. No other file differed from the commit. The split digests are those of the registration.

| Corpus | Chunks | Test queries | potion-256 | bge-small-384 |
| --- | --- | --- | --- | --- |
| Code set | 738 | 162 | 2 min | 14 min |
| LegalBench-RAG | 7,199 | 374 | 8 min | 126 min |
| Engineering pages | 5,293 | 418 | 7 min | 98 min |
| FinanceBench | 27,922 | 110 | 10 min | 511 min |

The potion runs include the timing pass. The development runs of the exploration step are kept as `free-dev-*.json` for the code set, LegalBench-RAG and the engineering pages with potion-256 and the left-out embedder, and for FinanceBench with potion-256. The dev runs were stopped when the test runs began, because nothing they show can change the registered conditions or rule. They are on a dirty tree and do not enter the decision.

### Test results

Pass@20 in hybrid search against B, on the primary stratum (`contextual` for the engineering pages, all queries elsewhere), with the 95% paired bootstrap interval. `*` marks a gain that Holm over the 96 tests of this evaluation rejects, with an interval above zero. No test shows a counted loss.

__Code set__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.810 | +0.033 [+0.011, +0.060] | +0.040 [+0.014, +0.070] | +0.023 [-0.004, +0.052] | +0.044 [+0.017, +0.077] | +0.003 [-0.032, +0.038] | +0.042 [+0.009, +0.079] | +0.062 [+0.018, +0.108] | +0.076 [+0.029, +0.125] |
| bge-small-384 | 0.898 | +0.017 [+0.001, +0.039] | +0.010 [-0.011, +0.034] | -0.003 [-0.037, +0.031] | +0.014 [-0.008, +0.039] | -0.013 [-0.048, +0.020] | -0.002 [-0.031, +0.027] | +0.050 [+0.016, +0.086] | +0.050 [+0.016, +0.087] |

__LegalBench-RAG__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.583 | +0.035 [+0.013, +0.058] | +0.066 [+0.039, +0.095] * | +0.053 [+0.030, +0.078] * | +0.096 [+0.063, +0.130] * | +0.071 [+0.044, +0.099] * | +0.108 [+0.071, +0.145] * | +0.037 [+0.000, +0.074] | +0.150 [+0.109, +0.192] * |
| bge-small-384 | 0.714 | +0.142 [+0.107, +0.178] * | +0.140 [+0.105, +0.175] * | +0.130 [+0.095, +0.166] * | +0.150 [+0.113, +0.187] * | +0.135 [+0.098, +0.171] * | +0.168 [+0.133, +0.204] * | +0.121 [+0.081, +0.162] * | +0.173 [+0.131, +0.214] * |

__Engineering pages__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.632 | +0.030 [+0.015, +0.046] * | +0.055 [+0.035, +0.074] * | +0.022 [+0.009, +0.036] * | +0.066 [+0.041, +0.090] * | +0.018 [+0.006, +0.031] | +0.077 [+0.051, +0.102] * | +0.088 [+0.064, +0.112] * | +0.121 [+0.092, +0.151] * |
| bge-small-384 | 0.746 | +0.045 [+0.023, +0.069] * | +0.056 [+0.032, +0.080] * | +0.033 [+0.009, +0.059] | +0.048 [+0.019, +0.078] | +0.040 [+0.021, +0.061] * | +0.045 [+0.015, +0.075] | +0.074 [+0.046, +0.103] * | +0.059 [+0.027, +0.089] * |

__FinanceBench__

| Model | Baseline Pass@20 | T | H | P | TH | F | THF | C | THC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| potion-256 | 0.209 | +0.009 [-0.018, +0.045] | +0.014 [-0.018, +0.045] | +0.009 [-0.018, +0.045] | +0.032 [-0.023, +0.086] | -0.009 [-0.055, +0.036] | +0.045 [-0.009, +0.100] | +0.050 [+0.014, +0.095] | +0.050 [-0.005, +0.109] |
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
| T | 1 of 2 | potion-256: 1; bge-small-384: 3 | 0 | +5% | no |
| H | 1 of 2 | potion-256: 2; bge-small-384: 3 | 0 | +8% | no |
| P | 0 of 2 | potion-256: 2; bge-small-384: 2 | 0 | +4% | no |
| TH | 0 of 2 | potion-256: 2; bge-small-384: 2 | 0 | +12% | no |
| F | 0 of 2 | potion-256: 1; bge-small-384: 2 | 0 | +9% | no |
| THF | 0 of 2 | potion-256: 2; bge-small-384: 1 | 0 | +23% | no |
| C | 0 of 2 | potion-256: 1; bge-small-384: 2 | 0 | +21% | no |
| THC | 0 of 2 | potion-256: 2; bge-small-384: 2 | 0 | +36% | no |

__No tag set becomes a default, and the default of `tag_fields` does not change.__ The rule asks for a counted gain on at least three corpora with at least two models. H comes closest: three corpora with bge-small-384, and two with potion-256, no loss, and 8% more time to embed. T, P and TH fall further short. THF, C and THC also fail on time, with growth above 20%.

What the figures show, for guidance and not for the decision:

- The point estimates of T, H and TH are positive on all eight combinations of corpus and model, and those of P on seven. No interval lies entirely below zero.
- For T, H, P and TH, the gain runs from +0.035 to +0.150 on LegalBench-RAG, where it is counted for every set but T with potion-256, from +0.022 to +0.066 on the engineering pages, counted for T and H with both models, from -0.003 to +0.044 on the code set, where none is counted, and from +0.009 to +0.155 on FinanceBench, counted only with bge-small-384.
- The rule misses because of the number of tests and of questions. The code set has 162 test questions and FinanceBench 110, and Holm covers 96 tests. A rule with fewer conditions, or more questions on these two corpora, could have a different outcome. Changing the rule now, after seeing these results, would not be a pre-registered test.
- Titles, headings and paths cost 4% to 12% more time to embed with potion-256. Section tags written by a model (C) gain more on most corpora, and cost 17% to 21% more, plus the cost of the model.

## Next steps

- [Free tags experiment](metainformation-evaluation-procedure.md): the protocol behind these numbers.
- [Tagged retrieval results](../64-tagged-retrieval/tagged-retrieval-results-workbook.md): the main benchmark.
- [Project tags in embeddings](https://bernard357.github.io/duckdb-vectors/project-tags-in-embeddings-procedure): use tags in your own index.
