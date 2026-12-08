# Quickstart: validate questions and answers that travel with the pages

Run from the repository root. Commands and options are in the [CLI contract](contracts/cli.md); fields are in the [data model](data-model.md).

## 1. Fixture round trip (stories 1 to 3)

```shell
$ cp -R fixtures/tagged tmp/qa
$ (cd tmp/qa && duckdb-vectors init)   # if the copy has no manifest
$ .venv/bin/python -m scripts.convert_questions_and_answers \
    --manifest tmp/qa/.duckdb-vectors.yaml \
    --from fixtures/evaluation/tagged/reference-set.yaml
$ cd tmp/qa
$ duckdb-vectors check-questions-and-answers   # expect exit 0, no stale question
$ duckdb-vectors evaluate-retrieval --split all
```

Expected: `.questions-and-answers.yaml` at the root of `tmp/qa`, 14 questions, a `questions_from` with version 2 in the result, and empty `excluded` lists. Running the script again without `--force` exits 1 and leaves the file unchanged.

Edit one quoted sentence in a page, then run `check-questions-and-answers` again: expect exit 1, naming the questions that quote it. `evaluate-retrieval` then lists them under `excluded.stale`.

Run `evaluate-retrieval` again under a second manifest with another `chunking`, and compare the two result files with `compare-results`: both name the same file digest.

## 2. HSVH-3.0.2 (story 4)

```shell
$ cd ~/Public/pot42/fixtures/knowledge/HSVH-3.0.2
$ (cd ~/Public/duckdb-vectors && .venv/bin/python -m scripts.convert_questions_and_answers \
    --manifest ~/Public/pot42/fixtures/knowledge/HSVH-3.0.2/.duckdb-vectors.yaml \
    --from ~/Public/pot42/fixtures/questions/HSVH-3.0.2/reference-set.yaml --dry-run)
$ # same command without --dry-run, then:
$ duckdb-vectors check-questions-and-answers
```

Expected: 528 questions written, no stale question, and the number of fallback quotes printed for review. The manifest must have the chunking that the reference set was judged on (`footnotes: keep`); otherwise the dry run stops on the first chunk id it cannot resolve.

Then score the baseline under two chunkings, with one manifest each, and check that each Pass@20 falls within the interval of the earlier chunk-id result in `pot42/fixtures/questions/HSVH-3.0.2/<chunking>/results/`.

Measured on 2026-12-08, dev split, potion-multilingual-128M, `composite:max_depth=5`: the same 174 questions as `keep/results/dev.json`, Pass@20 0.678 vector and 0.946 hybrid from quotes, against 0.676 and 0.942 from chunk ids; paired differences +0.002 [0.000, +0.005] and +0.003 [0.000, +0.010]. The second chunking of that folder, `footnotes=attach`, is no longer a chunker option, so no second comparison was run.

## 3. engineering-brain (story 4)

```shell
$ cd ~/Public/duckdb-vectors
$ .venv/bin/python -m scripts.convert_questions_and_answers \
    --manifest tmp/kb/engineering-brain/chunking/baseline-none.yaml \
    --from tmp/kb/engineering-brain --licence <licence> \
    --to ~/Public/engineering-brain/documentation/.questions-and-answers.yaml
$ cd ~/Public/engineering-brain && duckdb-vectors check-questions-and-answers
```

Expected: 617 questions written; the check exits 1 and lists the stale questions, around 195 or more, since 37 source pages are gone and 34 changed. The licence is the user's choice for a private corpus.

Measured on 2026-12-09, licence "private, no reuse": 617 questions and 4,489 quotes written, 303 quotes kept by fallback; the check finds 305 of 615 valid questions stale, 170 of them on a page that is gone. The manifest of `chunking/` no longer loads, so the conversion used a manifest with the default chunking, which resolved every chunk id.

## 4. Gate

```shell
$ make lint
$ make test-wip
$ make build-documentation
```
