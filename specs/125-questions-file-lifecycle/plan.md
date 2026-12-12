# Implementation Plan: Questions File Lifecycle

**Branch**: `125-questions-file-lifecycle` (spec folder only; work stays on `main`) | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/125-questions-file-lifecycle/spec.md`

## Summary

`.questions-and-answers.yaml` becomes a multi-document YAML stream: one question record per document, no metadata envelope. The `ReferenceSet` model shrinks to the question list plus a `hash` per record, and version 1 (chunk-id evidence) is dropped with the commands that produce or consume it. Four commands drive the file: `generate-questions` appends records from the knowledge base, `review-questions` fills missing evidence, agent grades, ids and splits and regenerates evidence when a record's hash no longer matches, `hash-questions` re-blesses cosmetic edits, and `lint-questions` validates the result. Existing single-document files under `~/Public` are migrated once by a script before the legacy reader is deleted.

## Technical Context

**Language/Version**: Python 3.12+

**Primary Dependencies**: pydantic v2, PyYAML, typer, duckdb; no new runtime dependency

**Storage**: `.questions-and-answers.yaml` flat file; DuckDB index for retrieval

**Testing**: pytest, pytest-bdd, moto, hypothesis, with the `hashing` embedder

**Target Platform**: macOS, Linux and Windows CLI

**Project Type**: library with a CLI

**Performance Goals**: lint and review of a ~600-question file in seconds; page-optional quote resolution scans the normalized page bodies once per run

**Constraints**: stdlib and existing dependencies first; Pydantic v2 models; `X | None`; 88-character lines; ruff and mypy clean; no soft newlines in generated YAML

**Scale/Scope**: two live knowledge bases (617 and 528 questions), one 14-question fixture, about ten modules touched across `evaluation/`, `cli/`, `scripts/`, `tests/`, `features/` and `documentation/`

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Result |
| --- | --- | --- |
| I. Frugal and embeddable | No new runtime dependency; the writer is built on PyYAML already in use | pass |
| II. Retrieval quality is a measured ladder | The change keeps `evaluate-retrieval` and the quoted evidence that scores any chunking | pass |
| III. House code conventions | Pydantic v2, `X \| None`, 88-character lines, ruff and mypy | pass |
| IV. The verification gate is non-negotiable | `make lint`, `make test`, an end-to-end run and `make build-documentation` are in the Definition of done | pass |
| V. Tag-driven releases with a trace | No version string; no `CHANGES.md` edit during the work | pass |
| VI. Documentation discipline | Flat documentation pages updated with their sidebar entries | pass |

No violation to justify; Complexity Tracking stays empty.

## Project Structure

### Documentation (this feature)

```text
specs/125-questions-file-lifecycle/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── questions-file-format.md
│   └── cli.md
└── tasks.md             # Phase 2 output (/speckit.tasks)
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── evaluation/
│   ├── reference.py     # minimal models, multi-document loader and writer, hash, digest
│   ├── quotes.py        # page-optional resolution, stale check
│   ├── evaluate.py      # corpus from the folder, grading policy, skos item stratum
│   └── campaign.py      # corpus, grading policy, removed licence/provenance
└── cli/
    ├── questions.py     # generate-questions, review-questions, hash-questions
    ├── campaign.py      # lint-questions, evaluate-campaign
    └── evaluate.py      # evaluate-retrieval, --file plumbing

scripts/
└── migrate_questions_and_answers.py

fixtures/
├── tagged/.questions-and-answers.yaml
└── evaluation/reference-set.template.yaml

features/
├── edited-pages-show-up-as-stale-questions.feature
├── existing-judged-questions-become-quotes.feature
└── verified-questions-travel-with-the-corpus.feature

tests/
├── test_duckdb_vectors_evaluation_reference.py
├── test_duckdb_vectors_evaluation_evaluate.py
├── test_duckdb_vectors_cli_reference.py
├── test_duckdb_vectors_cli_campaign.py
├── test_features_questions_and_answers.py
└── test_scripts_migrate_questions_and_answers.py

documentation/
├── evaluation-workbook.md
├── cli-reference.md
└── evaluate-retrieval-procedure.md
```

**Structure Decision**: keep the existing `src/duckdb_vectors/` layout. The change concentrates in `evaluation/reference.py` and `evaluation/quotes.py`, with small edits in the two evaluation drivers and the CLI modules. The migration is a one-off script in `scripts/`, not a permanent command.
