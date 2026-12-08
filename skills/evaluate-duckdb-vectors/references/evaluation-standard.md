# The evaluation standard, in short

The full text, with the reasons, is the
[evaluation workbook](https://bernard357.github.io/duckdb-vectors/evaluation-workbook).

## The nine steps

1. Questions: real ones first; generated `local` and `contextual` strata when
   there are too few.
2. Freeze the split by page, about 30% dev, with a digest.
3. Pool the top 20 of several systems; judge each passage 0, 1 or 2 without
   any tag or context. Golden is a grade of 1 or more.
4. Audit the judge against a person: Cohen's κ on golden or not ≥ 0.6.
5. Export the reference set: one YAML file, licence, digest.
6. Only now assess a vocabulary and write the annotations.
7. Score the scenarios on dev; choose.
8. Score the chosen scenarios on test, once, in one campaign.
9. Report the gain, its interval, both p-values and the provenance.

## The statistics

| Tool | Setting |
| --- | --- |
| Metric | Pass@k, k = 10 by default for a campaign; read as Failure@k too |
| Interval | Paired bootstrap, 10,000 resamples, seed 0, 95% |
| Test | Sign-flip, 10,000 flips |
| Correction | Holm, across every scenario of the campaign |
| Mode | Hybrid search when the scenario sets `bm25`, vector search otherwise |

A gain counts when its interval excludes zero and its Holm-adjusted p-value
is below 0.05.

## The decision rule

Write it before scoring test. For one knowledge base: keep a projection when
its gain counts in the stratum it targets, no other stratum shows a counted
loss, and the extra time to embed is acceptable. Too wide an interval means
more questions, not a lower bar.

## The anti-patterns

- Questions written from one passage only: the baseline is already near 1.
- One golden chunk per question: a second right passage counts as a miss.
- A vocabulary, a prompt or a field chosen after seeing the test questions.
- Many scenarios with no correction.
- A judge nobody audited.
- A rule changed after the results.
- A scenario that reads other pages, another embedder or another chunking than
  the baseline; the campaign refuses it.
