# Implementation Plan: The cycle of managed documentation

**Branch**: `main` (no branch for features) | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

## Summary

Add the links between the existing commands: `status` follows the six stages and reports the files that changed, `gaps` lists what is missing, `assign-labels` gives labels from the command line, the proposals of vocabulary show the clusters, exploration gives a profile of the corpus, and transcoded pages know their original.

## Technical Context

**Language**: Python 3.12+. **Dependencies**: none is added. **Storage**: one more key in the table `index_state`, so `SCHEMA_VERSION` does not change. **Testing**: pytest, with the `hashing` embedder. **Performance**: `status` in less than 5 seconds for 5,000 documents.

## Constitution Check

| Principle | Result |
| --- | --- |
| Frugal and embeddable | Pass: standard library, no new dependency |
| Measured ladder | Pass: the gaps come from the evaluation on the questions of the project |
| House conventions | Pass: Pydantic models, flat layout |
| Verification gate | Tests first, `make lint` and `make test`. Search, filters and reads do not change, so the conformance set and `typescript/` do not either |
| Documentation | The references and procedures change with the code |

## Structure

```text
src/duckdb_vectors/
├── freshness.py          new: the record of files, and what changed since
├── cycle.py              new: from facts to six stages and the next command
├── gaps.py               new: the list of gaps
├── corpus_profile.py     new: formats, sizes, copies, pages with no heading
├── indexer.py            saves the record
├── chunkers/filesystem.py  hashes each file in the worker that reads it
├── annotation/assessment.py  clusters as evidence
├── annotation/record.py  new: what the last annotate covered
├── mcp_server.py         profile in describe_database, prompt
└── cli/
    ├── knowledge.py      explore --profile
    ├── status.py         new: status, moved out of knowledge.py
    ├── assess.py         clusters in the reports
    ├── gaps.py           new: gaps
    └── labels.py         new: assign-labels
skills/transcode-to-markdown/scripts/transcode.py  new
fixtures/cycle/           new: the corpus with known defects
```
