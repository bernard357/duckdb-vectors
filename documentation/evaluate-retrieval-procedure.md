---
description: "Measure whether a change improves retrieval on questions you did not tune it on."
---
# Evaluate retrieval on your own queries

You changed something, such as a tag, a context or an embedding model, and the answers look better. This procedure tells you whether they are, on questions that you did not tune the change on. A knowledge manager builds a set of questions with the passages that answer them, then compares each variant of the index with a baseline, with a confidence interval. It is the second layer of the [troubleshooting procedure](troubleshoot-retrieval-procedure), and it applies to every other layer.

The scripts live in `scripts/kb_*.py` and run through `make` targets from a clone of the repository. A few questions show a problem, and they do not measure a gain. Hence the need for a larger set, built before the change.

- [What do you need?](#what-do-you-need)
- [Which questions to use?](#which-questions-to-use)
- [Step 1: build the questions](#step-1-build-the-questions)
- [Step 2: freeze the split](#step-2-freeze-the-split)
- [Step 3: pool and judge the golden passages](#step-3-pool-and-judge-the-golden-passages)
- [Step 4: audit the judge](#step-4-audit-the-judge)
- [Step 5: measure the variants](#step-5-measure-the-variants)
- [How many questions are needed?](#how-many-questions-are-needed)
- [Follow-up](#follow-up)

## What do you need?

- A clone of this repository with `make setup` done.
- For the steps that call a model, AWS credentials allowed to call Claude Haiku 4.5 on Amazon Bedrock. The scripts use the `eu.anthropic.claude-haiku-4-5-20251001-v1:0` inference profile from `eu-central-1` by default, and `--model` and `--region` change it. If your pages are private, keep the calls in a region where you are allowed to send them.
- A working copy of the pages. Other procedures write sidematter files next to them.

To try the whole path first, without AWS and at no cost, add `--model fake` to `KB_ARGS` of every step that calls the model. A deterministic stand-in answers each prompt in the expected shape. Its answers only exercise the scripts, so do not read anything into the numbers. With `--backends hashing` for `pool`, and `--backend hashing` for `kb-evaluate`, nothing is downloaded either. On the eight pages of `fixtures/tagged/`, every step completes in seconds.

Each target takes `KB`, the folder of pages, and `WORK`, a folder for caches, the validation set and results (default `tmp/kb/<folder name>`). Extra options go through `KB_ARGS`. Every model answer is cached on disk by content, so a re-run costs nothing, and an edited page costs only that page.

## Which questions to use?

Real questions come first. Take them from the log of your search or of your support desk, and import them as they are. They are the only questions that say what your users want.

When you have no log, or too few queries, generate two strata of questions with the model:

- __Local questions__ are written from one passage, and a passage alone can answer them. They are a control: page context should not matter for them.
- __Contextual questions__ are written for one of two near-identical passages from different pages, so that only the page context tells them apart.

Why two strata? A set of questions written from one passage cannot show the effect of a tag. The passage already holds the words of the question, so the baseline is at 0.87 to 0.96 and there is no room to gain. Our first benchmark made this mistake, and its figures should not be cited. The contextual stratum is the one where a tag can help, and it is where you read your result.

Build the questions before you write any tag or context, so that the design of the tags cannot shape the test.

## Step 1: build the questions

```shell
$ make kb-validation KB=pages STEP=local KB_ARGS="--size 200"
$ make kb-validation KB=pages STEP=contextual KB_ARGS="--size 150"
$ make kb-validation KB=pages STEP=import KB_ARGS="--queries real-queries.txt"
```

Questions are only written from passages of at least 60 words. For a knowledge base of short sections, lower the limit with `KB_ARGS="--size 200 --min-words 30"` on `local` and `contextual`.

## Step 2: freeze the split

```shell
$ make kb-validation KB=pages STEP=split
```

`split` assigns whole pages to a dev split (about 30%) and a test split, and freezes the assignment with a digest. Choose prompts, fields and thresholds on dev only, and score test once. A later `split` refuses to change a frozen split unless you pass `--force`, which voids earlier test results.

## Step 3: pool and judge the golden passages

The golden passages of each question come from pooling and judging. `pool` collects the top 20 results of several search systems. `judge` has the model grade each pooled passage 0, 1 or 2 against the question and its reference answer, without seeing any tag or context. A passage graded 1 or more is golden.

```shell
$ make kb-validation KB=pages STEP=pool
$ make kb-validation KB=pages STEP=judge KB_ARGS="--batch"
```

The judge makes one call per pooled passage, tens of thousands for a few hundred questions. Run it as a batch job, as the [generation procedure](generate-contextual-tags-procedure#how-to-use-batch-inference) explains.

## Step 4: audit the judge

Check the judge against a person, before you trust any number:

```shell
$ make kb-validation KB=pages STEP=audit KB_ARGS="--size 60"
```

`audit` writes `WORK/audit.yaml`: 60 questions, balanced across strata, each with its source passage, one passage that the judge kept and one that it rejected. Fill `question_valid` (yes or no) once per question, and `human_grade` (0, 1 or 2) before each passage. The grades of the judge are in `WORK/audit-judge.yaml`. Do not open it before you are done. Then:

```shell
$ make kb-validation KB=pages STEP=kappa
```

`kappa` reports Cohen's κ between you and the judge, on the 0 to 2 grades and on golden or not. Golden or not is what Pass@k uses. If its κ is below 0.6, then revise the judge prompt (`fixtures/prompts/relevance-judge.v*.md`) and judge again. On our engineering pages, κ on golden or not was 0.736.

## Step 5: measure the variants

`kb-evaluate` indexes the same chunks once per condition and compares each with the baseline, per stratum, with a 95% paired bootstrap interval. The baseline has no tags. Each tag set is measured in the embedding, in the keyword index, and in both.

A tag set is `NAME=label: $.path;label: $.path`. To measure the projected metadata of the [first layer](project-tags-in-embeddings-procedure):

```shell
$ make kb-evaluate KB=pages KB_ARGS="--split dev \
    --tags 'title=title: \$.document.title' \
    --tags 'headings=where: \$.section.headings'"
```

To measure a context written by a model, which the [generation procedure](generate-contextual-tags-procedure) produces:

```shell
$ make kb-evaluate KB=pages TAGS="context=context: \$.retrieval.context" KB_ARGS="--split dev"
```

Results go to `WORK/results/`. Iterate on dev. When the choice is made, run `--split test` once and report that. Then index with the chosen tags, as in the [projection procedure](project-tags-in-embeddings-procedure#step-1-declare-the-tags). To look at the tags that you kept, use the [inspection procedure](inspect-knowledge-base-procedure).

A gain counts when its interval excludes zero. If you test several sets at once, then correct for the number of tests, as the [evaluation of the tags that cost nothing](metainformation-evaluation-procedure#what-is-registered-before-the-test) does with a Holm correction.

## How many questions are needed?

There is no magic number, and the width of the interval is what to read. In our runs the test splits had 110 to 374 questions in the contextual stratum. With 110 and 162 questions, the intervals were too wide for most gains to count after the correction, even when every estimate was positive. With 180 and 374 questions, gains of 0.03 to 0.15 counted.

As a rule of thumb, which is our judgement and not a measured threshold, start with 150 contextual questions, and add more if the interval of the gain that you care about still spans zero. A small gain needs more questions than a large one. If you cannot afford them, then say so in your report and treat the result as a hint. The measures and costs that we observed are in the [performance workbook](tagged-retrieval-background-workbook#what-does-curation-cost).

## Follow-up

- [Generate contextual tags](generate-contextual-tags-procedure): the third layer, which `kb-evaluate` measures.
- [Project tags in embeddings](project-tags-in-embeddings-procedure): the first layer.
- [Reproduce the tagged benchmark](reproduce-tagged-retrieval-procedure): the same measure on public corpora.
- [Performance workbook](performance-workbook): the measured gains and costs.
- [Issue #65](https://github.com/bernard357/duckdb-vectors/issues/65): the method and its pre-registration.
