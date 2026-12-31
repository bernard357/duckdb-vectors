---
name: evaluate-duckdb-vectors
license: MIT
description: >
  Measure whether a retrieval change helps a duckdb-vectors knowledge base, on
  questions it was not tuned on: validate a reference set, run a campaign of
  scenario manifests against one baseline with one Holm correction, and report
  each gain with its confidence interval and provenance.
  Use this whenever the user wants to know if tags, contexts, breadcrumbs,
  topics, SKOS concepts or a projection really improve search, or wants to
  compare several projections, or to build and keep a set of test questions.
  Triggers on: "evaluate retrieval", "measure tags", "compare projections", "run
  a benchmark campaign", "reference questions", "confidence interval", "is this
  gain significant", "evaluate-campaign".
  Do NOT use to write the annotations (use annotate-duckdb-vectors), to search an
  index (use duckdb-vectors), or to benchmark speed or memory.
---
# Evaluate retrieval with duckdb-vectors

Help a user decide, on evidence, whether a projection is worth keeping. The
method is the
[evaluation standard](https://bernard357.github.io/duckdb-vectors/evaluation-workbook);
the commands are in the
[evaluation procedure](https://bernard357.github.io/duckdb-vectors/evaluate-retrieval-procedure).
This skill runs them in the right order and reports what they say, all of it.
Read [references/evaluation-standard.md](references/evaluation-standard.md)
before the first run and [references/reporting.md](references/reporting.md)
before the report.

## Prerequisites

- `duckdb-vectors` installed, or run with `uv run --with duckdb-vectors python`.
  Generating or judging questions needs the extra of the provider in
  `annotation.model`; scoring a questions file needs no model at all.
- A baseline manifest, `.duckdb-vectors.yaml`, that sets `pages` and
  `embeddings`. Provider keys come from the environment only.
- Scenario manifests, one projection each; `annotate-duckdb-vectors` writes
  them with `write_scenarios.py`.

## Workflow

This is the stage "evaluate" of the
[cycle](https://bernard357.github.io/duckdb-vectors/build-knowledge-base-procedure): it
comes after `index`, and before any vocabulary is written. When only one knowledge
base is measured, with no scenario to compare, steps 1 and 2 are enough, then
`duckdb-vectors evaluate-retrieval --split dev` and `duckdb-vectors gaps`: each gap
names the stage that repairs it. Commands that write or grade questions can call a
paid model. Say it before you run them, and skip them without a clear yes.

1. __Get a questions file.__ If the user has `.questions-and-answers.yaml`, go
   to step 2. If not, build it: `generate-questions --file
   .questions-and-answers.yaml` mines questions from the pages,
   `review-questions --file .questions-and-answers.yaml` fills quotes, agent
   grades, ids and splits, and a person edits the file between the two. After
   a typo fix, `hash-questions --file .questions-and-answers.yaml` re-blesses
   the text without losing evidence.
2. __Lint it.__ `duckdb-vectors lint-questions --file .questions-and-answers.yaml`
   and `python scripts/validate_reference_set.py .questions-and-answers.yaml
   --pages <pages>`. A report names each problem; fix the file, never the
   checker. Tell the user about every warning, stale questions first.
3. __Check the campaign.__ `python scripts/run_campaign.py --reference-set
   .questions-and-answers.yaml --scenarios scenarios --check-only`. It refuses a
   scenario that changes the pages, the work folder, the embeddings, the
   chunking or the annotation of the baseline.
4. __Score dev.__ The same command without `--check-only`, with `--split dev`.
   Iterate on dev as often as the user likes.
5. __Score test once.__ With the user's agreement, and only the scenarios
   chosen on dev, run with `--split test`. Do not run test twice on the same
   questions; if the user insists, say that the second run is a new family of
   tests and must be reported as such.
6. __Report.__ `python scripts/summarize_campaign.py <results folder>` prints
   every scenario, the intervals, both p-values and the provenance. Quote it.

## Rules

- Never hide, drop or reorder a negative or insignificant result.
- Never call a gain real unless its interval excludes zero and its
  Holm-adjusted p-value is below 0.05; otherwise say "not shown".
- Never change the split, the questions or the decision rule after seeing a
  test result.
- Never write a vocabulary or a prompt after reading the test questions.
- A set of a few dozen questions is a smoke test: say so in the report.

## Links

- [How gains are measured](https://bernard357.github.io/duckdb-vectors/evaluation-workbook)
- [Measure a change](https://bernard357.github.io/duckdb-vectors/evaluate-retrieval-procedure)
- [Improve retrieval step by step](https://bernard357.github.io/duckdb-vectors/improve-retrieval-workbook)
