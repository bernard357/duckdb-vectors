# Implementation Plan: SKOS concepts in the knowledge base

**Branch**: `109-skos-concepts` (no branch: built on `main`) | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/109-skos-concepts/spec.md`

## Summary

A knowledge base gains a SKOS concept scheme, `skos.ttl`, with its policy, `skos.yaml`, both written by `init-skos` and pointed to by `skos.scheme` in the manifest. `annotate` matches the labels of the scheme in every Markdown section and PDF page and writes the concept identifiers to `skos.subject` in the sidematter. The chunkers union page and section subjects. `index` resolves them into a reserved `skos` mapping of each chunk (`labels`, `broader`, `narrower`, `related`) that `prefix.fields` and `suffix.fields` project like any other tag, and writes three graph tables that `graph` exports as Mermaid or Turtle.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: DuckDB, Pydantic v2, Typer, PyYAML; `rdflib>=7` behind a new optional extra `skos`

**Storage**: the DuckDB index file gains `concepts`, `concept_edges` and `chunk_subjects`; sidematter YAML files gain `skos.subject` under `sections` and `pages`

**Testing**: pytest with the `hashing` embedder and the fake model; feature files in `features/`, bound in `tests/test_features_skos_concepts.py`

**Target Platform**: any platform that runs the package; the CLI and the Python API

**Project Type**: library with a CLI

**Performance Goals**: label matching is one compiled regular expression per scheme, run once per section; graph tables are rewritten only when their content changes

**Constraints**: without a scheme, chunks, etags and the database are as before; the stored chunk text stays raw; an unchanged folder writes nothing on `index` and changes no file on `annotate`

**Scale/Scope**: schemes of a few hundred concepts; every Markdown page and PDF page of a knowledge base

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Verdict | Evidence |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | `rdflib` is optional, behind the `skos` extra, justified in `CHANGES.md`; the graph lives in the same DuckDB file. |
| II. Retrieval quality is a measured ladder | Pass | Nothing is projected by default; two scenario manifests measure labels and hierarchy against the baseline. |
| III. House code conventions | Pass | `Concept`, `Scheme`, `Policy` and `Finding` are Pydantic models; new code in `skos.py` and `annotation/skos.py`. |
| IV. Verification gate | Pass | `make lint` and `make test`; the end-to-end check runs `init-skos`, `annotate`, `index`, `search` and `graph` on the fixture. |
| V. Tag-driven releases with a trace | Pass | `CHANGES.md` records the feature and the extra under `## Unreleased`. |
| VI. Documentation discipline | Pass | Tags, manifest, configuration and CLI references, a new procedure with a sidebar entry, and the inspection procedure. |

Re-check after design: no violation, so Complexity Tracking stays empty.

## Decisions

- **Scheme loading.** `rdflib` parses the Turtle file once per command into a `Scheme`: concepts with their labels, `broader` and `narrower` made symmetric, `related` made symmetric, and the prefixes of the file. Everything downstream works on this model, not on the RDF graph.
- **Label choice.** The label of a concept in the policy language wins, then a label with no language, then the first label in sorted order.
- **Matching.** One regular expression per scheme: every non-shared label, escaped, spaces as `\s+`, longest first, bounded by non-word characters, case-insensitive. `finditer` yields non-overlapping matches, so the longest label wins where two start at the same place.
- **Union of subjects.** A small helper in `chunkers/sidematter.py` returns the page-level subjects followed by those of the entry; the Markdown and PDF chunkers set it on `skos.subject` after the entry is merged.
- **Resolution.** `index_folder` loads the scheme of `settings.skos_scheme` and fills the reserved `skos` mapping of every chunk before etags are computed, so labels reach the embedded text and the etag. `reserve` accepts list values.
- **Graph tables.** Rewritten in one transaction when the fingerprint of their rows differs from the one stored in `index_state`; dropped, with their fingerprint, when the scheme is unset.
- **Edges.** `concept_edges` stores `broader` from the narrower concept to the broader one, and `related` once per pair, in sorted order.
- **Page IRIs in Turtle.** `graph --format turtle` names a page `<namespace>page/<source>`, with the namespace of the scheme stored in `index_state`.

## Project Structure

### Documentation (this feature)

```text
specs/109-skos-concepts/
├── spec.md              # /speckit.specify output
├── plan.md              # This file
├── tasks.md             # /speckit.tasks output
└── checklists/
    └── requirements.md  # Spec quality checklist
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── skos.py              # new: Scheme, Policy, matching, resolution, validation, templates
├── annotation/
│   ├── skos.py          # new: derive, write and check the subjects of pages
│   └── annotate.py      # refresh subjects on every run and on --from-pack
├── chunkers/
│   ├── filesystem.py    # reserve takes list values
│   ├── markdown.py      # union of page and section subjects
│   ├── pdf.py           # union of document and page subjects
│   └── sidematter.py    # union_subjects
├── cli/
│   ├── _common.py       # --skos-scheme
│   ├── annotate.py      # subjects in annotate and --check
│   ├── knowledge.py     # status reports the scheme; graph
│   └── manage.py        # init-skos
├── config.py            # skos_scheme
├── indexer.py           # resolve concepts, refresh the graph
├── manifest.py          # SkosConfig
└── store.py             # graph tables

features/                # five new feature files
tests/                   # test_duckdb_vectors_skos.py, test_duckdb_vectors_annotation_skos.py,
                         # test_features_skos_concepts.py
fixtures/skos/           # scheme, policy, pages, scenarios, invalid schemes
```

**Structure Decision**: keep the flat `src/duckdb_vectors/` layout; the new modules are `skos.py` and `annotation/skos.py`.
