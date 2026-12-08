# Implementation Plan: Retrieval annotations federation

**Branch**: `110-annotations-federation` (no branch: built on `main`) | **Date**: 2026-12-08 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/110-annotations-federation/spec.md`

## Summary

The family of retrieval annotations gains an assess phase, a portable evaluation and a documentation hub. `assess-topics` and `assess-skos` propose a bounded vocabulary from the pages, with no model, into dot files at the root of the pages. `annotate` writes the topics of every section, and writes every model-free annotation even with no model configured. A reference set freezes the rated questions of a corpus in one YAML file with a digest, and `evaluate-campaign` scores a folder of scenarios against one baseline with one Holm correction. A hub, five method workbooks and an evaluation workbook tell which method to try and what it was measured to give, and two agent skills run the commands.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: DuckDB, Pydantic v2, Typer, PyYAML; `rdflib` behind the existing `skos` extra for SKOS only

**Storage**: dot files `.topics.yaml`, `.skos.ttl`, `.skos.yaml` at the root of the pages; `topics` in the sidematter; reference sets as YAML; `campaign.json` and one result file per scenario in the work folder

**Testing**: pytest with the `hashing` embedder and the fake model; feature files in `features/`, bound in `tests/test_features_annotations_federation.py`

**Target Platform**: any platform that runs the package; the CLI, the Python API and the agent skills

**Project Type**: library with a CLI, documentation site and agent skills

**Performance Goals**: an assess pass reads each page once; a campaign indexes the baseline once for all its scenarios

**Constraints**: no new runtime dependency; no model call in the assess pass or for the free annotations; a curated vocabulary is never replaced without `--force`

**Scale/Scope**: collections of a few hundred pages; vocabularies of at most 50 topics; campaigns of about ten scenarios

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Verdict | Evidence |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | No new dependency; topics need no extra; the skills use the standard library and the package. |
| II. Retrieval quality is a measured ladder | Pass | Nothing is projected by default; every method page states its evidence or "not measured"; campaigns correct for the number of tests. |
| III. House code conventions | Pass | `Topic`, `TopicList`, `Proposal`, `ReferenceSet` and `Entry` are Pydantic models; new modules under `annotation/` and `evaluation/`. |
| IV. Verification gate | Pass | `make lint` (with `lint-skos` and `lint-topics`) and `make test`; end-to-end replays of `fixtures/topics/` and of a campaign on `fixtures/tagged/`. |
| V. Tag-driven releases with a trace | Pass | `CHANGES.md` records every command, file and skill under `## Unreleased`. |
| VI. Documentation discipline | Pass | Seven new workbooks in one sidebar group, under the word budget; the procedures link to them; `llms.txt` regenerated. |

Re-check after design: no violation, so Complexity Tracking stays empty.

## Decisions

- **Assess before annotate.** The vocabulary of SKOS and topics is drafted by a deterministic pass over the pages, reviewed by a person, and only then matched by `annotate`. The reference questions are frozen before the assess pass, so the vocabulary cannot shape the test.
- **Dot files at the root of the pages.** The pages folder is the one path every command knows; the dot keeps the files out of the page list, the index, the site and the Markdown lint without an ignore rule. `skos.scheme` and `topics.scheme` override the convention.
- **Candidates.** Front matter tags and titles weigh 3, headings 2, bold terms and link texts 1. A level-1 heading is a title. Case and spacing variants fold into the label, plurals into aliases. Navigational headings, and headings that open more than 15% of the pages, are furniture.
- **Labels, not ids, in the sidematter.** A label change makes the stored topics stale, which `annotate --check` reports.
- **Model-free annotations by default.** Without a model, or with `--no-context`, `annotate` runs only `apply_derived`, shared with the model run and the pack run.
- **Reference set.** A strict Pydantic model; the digest is a SHA-256 over a canonical JSON of the fields that change a score.
- **Campaign.** `run_conditions` builds the baseline once and every scenario on the same chunks; Holm is applied to the scenarios' p-values in the campaign, never across campaigns.
- **Skills call the package.** The scripts import the package for its checks and run the CLI of the same interpreter, so the checks and the run use one version.

## Project Structure

### Documentation (this feature)

```text
specs/110-annotations-federation/
├── spec.md              # /speckit.specify output
├── plan.md              # This file
├── research.md          # The three inventories of the issue
├── tasks.md             # /speckit.tasks output
└── checklists/
    └── requirements.md  # Spec quality checklist
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── annotation/
│   ├── assessment.py    # new: candidates, proposals, coverage, drafts
│   ├── topics.py        # new: topic list, matcher, annotate and check
│   └── annotate.py      # apply_derived, annotate_derived
├── chunkers/            # union of page and section topics
├── cli/
│   ├── annotate.py      # topics, --no-context, model-free path
│   ├── assess.py        # new: assess-skos, assess-topics
│   ├── manage.py        # init-skos, a deprecated alias
│   └── campaign.py      # new: export/import-reference-set, evaluate-campaign
├── evaluation/
│   ├── reference.py     # new: ReferenceSet
│   ├── campaign.py      # new: run_campaign
│   ├── evaluate.py      # run_conditions
│   └── metrics.py       # holm_adjusted
└── tag_stats.py         # windows of local: and huggingface: models

scripts/benchmark_annotations.py
skills/annotate-duckdb-vectors/, skills/evaluate-duckdb-vectors/
documentation/           # hub, five method workbooks, evaluation workbook
features/                # eight new feature files
fixtures/                # assessment/, topics/, evaluation/, scenarios/
```

**Structure Decision**: keep the flat `src/duckdb_vectors/` layout; the new modules sit under `annotation/` and `evaluation/`.
