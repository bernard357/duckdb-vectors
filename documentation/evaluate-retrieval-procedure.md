---
sidebar_label: Evaluate retrieval
description: "Measure whether a change improves retrieval on questions you did not tune it on."
---
# Evaluate retrieval on your own queries
You changed something, such as a tag, a context or an embedding model, and the answers look better. This procedure tells you whether they are, on questions that you did not tune the change on. A knowledge manager builds a set of questions with the passages that answer them, then compares each variant of the index with a baseline, with a confidence interval. It is the second layer of the [troubleshooting procedure](troubleshoot-retrieval-procedure), and it applies to every other layer.
A few questions show a problem, and they do not measure a gain. Hence the need for a larger set, built before the change.
## What do you need?
- `pip install "duckdb-vectors[anthropic]"`, or the extra of the provider that generates and judges the questions: `bedrock`, `anthropic` or `openai`.
- A [manifest](manifest-reference) next to the pages, written by `duckdb-vectors init`, with an `annotation.model` for the steps that call a model. If your pages are private, keep the calls with a provider and in a region where you are allowed to send them.
- A working copy of the pages. Other procedures write sidematter files next to them.
To try the whole path first, with no provider and at no cost, set `annotation.model: fake` and `embeddings: local:hashing`. A deterministic stand-in answers each prompt in the expected shape. Its answers only exercise the commands, so do not read anything into the numbers. On the eight pages of `fixtures/tagged/`, every step completes in seconds.
The questions, the split, the audit and the results live in the `work` folder of the manifest. Every model answer is cached on disk by content, so a re-run costs nothing, and an edited page costs only that page. `duckdb-vectors status` shows the questions and their split, and names the next command to run.
## Which questions to use?
Real questions come first. Take them from the log of your search or of your support desk, and import them as they are. They are the only questions that say what your users want.
When you have no log, or too few queries, generate two strata of questions with the model:
- __Local questions__ are written from one passage, and a passage alone can answer them. They are a control: page context should not matter for them.
- __Contextual questions__ are written for one of two near-identical passages from different pages, so that only the page context tells them apart.
- __Footnote questions__ are written from a passage that calls a footnote and from the text of that note, so that the answer needs both. Use them when your pages have footnotes, to measure the [notes](chunkers-reference#footnotes) projected after each chunk.
Why two strata? A set of questions written from one passage cannot show the effect of a tag. The passage already holds the words of the question, so the baseline is at 0.87 to 0.96 and there is no room to gain. Our first benchmark made this mistake, and its figures should not be cited. The contextual stratum is the one where a tag can help, and it is where you read your result.
Build the questions before you write any tag or context, so that the design of the tags cannot shape the test.
## Step 1: build the questions

```shell
$ duckdb-vectors generate-questions --local 200 --contextual 150
$ duckdb-vectors import-questions real-queries.txt
```

With `--footnote N`, the command also writes N footnote questions. The chunk text keeps its notes where they are written, whatever the manifest projects, so the questions do not depend on the projection under test. Questions are written in the language of their passage.
`import-questions` adds real questions, one per line. Questions are only written from passages of at least 60 words. For a knowledge base of short sections, lower the limit with `--min-words 30`.
## Step 2: freeze the split

```shell
$ duckdb-vectors split-questions
```

`split-questions` assigns whole pages to a dev split (about 30%) and a test split, and freezes the assignment with a digest. Choose prompts, fields and thresholds on dev only, and score test once. A later run refuses to change a frozen split unless you pass `--force`, which voids earlier test results.
## Step 3: pool and judge the golden passages
The golden passages of each question come from pooling and judging. `pool-passages` collects the top 20 results of several search systems. `judge-passages` has the model grade each pooled passage 0, 1 or 2 against the question and its reference answer, without seeing any tag or context. A passage graded 1 or more is golden.

```shell
$ duckdb-vectors pool-passages
$ duckdb-vectors judge-passages
```

The judge makes one call per pooled passage, tens of thousands for a few hundred questions. With a `bedrock:` model and a `batch` section in the manifest, the command runs as batch jobs, and exits with status 3 until they finish. Run it again, as the [generation procedure](generate-contextual-tags-procedure#how-to-use-batch-inference) explains.
## Step 4: audit the judge
Check the judge against a person, before you trust any number:

```shell
$ duckdb-vectors audit-judge --size 60
```

`audit-judge` writes `audit.yaml` in the work folder: 60 questions, balanced across strata, each with its source passage, one passage that the judge kept and one that it rejected. Fill `question_valid` (yes or no) once per question, and `human_grade` (0, 1 or 2) before each passage. The grades of the judge are in `audit-judge.yaml`. Do not open it before you are done. Then:

```shell
$ duckdb-vectors score-audit
```

`score-audit` reports Cohen's κ between you and the judge, on the 0 to 2 grades and on golden or not. Golden or not is what Pass@k uses. A passage of the sheet that the judge has not graded, for example because the questions were pooled again after `audit-judge`, is left out and counted in `unjudged`. If its κ is below 0.6, then revise the judge prompt, `relevance-judge`, and judge again. On our engineering pages, κ on golden or not was 0.736.
## Step 5: measure the variants
`evaluate-retrieval` scores one scenario against a baseline, per stratum, with a 95% paired bootstrap interval. A scenario is the projection that `index` would use: `prefix.fields`, `suffix.fields` and `bm25`. The baseline projects nothing. Both index the same chunks, with the embeddings of the manifest.
Write each scenario as a small manifest next to the main one, with the same keys as for `index`. The repository has three ready-made scenarios for the metadata of the [first layer](project-tags-in-embeddings-procedure), in [`fixtures/scenarios/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/scenarios):

| Scenario | Before the text | After the text | Needs |
| --- | --- | --- | --- |
| `title.yaml` | `title: $.document.title` | none | nothing |
| `breadcrumbs.yaml` | `breadcrumbs: $.breadcrumbs` | `notes: $.notes` | `duckdb-vectors annotate` |
| `path.yaml` | `path: $.document.path` | none | nothing |

All three set `bm25: true`. For example, `breadcrumbs.yaml` reads:

```yaml
version: 1
prefix:
  fields:
    - "breadcrumbs: $.breadcrumbs"
suffix:
  fields:
    - "notes: $.notes"
bm25: true
```

Copy them into the folder of the knowledge base, and add the keys that your main manifest sets, such as `pages`, `work` and `embeddings`, so that every scenario reads the same pages and questions. A key left out takes its default, not the value of the main manifest. To measure a context written by a model, which the [generation procedure](generate-contextual-tags-procedure) produces, write `context.yaml` the same way, with `prefix.fields: ["context: $.retrieval.context"]`. Then run each scenario, and compare two result files:

```shell
$ duckdb-vectors --manifest title.yaml evaluate-retrieval --split dev
$ duckdb-vectors --manifest breadcrumbs.yaml evaluate-retrieval --split dev
$ duckdb-vectors --manifest path.yaml evaluate-retrieval --split dev
$ duckdb-vectors compare-results .duckdb-vectors/results/*-title-*-dev.json \
    .duckdb-vectors/results/*-breadcrumbs-*-dev.json
```

The result file is named after the stem of the manifest, so the runs do not overwrite each other. The same flags as `index`, `--prefix-field`, `--suffix-field` and `--bm25`, override a scenario for one run, and its name then gains `+flags`. `--index-dir` keeps one index per projection, so the baseline is embedded once for every scenario.

Results go to `results/` in the work folder. Iterate on dev. When the choice is made, run `--split test` once and report that. Then copy the projection of the scenario into the main manifest and index, as in the [projection procedure](project-tags-in-embeddings-procedure#step-1-declare-the-tags). To look at the tags that you kept, use the [inspection procedure](inspect-knowledge-base-procedure).
To compare two chunkings, such as two values of `chunking.max_depth`, keep the questions in `.questions-and-answers.yaml` at the root of the pages. Its evidence is quoted, so each chunking scores the same file, with no new pooling or judging; give each chunking its own manifest and run `evaluate-retrieval` under both. Questions that a chunking cannot match are reported as unreachable and left out, and `compare-results` pairs the two runs on the questions they share.

Questions judged by chunk id, in a work folder or a reference set of version 1, are converted once by a script of the repository, with no model:

```shell
$ python -m scripts.convert_questions_and_answers --manifest .duckdb-vectors.yaml \
    --from reference-set.yaml
$ duckdb-vectors check-questions-and-answers
```

Without a quoted file, give each chunking its own manifest and work folder. Build, split and judge the questions with the first, then copy them into the second, pool and judge them again, since chunk ids change with the chunking:

```shell
$ duckdb-vectors --manifest deep.yaml import-questions --from questions/shallow
$ duckdb-vectors --manifest deep.yaml pool-passages
$ duckdb-vectors --manifest deep.yaml judge-passages
$ duckdb-vectors compare-results questions/shallow/results/dev.json questions/deep/results/dev.json
```

`import-questions --from` copies the questions, the frozen split and the cached answers of the judge, so a passage that both chunkings share is judged once. `compare-results` pairs the two result files on the questions they share, per mode, k and stratum.

A gain counts when its interval excludes zero. If you test several scenarios at once, then correct for the number of tests. `evaluate-campaign` does it for you: it scores a folder of scenario manifests against the main manifest, on a reference set exported with `export-reference-set`, builds the baseline once and applies one Holm correction across the scenarios:

```shell
$ duckdb-vectors export-reference-set reference-set.yaml --licence CC-BY-4.0
$ duckdb-vectors evaluate-campaign --reference-set reference-set.yaml \
    --scenarios scenarios/ --split dev
```

The repository ships nine scenarios for the annotation family in `fixtures/scenarios/`, and the [evaluation standard](evaluation-workbook#how-does-a-campaign-run) explains the campaign, its report and the decision rule. When the knowledge base is in a git work tree, the results record its git state.
## How many questions are needed?
There is no magic number, and the width of the interval is what to read. In our runs the test splits had 110 to 374 questions in the contextual stratum. With 110 and 162 questions, the intervals were too wide for most gains to count after the correction, even when every estimate was positive. With 180 and 374 questions, gains of 0.03 to 0.15 counted.
As a rule of thumb, which is our judgement and not a measured threshold, start with 150 contextual questions, and add more if the interval of the gain that you care about still spans zero. A small gain needs more questions than a large one. If you cannot afford them, then say so in your report and treat the result as a hint. The measures and costs that we observed are in the [performance workbook](tagged-retrieval-background-workbook#what-does-curation-cost).
## Next steps
- [Evaluation standard](evaluation-workbook): the method behind these steps, the reference set and the decision rule.
- [Generate contextual tags](generate-contextual-tags-procedure): the third layer, which `evaluate-retrieval` measures.
- [Project tags in embeddings](project-tags-in-embeddings-procedure): the first layer.
- [Reproduce the tagged benchmark](reproduce-tagged-retrieval-procedure): the same measure on public corpora.
- [Performance workbook](performance-workbook): the measured gains and costs.
- [Issue #65](https://github.com/bernard357/duckdb-vectors/issues/65): the method and its pre-registration.
