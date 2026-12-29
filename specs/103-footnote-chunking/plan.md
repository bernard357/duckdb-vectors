# Implementation Plan: Footnote chunking

**Branch**: `103-footnote-chunking` (no branch: built on `main`) | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/103-footnote-chunking/spec.md`

**Note**: This plan is a backfill. #103 was specified, drafted into feature files, scaffolded and built before any plan existed, in commits `d251102`, `c2e1f4e`, `b82c478`, `34bccbb`, `bee5fd3`, `7e4f021` and `d1a4530`. It records the design as built, so that the trail of the first feature run through the loop is complete.

## Summary

The Markdown chunker can attach the text of each called GFM footnote to every chunk that calls it, as a `Notes:` trailer, instead of indexing the definition apart from its call. A `chunking` section of the `.duckdb-vectors.yaml` manifest sets the option once, and every command that cuts pages reads it. Three evaluation commands measure the option: footnote questions, a copy of questions and split between work folders, and a paired comparison of two result files. The measure on *Homo sapiens var. hortus* made `attach` the default.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: `markdown` (existing), Pydantic v2, Typer; no new runtime dependency. `pytest-agent-bdd` joins the `dev` extra for spec coverage.

**Storage**: the DuckDB index file, unchanged; work folders of `evaluate-retrieval` (JSON files) for questions, grades and the judge cache

**Testing**: pytest with the `hashing` embedder and the fake model; feature files in `features/` bound in `tests/test_features_footnote_chunking.py`

**Target Platform**: any platform that runs the package; the CLI and the Python API

**Project Type**: library with a CLI

**Performance Goals**: chunking stays linear in the size of a page; footnote extraction is one pass over the raw lines

**Constraints**: `footnotes: keep` gives chunks byte-identical to the chunks before the feature (FR-006); the contextual header prompt stays unchanged

**Scale/Scope**: measured on a 268,000-word book with 665 footnotes, cut into 23 chapter pages

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Verdict | Evidence |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Footnotes are parsed with the stdlib `re` module; no runtime dependency added. `pytest-agent-bdd` is a dev dependency only. |
| II. Retrieval quality is a measured ladder | Pass | The option became the default only after the measure recorded in `specs/103-footnote-chunking/footnotes-results-workbook.md`. The setting lives once, in the manifest `chunking` section. |
| III. House code conventions | Pass | `Footnotes` and `ChunkingConfig` are Pydantic models; new code sits in the flat `src/duckdb_vectors/chunkers/` package. |
| IV. Verification gate | Pass | `make lint` and `make test` green at each commit; the end-to-end check is the measure itself. |
| V. Tag-driven releases with a trace | Pass | `CHANGES.md` entries under `## Unreleased`; no `wip` mark left. |
| VI. Documentation discipline | Pass | `chunkers-reference`, `manifest-reference`, `cli-reference`, `evaluate-retrieval-procedure` and the new `footnotes-results-workbook` page, with its sidebar entry. |

Re-check after design: no violation, so Complexity Tracking stays empty.

## Project Structure

### Documentation (this feature)

```text
specs/103-footnote-chunking/
├── spec.md              # /speckit.specify output
├── plan.md              # This file
├── research.md          # Decisions, with options and rationale
├── data-model.md        # Footnotes, ChunkingConfig, footnote items
├── quickstart.md        # Validation scenarios
├── contracts/
│   ├── manifest.md      # The chunking section
│   └── cli.md           # The new options and commands
└── tasks.md             # /speckit.tasks output
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── chunkers/
│   ├── footnotes.py         # new: extract_footnotes, notes_trailer
│   ├── markdown.py          # footnotes, note_words, max_depth options
│   └── registry.py          # variant specs such as markdown:footnotes=attach
├── manifest.py              # ChunkingConfig, the chunking section
├── cli/
│   ├── _common.py           # chunking_of(ctx)
│   ├── knowledge.py         # index cuts with the manifest chunking
│   ├── annotate.py          # annotate cuts with the manifest chunking
│   ├── questions.py         # --footnote, import-questions --from
│   └── evaluate.py          # compare-results
├── annotation/annotate.py   # contexts follow the chunking options
├── evaluation/
│   ├── validation.py        # footnote items, import_set, copy_cache
│   └── evaluate.py          # compare_results, paired bootstrap, sign flip
└── generation/prompts/query-footnote.v1.md

features/                    # three feature files, one per user story
fixtures/markdown/footnotes.md
scripts/benchmark_footnotes_corpus.py, scripts/make_footnotes_fixture.py
tests/test_features_footnote_chunking.py and the module tests of each file above
```

**Structure Decision**: The single-project layout of the repository, kept. Footnote parsing is a module of its own beside the Markdown chunker, so that the evaluation code reuses `extract_footnotes` without importing the chunker.

## Drift from the spec

- `max_depth` joined the `chunking` section in `b82c478`, to cut the measured book at level-5 headings; FR-007 names only `footnotes` and `note_words`.
- `import-questions --from` also copies the judge cache (`bee5fd3`), so that passages shared by two chunkings are judged once; FR-010 does not say so.

Both were fixed in the spec, not in the code, by tasks T029 to T031 of `tasks.md`, which also added a scenario for each.

## Complexity Tracking

No violation to justify.
