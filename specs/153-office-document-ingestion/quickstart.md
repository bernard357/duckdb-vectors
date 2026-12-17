# Quickstart: validating office document ingestion

Runnable checks that prove #153 works end to end. Interface details live in
[contracts/office-chunker.md](contracts/office-chunker.md); the in-memory shape
is in [data-model.md](data-model.md).

## Prerequisites

- The repository environment: `make setup` (the office readers are part of the
  `dev` extra, so the tests run in the standard gate).
- A user install would instead be `pip install "duckdb-vectors[office]"`.

## 1. Static gate

```shell
$ make lint
$ UV_NO_SYNC=1 uv run pytest tests/test_duckdb_vectors_chunkers_office.py
$ make test
```

Expected: ruff, mypy and the markdown checks pass; every office test passes;
the full suite stays green with no `wip` mark left.

## 2. Index the fixture folder

```shell
$ UV_NO_SYNC=1 uv run duckdb-vectors index fixtures/office \
    --database tmp/office.duckdb --recursive
$ UV_NO_SYNC=1 uv run duckdb-vectors status --database tmp/office.duckdb
```

Expected: the report counts six documents (one per format), and the status
shows the six sources.

## 3. Search a phrase only the spreadsheet holds

```shell
$ UV_NO_SYNC=1 uv run duckdb-vectors search "gross margin" \
    --database tmp/office.duckdb --output json
```

Expected: the top results come from `sample.xlsx`, and their metadata carries
`section_path` with the sheet name. Repeat with a phrase only in the deck and
check that the slide number and title are in the section path.

## 4. Frugality check

In an environment without the office readers:

```shell
$ UV_NO_SYNC=1 uv run python -c \
  "from duckdb_vectors.chunkers.registry import resolve_chunker; \
   print(resolve_chunker('composite').handles(__import__('pathlib').Path('fixtures/office/sample.docx')))"
```

Expected: `False` (the file is ignored). Then:

```shell
$ UV_NO_SYNC=1 uv run python -c \
  "from pathlib import Path; from duckdb_vectors.chunkers.registry import resolve_chunker; \
   list(resolve_chunker('office').chunk_file(Path('fixtures/office/sample.docx')))"
```

Expected: an `ImportError` naming `pip install "duckdb-vectors[office]"`.

## 5. Robustness

Index a folder containing a truncated copy of one fixture (for example
`head -c 1000 fixtures/office/sample.pptx > tmp/broken.pptx`).

Expected: the run completes, the broken file is reported as unreadable, the
other files are indexed.

## 6. Documentation

```shell
$ make build-documentation
```

Expected: the docs build includes the new office section of the chunkers
reference and the updated guide.
