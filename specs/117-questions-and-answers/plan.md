# Implementation Plan: Questions and answers that travel with the pages

**Branch**: `117-questions-and-answers` (spec folder only; work stays on `main`) | **Date**: 2026-12-08 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/117-questions-and-answers/spec.md`

## Summary

Each knowledge base keeps its verified questions in `.questions-and-answers.yaml` at the root of its pages: version 2 of the reference set of #110, where evidence is a page, a quote and a grade instead of a chunk id. Before scoring, every golden quote is resolved into the group of chunks of the current chunking that match it, and the existing metrics score those groups as they already score `alternatives` ([R1](research.md#r1-how-quotes-reach-the-scoring-code)). Questions whose quotes left their page are stale; questions whose quote no chunk can match are unreachable; both are listed and left out. A one-off script, `scripts/convert_questions_and_answers.py`, converts version 1 sets and work folders without a model; a new command, `check-questions-and-answers`, reports stale questions; `evaluate-retrieval` and `evaluate-campaign` read the file by default when `--reference-set` is not given.

## Technical Context

**Language/Version**: Python 3.12, as the package

**Primary Dependencies**: existing only: Pydantic v2, PyYAML, Typer; no new runtime dependency

**Storage**: one YAML file per knowledge base; result JSON files in the work folder, as today

**Testing**: pytest with the `hashing` embedder; pytest-agent-bdd feature files in `features/`

**Target Platform**: the `duckdb-vectors` CLI and Python API, macOS and Linux

**Project Type**: library with a CLI

**Performance Goals**: resolving quotes adds well under a second for 600 questions over 5,000 chunks: each quote is tested only against the chunks of its page

**Constraints**: no model call in conversion or evaluation; deterministic output; version 1 digests unchanged

**Scale/Scope**: 528 HSVH questions, 617 engineering-brain questions; other data sets out of scope

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
| --- | --- | --- |
| I. Frugal and embeddable | No new dependency; no model at evaluation time | Pass |
| II. Retrieval quality is a measured ladder | Strengthens layer 2, "measure on the project's own queries"; the file sits next to `.topics.yaml` at the root of the pages; settings stay in the manifest | Pass |
| III. House code conventions | Pydantic models, flat `src/duckdb_vectors/` layout, a new `evaluation/quotes.py` module beside its peers | Pass |
| IV. Verification gate | `make lint`, `make test`, end-to-end on the fixture and on HSVH ([quickstart](quickstart.md)) | Pass |
| V. Tag-driven releases | `CHANGES.md` under `## Unreleased`; tests enter with `wip` | Pass |
| VI. Documentation discipline | Updates to flat pages: evaluation workbook, evaluation procedure, CLI reference; `make build-documentation` | Pass |

Re-check after Phase 1: pass. The design adds two commands and one module, touches no schema, chunker or embedder registry, and keeps the DuckDB layout.

## Project Structure

### Documentation (this feature)

```text
specs/117-questions-and-answers/
├── spec.md
├── plan.md                 # this file
├── research.md             # R1 to R8
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── questions-and-answers-format.md
│   └── cli.md
├── checklists/requirements.md
└── tasks.md                # /speckit.tasks
```

### Source code (repository root)

```text
src/duckdb_vectors/
├── evaluation/
│   ├── reference.py        # version 2 Evidence, digest, checks, dump with header
│   ├── quotes.py           # new: normalize, match, resolve, stale
│   ├── evaluate.py         # questions source order, chunks passed in, excluded in results
│   └── campaign.py         # optional reference set, excluded in campaign.json
└── cli/
    ├── campaign.py         # check-questions-and-answers, optional --reference-set
    └── evaluate.py         # --reference-set, default file, fallback

scripts/
└── convert_questions_and_answers.py              # one-off: chunk ids to quotes

tests/
├── test_duckdb_vectors_evaluation_quotes.py      # new
├── test_duckdb_vectors_evaluation_reference.py
├── test_duckdb_vectors_evaluation_evaluate.py
├── test_duckdb_vectors_cli_reference.py
├── test_duckdb_vectors_cli_campaign.py
├── test_scripts_convert_questions_and_answers.py # new
└── test_features_questions_and_answers.py        # new, scaffolded by agent-bdd

features/questions-and-answers-*.feature          # drafted by agent-bdd, one per story

fixtures/
├── tagged/.questions-and-answers.yaml            # version 2 of the 14-question set
└── evaluation/reference-set.template.yaml        # documents version 2

documentation/
├── evaluation-workbook.md                        # what a reference set is, version 2
├── evaluate-retrieval-procedure.md               # where the questions live, stale and unreachable
└── cli-reference.md                              # two new commands, changed options
```

Outside the repository, produced by the commands: `~/Public/pot42/fixtures/knowledge/HSVH-3.0.2/.questions-and-answers.yaml` and `~/Public/engineering-brain/documentation/.questions-and-answers.yaml`.

**Structure Decision**: the existing flat layout. Quote matching gets its own module, used by evaluation and by the check; choosing a quote from a chunk is needed only for the migration, so it stays in the script. Everything else extends the modules of #110.

## Design notes

- **Order of work**: `quotes.py` and the version 2 model first (stories 1 and 3 depend on them), then evaluation wiring and the check command, then the conversion script, then the two real stores.
- **Fixture caution**: the two refund-policy pages of `fixtures/tagged/` have the same text; matching is limited to the evidence page ([R3](research.md#r3-normalization-and-the-matching-rule)), which this fixture tests directly.
- **Comparing chunkings**: `compare-results` already pairs two result files on their shared items, so unreachable questions drop out of a comparison by themselves.
- **Not in scope**: writing quotes straight from `judge-passages`; PDF pages, whose body is not Markdown, are refused by `check-questions-and-answers` with a message.

## Complexity Tracking

No violation to justify.
