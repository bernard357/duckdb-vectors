# Quickstart: validate footnote chunking

Runs on the repository fixtures, with the `hashing` embedder and the fake model: no network, no model download.

## The acceptance scenarios

```shell
.venv/bin/pytest tests/test_features_footnote_chunking.py -q
```

Expected: every scenario of the three feature files in `features/` passes.

## Requirement coverage

```shell
.venv/bin/python -m pytest_agent_bdd.spec_coverage specs/103-footnote-chunking/spec.md features/
```

Expected: `covered: 11`, `uncovered: 0`, `orphan tags: 0`, exit code 0.

## A note travels with its call

1. Copy `fixtures/markdown/footnotes.md` into an empty folder.
2. Index the folder with the default manifest, which attaches footnotes.
3. Search for the distinctive token of a note, such as `notealpha`.

Expected: the first result is the chunk that calls `[^shared]`, ending with a `Notes:` trailer (SC-001). With `chunking.footnotes: keep` and a rebuilt index, no chunk has a trailer.

## The measure

The 2x2 measure on *Homo sapiens var. hortus* stays outside the repository, since the book is licensed CC BY-NC-SA 4.0. Its procedure and results are in `specs/103-footnote-chunking/footnotes-results-workbook.md` (SC-002).
