---
sidebar_label: Evaluation standard
description: "The standard way to measure a retrieval annotation: a portable reference set, a frozen split, a judged pool, paired intervals, one correction per campaign, and the provenance to report."
---
# Evaluation standard

An annotation that looks better on three questions has not been measured. This page states the evaluation method that `duckdb-vectors` supports, from the first question to the decision to keep a projection, and the mistakes that invalidated our first benchmark. The [evaluation procedure](evaluate-retrieval-procedure) is the runbook for its commands; this page is the method behind it.

## What is the standard process?

```mermaid
flowchart TD
    Q[1. Questions: real first,<br/>generated strata when needed] --> S[2. Freeze the split]
    S --> P[3. Pool and judge]
    P --> A[4. Audit the judge]
    A --> R[5. Export the reference set]
    R --> V[6. Assess and annotate]
    V --> D[7. Score dev, choose]
    D --> T[8. Score test once,<br/>one correction]
    T --> K[9. Report with provenance]
```

1. __Questions.__ Real questions from a search or support log come first. When there are too few, generate the two strata that the [procedure](evaluate-retrieval-procedure#which-questions-to-use) describes: local questions, which a passage answers alone, and contextual questions, which only the page tells apart.
2. __Split.__ `split-questions` assigns whole pages to dev and test, about 30% dev, and freezes the assignment with a digest. Choose on dev; report on test.
3. __Pool and judge.__ `pool-passages` collects the top 20 of several systems for each question; `judge-passages` grades each pooled passage 0, 1 or 2 without seeing any tag or context. A passage graded 1 or more is golden.
4. __Audit.__ A person grades a balanced sample blind, with `audit-judge` and `score-audit`. Cohen's κ on golden or not must reach 0.6, or the judge prompt is revised, under `prompts.judge-passage-relevance` in the manifest, and the pool judged again.
5. __Export.__ `export-reference-set` writes the questions, answers, grades and split as one portable file, under a licence, with a digest.
6. __Annotate.__ Only now assess a vocabulary and write the annotations. The questions cannot be shaped by them.
7. __Dev.__ Score the scenarios on dev, iterate, and choose the few that deserve a test.
8. __Test, once.__ Score the chosen scenarios on test in one campaign, with one correction across them.
9. __Report__ the gain, its interval, both p-values and the provenance.

## What is a reference set?

The working file of the question steps, `validation.json`, holds pools, caches and a log. A reference set is what remains once a person has rated it: one YAML file that travels with the corpus, so that a third party scores the same questions.

```yaml
version: 1
corpus: tagged
licence: CC-BY-4.0
provenance: {written_by: ..., judged_by: ..., verified_by: ..., prompts: {}}
strata: [local, contextual]
split: {dev_share: 0.3, seed: 0}
questions:
  - id: local-0001
    question: How long does a refund take?
    answer: Thirty days from the purchase.
    stratum: local
    source: refund-policy.md
    split: test
    valid: true
    evidence:
      - {chunk: "refund-policy.md:0", grade: 2}
      - {chunk: "pricing.md:1", grade: 0}
```

| Rule | Why |
| --- | --- |
| Every question has `valid: true` or `false` | A set is the end of the manual work, not a draft of it |
| A valid question has evidence graded 1 or more | A question without a golden passage cannot pass or fail |
| Ids are unique, strata are declared, `split` is `dev` or `test` | The split and the strata are what the tests are computed over |
| A licence is set | A set without one cannot be shared |

The digest is a SHA-256 over the corpus, the strata, the split rule and the questions, in a stable order. Licence, provenance and comments are not part of it, so two files with the same digest give the same scores. A commented template is in [`fixtures/evaluation/reference-set.template.yaml`](https://github.com/bernard357/duckdb-vectors/blob/main/fixtures/evaluation/reference-set.template.yaml), and a 14-question smoke test in [`fixtures/evaluation/tagged/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/evaluation/tagged).

```shell
$ duckdb-vectors export-reference-set reference-set.yaml --licence CC-BY-4.0
$ duckdb-vectors import-reference-set reference-set.yaml
```

### Why quote the evidence?

A chunk id holds for one chunking only. Version 2 of the format names each passage by its page and a quote of its text, so the same questions score any chunking of the same pages. Keep it as `.questions-and-answers.yaml` at the root of the pages: `evaluate-retrieval` and `evaluate-campaign` read it when `--reference-set` is not given.

```yaml
version: 2
questions:
  - id: local-0001
    # question, answer, stratum, source, split and valid as in version 1
    evidence:
      - {page: refund-policy.md, quote: "The refund window is 30 days.", grade: 2}
```

Before a run, each quote becomes the group of chunks of its page that match it: a chunk that holds the whole quote, or a shorter chunk that lies inside it, after case and spacing are normalized. Matching reads the text cut from the page, never projected tags. A question whose quote left its page is stale, and one whose quote no chunk can match is unreachable under that chunking. Both are left out of the score and listed in the result. `check-questions-and-answers` lists the stale ones and exits with status 1, so CI can catch an edit that breaks a question.

`import-reference-set` makes a set the questions of a work folder, keeps its frozen split, and refuses to replace existing questions without `--force`. The chunk ids depend on the chunking: a set made with one chunker needs pooling and judging again for another.

## Which metrics are reported?

| Metric | Meaning | Used for |
| --- | --- | --- |
| Pass@k | Share of questions with a golden passage in the top k | The primary test, at k = 10 or 20 |
| Failure@k | 1 − Pass@k | Reading a gain as "failures removed", as Anthropic reports |
| Failure reduction | Relative drop of Failure@k | Comparing with published results |
| MRR | Mean reciprocal rank of the first golden passage | Secondary |
| nDCG@k | Graded gain, from the 0 to 2 grades | Exploratory: on our pages the judge and the person agreed less on the grades than on golden or not |

Scores are computed per stratum, and for all questions together. Read the stratum where the method should matter: the contextual one for every annotation of this family.

## How is a difference tested?

Every comparison is paired: the same questions, the same chunks, the same embedder, with and without the projection.

- __Paired bootstrap.__ The per-question differences are resampled 10,000 times with a fixed seed. The 95% interval is the 2.5th and 97.5th percentiles of the resampled means.
- __Sign-flip test.__ The sign of each per-question difference is flipped at random 10,000 times; the p-value is the share of flips whose mean is as extreme as the observed one.
- __Holm correction.__ When several scenarios are tested on the same questions, the p-values are sorted and the smallest is multiplied by the number of tests, the next by one less, and so on, each kept at least as large as the one before. The adjusted p-value is what counts.

A gain counts when its interval excludes zero and its Holm-adjusted p-value is below 0.05. A gain that passes the interval and fails the correction is reported as "not shown", with both numbers.

## How does a campaign run?

`evaluate-campaign` scores a folder of scenario manifests against one baseline, on one reference set, in one run:

```shell
$ duckdb-vectors --manifest baseline.yaml evaluate-campaign \
    --reference-set reference-set.yaml \
    --scenarios scenarios/ --split test --k 20
scenario                 mode     failure@20    gain      95% interval       p  p(holm)
context                  hybrid        0.129  +0.062 [+0.018, +0.108]  0.0083   0.0083 *
1 tests, Holm at 0.05; reference set 949d4693607e5286
```

This run is real. It scores the `context` scenario of [`fixtures/scenarios/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/scenarios), alone in its folder, on the 162 test questions of Anthropic's code set, whose pages already carry the contexts that `annotate` wrote with Claude Haiku 4.5, so it calls no model; it took 22 seconds with potion-256 at commit `7856681`. The reference set was written from the set's `validation.json` with `export-reference-set --licence MIT`, and the run wrote `context.json` and `campaign.json`. Failure@20 falls from 0.191 to 0.129, a cut of 32%, against the 33% that [the results workbook](tagged-retrieval-results-workbook#does-it-reproduce-anthropic-s-result) reports for the same embedder: the campaign reproduces the published gain. The campaign:

- builds the baseline index once, and every scenario on the same chunks and embedder cache;
- refuses, before anything is indexed, a scenario that sets `pages`, `work`, `embeddings`, `chunking` or `annotation` to another value than the baseline, and names the key and both values;
- scores each scenario in hybrid search when it sets `bm25`, in vector search otherwise;
- applies one Holm correction across all its scenarios;
- prints every scenario, negative and insignificant ones included;
- writes one result file per scenario, which `compare-results` reads, and `campaign.json`.

The scenarios of the annotation family are in [`fixtures/scenarios/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/scenarios): `title`, `path`, `breadcrumbs`, `notes`, `context`, `topics`, `skos-labels`, `skos-hierarchy` and `breadcrumbs-notes-context`. Each sets only its projection; the baseline manifest owns the rest.

To score the whole annotation matrix, every method before and after the text, with and without the keyword index, on several embedders, run [`scripts/benchmark_annotations.py`](https://github.com/bernard357/duckdb-vectors/blob/main/scripts/benchmark_annotations.py) from a clone of the repository. It writes the scenarios, runs one campaign per model with the same functions as `evaluate-campaign`, each model with its own Holm correction, and prints one table; `--dry-run` lists the matrix and runs nothing.

A campaign is a family of tests. Run the dev campaign as often as you like. Run the test campaign once, with the scenarios chosen on dev, and do not add a scenario to it afterwards: a second test campaign on the same questions is a new family, and its results must say so.

## How do you replay the code set campaign?

Anyone can replay the run above from a clone of the repository, with no account and no model call, in about a minute:

```shell
$ make setup-python
$ uv run python -m scripts.benchmark_kb_datasets anthropic \
    --folder tmp/kb/anthropic/pages --work tmp/kb/anthropic
$ printf 'version: 1\npages: pages\nwork: .\nembeddings: fastembed:minishlab/potion-multilingual-128M\n' \
    > tmp/kb/anthropic/baseline.yaml
$ uv run duckdb-vectors --manifest tmp/kb/anthropic/baseline.yaml \
    annotate --from-pack fixtures/benchmarks/anthropic-contexts.json.gz
$ uv run duckdb-vectors --manifest tmp/kb/anthropic/baseline.yaml \
    export-reference-set tmp/kb/anthropic/reference-set.yaml --licence MIT
$ mkdir -p tmp/kb/anthropic/scenarios
$ cp fixtures/scenarios/context.yaml tmp/kb/anthropic/scenarios/
$ uv run duckdb-vectors --manifest tmp/kb/anthropic/baseline.yaml \
    evaluate-campaign --reference-set tmp/kb/anthropic/reference-set.yaml \
    --scenarios tmp/kb/anthropic/scenarios --split test --k 20
```

The first command downloads the code set from Anthropic's cookbook, pinned to one commit. The pack writes the contexts that Claude Haiku 4.5 wrote for our run, so the replay calls no model. The reference set must have the digest `949d4693607e5286`, else your pages differ from ours. Keep the `context` scenario alone in its folder: the SKOS scenarios of `fixtures/scenarios/` need a concept scheme, which the code set does not have, and the campaign refuses them. You should get the table above within the margin of ties: failure@20 0.129, gain +0.062 [+0.018, +0.108].

Before that, check the commands with the smoke test of [`fixtures/evaluation/tagged/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/evaluation/tagged), which runs in seconds with the offline embedder.

__Replayed at release v261211.__ On December 11, 2026, Claude Code, the agent that maintains this repository with its author, cloned tag `v261211` from GitHub into an empty folder, with empty caches for uv and the embedding model, and ran the smoke test and the commands above as printed. The smoke test scored its nine scenarios on 14 questions in 18 seconds, and the campaign gave reference set `949d4693607e5286`, failure@20 0.129 and gain +0.062 [+0.018, +0.108], p 0.0083, the published figures exactly, in 37 seconds with the download of the model. This replay ran on the author's machine and was not done by a second person, so it shows that the tag and its documentation reproduce the result, not that a newcomer can follow them. A rehearsal before the tag found two broken steps, both fixed in this release: a context pack that no longer matched the section ids of the pages, and a smoke test that refused its SKOS scenarios.

## What must a report carry?

`campaign.json` records what a reader needs to replay the run:

| Field | Holds |
| --- | --- |
| `reference_set` | Digest, licence and number of questions |
| `split`, `split_digest` | Which questions were scored, and the frozen assignment |
| `git` | The commit and dirty flag of the pages' work tree |
| `backend`, `chunker` | The embedding model and the chunker spec |
| `prompt_versions` | The prompts behind the questions and the judge, from the provenance |
| `vocabularies` | The SHA-256 of `.skos.ttl`, `.skos.yaml` and `.topics.yaml`, when present |
| `baseline` | Manifest, its digest, and its embedding time |
| `scenarios[]` | Manifest and digest, projection, mode, failure, gain, interval, p, adjusted p, significance, per-stratum gains, embedding time and growth |
| `tests`, `correction`, `alpha` | The size of the family and how it was corrected |

A published result quotes the gain with its interval, the adjusted p-value, the number of questions in the stratum, and the reference-set digest. A result without its interval is not reported.

## When is a projection kept?

Write the rule before you score test, and do not change it afterwards. The rule this repository used for a default projection, in the [free tags experiment](metainformation-evaluation-procedure#what-is-registered-before-the-test), is:

- a counted gain on at least three corpora, with at least two embedders;
- no counted loss on any test;
- less than 20% more time to embed with the default model.

For your own knowledge base, one corpus and one embedder, a simpler rule is enough: keep the projection when its gain counts in the stratum it targets, it shows no counted loss in another stratum, and its embedding time is acceptable to you. When the interval is too wide to decide, add questions, as the procedure's [rule of thumb](evaluate-retrieval-procedure#how-many-questions-are-needed) suggests, rather than lowering the bar.

## What invalidated the first benchmark?

Our first benchmark reported gains that should not be cited. Each mistake has a rule above that prevents it.

| Anti-pattern | What happened | Rule |
| --- | --- | --- |
| Questions written from one passage | Baselines at 0.87 to 0.96; no room for a tag to help | Contextual stratum, real questions first |
| One golden chunk per question | A second right passage counted as a miss | Pool and judge |
| A statistic chosen because it looked predictive | It did not predict benefit | Decide on dev, test once |
| A rule fitted on the tags it was checked against | Circular evidence | Freeze the split before annotating |
| Many conditions, no correction | Lucky gains | One Holm correction per campaign |
| A judge nobody checked | Unknown error | Audit, κ ≥ 0.6 |
| A rule changed after the results | Not a test | Register the rule first |

Two more, which a campaign now refuses: scenarios that silently read other pages or another embedder than the baseline, and a vocabulary tuned after the questions were seen.

## Next steps

- Run the commands with the [evaluation procedure](evaluate-retrieval-procedure).
- Choose what to measure with the [annotations hub](annotations-workbook).
- Read the measured results in the [results workbook](tagged-retrieval-results-workbook).
