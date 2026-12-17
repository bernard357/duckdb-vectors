# Quickstart: validating office document ingestion

Runnable checks that prove #153 works end to end. Interface details live in
[contracts/office-chunker.md](contracts/office-chunker.md); the in-memory shape
is in [data-model.md](data-model.md).

## Prerequisites

- The repository environment: `make setup` (the office readers are core
  dependencies, so the tests run in the standard gate).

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

## 4. Broken reader environment

Simulate a reader that cannot be imported:

```shell
$ UV_NO_SYNC=1 uv run python - <<'EOF'
from pathlib import Path
from unittest.mock import patch
from duckdb_vectors.chunkers.registry import resolve_chunker

with patch("duckdb_vectors.chunkers.office._readers_installed", return_value=False):
    print(resolve_chunker("composite").handles(Path("fixtures/office/sample.docx")))
    try:
        list(resolve_chunker("office").chunk_file(Path("fixtures/office/sample.docx")))
    except ImportError as error:
        print(error)
EOF
```

Expected: `False` (the file is ignored by the composite), then an
`ImportError` naming `pip install duckdb-vectors`.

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
