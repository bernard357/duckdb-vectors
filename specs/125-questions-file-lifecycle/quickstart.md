# Quickstart: validating the questions file lifecycle

Prerequisites: a checkout of `duckdb-vectors`, `uv`, and the `hashing` embedder for every command that does not call a model.

## 1. The file contract

```shell
$ uv run pytest tests/test_duckdb_vectors_evaluation_reference.py
$ UV_NO_SYNC=1 uv run duckdb-vectors lint-questions --file fixtures/tagged/.questions-and-answers.yaml
14 questions, 0 stale, 0 stale hashes, 0 problems in fixtures/tagged/.questions-and-answers.yaml
```

Expected: the fixture is a multi-document stream, every question has an id, a split and a matching hash, and lint exits 0.

## 2. Hash is cosmetic-safe

```shell
$ cp fixtures/tagged/.questions-and-answers.yaml tmp/qa-copy.yaml
# fix a typo in one question text
$ UV_NO_SYNC=1 uv run duckdb-vectors hash-questions --file tmp/qa-copy.yaml
$ UV_NO_SYNC=1 uv run duckdb-vectors hash-questions --file tmp/qa-copy.yaml --check
$ echo $?
0
```

Expected: the evidence and grades are unchanged; only the `hash:` line moved.

## 3. Review follows the question

```shell
$ cp -r fixtures/tagged tmp/kb
$ printf 'version: 1\nembeddings: local:hashing\n' > tmp/kb/.duckdb-vectors.yaml
$ cp tmp/kb/.questions-and-answers.yaml tmp/qa-copy.yaml
# change the meaning of one question in tmp/qa-copy.yaml
$ UV_NO_SYNC=1 uv run duckdb-vectors --manifest tmp/kb/.duckdb-vectors.yaml review-questions --file tmp/qa-copy.yaml --model fake
$ UV_NO_SYNC=1 uv run duckdb-vectors lint-questions --file tmp/qa-copy.yaml
$ cp tmp/qa-copy.yaml tmp/qa-before.yaml
$ UV_NO_SYNC=1 uv run duckdb-vectors --manifest tmp/kb/.duckdb-vectors.yaml review-questions --file tmp/qa-copy.yaml --model fake
$ cmp tmp/qa-copy.yaml tmp/qa-before.yaml
```

Expected: the edited record has new evidence and a matching hash; the other records are byte-identical; a second review changes no byte.

## 4. Hybrid grading

```shell
$ UV_NO_SYNC=1 uv run duckdb-vectors --manifest tmp/kb/.duckdb-vectors.yaml evaluate-retrieval --grades human
$ UV_NO_SYNC=1 uv run duckdb-vectors --manifest tmp/kb/.duckdb-vectors.yaml evaluate-retrieval --grades agent
```

Expected: both runs score the same questions with the same splits, and each report records the channel in `questions_from.grades`.

## 5. Migration of a live file

```shell
$ UV_NO_SYNC=1 uv run python -m scripts.migrate_questions_and_answers --file ~/Public/engineering-brain/documentation/.questions-and-answers.yaml
$ UV_NO_SYNC=1 uv run duckdb-vectors lint-questions --file ~/Public/engineering-brain/documentation/.questions-and-answers.yaml
$ grep -c '^id:' ~/Public/engineering-brain/documentation/.questions-and-answers.yaml
615
```

Expected: no envelope keys (`version`, `corpus`, `licence`, `provenance`, `strata`), a hash on each document, 615 live questions plus 2 commented out. Lint checks the quotes against the folder of the file, so it reports the drift of the pages: 305 stale questions at migration time. HSVH-3.0.2 gives 511 live plus 17 set aside and no stale question. Back the files up first; the migration is one-way.

## 6. One file, two chunkings

```shell
$ UV_NO_SYNC=1 uv run duckdb-vectors --manifest tmp/depth-3.yaml evaluate-retrieval --file fixtures/tagged/.questions-and-answers.yaml --results tmp/a.json
$ UV_NO_SYNC=1 uv run duckdb-vectors --manifest tmp/depth-1.yaml evaluate-retrieval --file fixtures/tagged/.questions-and-answers.yaml --results tmp/b.json
$ UV_NO_SYNC=1 uv run duckdb-vectors compare-results tmp/a.json tmp/b.json
```

Expected: the two manifests differ only by `chunking.max_depth`; the same questions are scored under both, questions whose quote cannot be matched are reported unreachable and left out, and the comparison pairs them on the shared ids.
