# Implementation Plan: Section attributes

**Branch**: `108-section-attributes` (no branch: built on `main`) | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/108-section-attributes/spec.md`

## Summary

`annotate` derives two attributes for each section of a Markdown page, without a model: `breadcrumbs`, the heading titles from the top, and `notes`, the footnotes that the section calls. It writes them to the sidematter. The chunker stops moving footnotes and appending a `Notes:` trailer. The projection of metadata into the embedded text becomes two ordered lists, `prefix.fields` and `suffix.fields`, plus a `bm25` switch. They replace `tags.fields` and `tags.bm25`, with no alias. `evaluate-retrieval` scores one scenario, the projection of a manifest, against a baseline that projects nothing.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: DuckDB (markdown and JSON extensions), Pydantic v2, Typer; no new runtime dependency

**Storage**: the DuckDB index file, unchanged schema; the `tags` column holds both blocks; sidematter YAML files next to the pages

**Testing**: pytest with the `hashing` embedder and the fake model; feature files in `features/`, bound in `tests/test_features_section_attributes.py` and `tests/test_features_footnote_chunking.py`

**Target Platform**: any platform that runs the package; the CLI and the Python API

**Project Type**: library with a CLI

**Performance Goals**: deriving attributes is one chunker pass per page, with no model call, so it runs on every `annotate`

**Constraints**: the stored chunk text stays raw; an index with no declared field keeps its etags; the manifest schema version stays 1

**Scale/Scope**: every Markdown page of a knowledge base; the four benchmark corpora and the footnoted book

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Verdict | Evidence |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Attributes come from the chunker and the stdlib `re` footnote parser; no runtime dependency added. |
| II. Retrieval quality is a measured ladder | Pass | Nothing is projected by default. A scenario manifest measures any projection against the baseline before it is adopted. |
| III. House code conventions | Pass | `Section`, `FieldsConfig` and `Scenario` are Pydantic models; `X \| None` everywhere; new code in `src/duckdb_vectors/annotation/sections.py`. |
| IV. Verification gate | Pass | `make lint` and `make test`; the end-to-end check annotates, indexes and searches the fixture page. |
| V. Tag-driven releases with a trace | Pass | `CHANGES.md` records the breaking change and the reindex under `## Unreleased`. |
| VI. Documentation discipline | Pass | Manifest, configuration, tags, chunkers and CLI references, the procedures, and a historical note on the results workbooks. |

Re-check after design: no violation, so Complexity Tracking stays empty.

## Decisions

- **Where attributes live.** Options: in the chunker, at index time, or in the sidematter, at annotate time. Chosen: the sidematter, so that a person can read and override them, and so that `index` stays a pure projection of metadata. The front matter wins over a derived value, which `annotate` then does not write.
- **One boundary function.** `MarkdownChunker.outline()` returns the sections with their breadcrumbs, and `sections()` and `annotate` both read it, so the attributes always match the chunks for the same `max_depth`.
- **Placement.** Options: one list with a placement per field, or two lists. Chosen: two lists, `prefix.fields` and `suffix.fields`, because each reads as the text it builds and resolves through flag, environment and manifest like any other setting.
- **No alias.** The old names fail with a message that names the replacement, rather than mapping silently to `prefix.fields`, because `tags.fields` users must also decide where notes go.
- **Scenario as manifest.** Options: keep tag sets on the command line, or reuse the manifest. Chosen: the manifest given with `--manifest`, with the same flags as `index`, so that a measured scenario is the configuration that ships.

## Project Structure

### Documentation (this feature)

```text
specs/108-section-attributes/
├── spec.md              # /speckit.specify output
├── plan.md              # This file
├── tasks.md             # /speckit.tasks output
└── checklists/
    └── requirements.md  # Spec quality checklist
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── annotation/
│   ├── sections.py      # new: derive, merge, write and check breadcrumbs and notes
│   └── annotate.py      # refresh attributes on every run and on --from-pack
├── chunkers/
│   ├── markdown.py      # outline(), Section; footnotes and note_words removed
│   └── registry.py
├── cli/
│   ├── _common.py       # --prefix-field, --suffix-field, --bm25
│   ├── annotate.py      # --check covers attributes
│   ├── evaluate.py      # scenario options and name
│   ├── knowledge.py
│   ├── manage.py        # init writes prefix and suffix blocks
│   └── questions.py
├── evaluation/
│   ├── evaluate.py      # Scenario, baseline and scenario conditions
│   ├── support.py
│   └── validation.py
├── config.py            # prefix_fields, suffix_fields, bm25
├── manifest.py          # FieldsConfig, REMOVED_KEYS
├── store.py             # tag_blocks, placed projection
├── tag_stats.py
└── tagging.py           # project_placed, render_block, projected_text

features/                # four new feature files, two rewritten
tests/                   # test_duckdb_vectors_annotation_sections.py, test_features_section_attributes.py
fixtures/markdown/breadcrumbs-notes.md
```

**Structure Decision**: keep the flat `src/duckdb_vectors/` layout; the only new module is `annotation/sections.py`.
