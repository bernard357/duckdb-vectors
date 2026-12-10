# Implementation Plan: Section contexts under `context`, with a tunable prompt

**Branch**: `120-context-prompt` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/120-context-prompt/spec.md` (retrofit of `8c79a61`)

## Summary

Move the context that `annotate` writes from `retrieval.context` to a top-level `context` key, migrate the old key on any run that writes, and let the manifest replace the prompt under `prompts.generate-section-context`. The prompt is validated when the manifest loads, keys the answer cache, and is named in the report; `init` writes the default prompt in full.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: Pydantic v2 (manifest models), PyYAML (sidematter), Typer (CLI); no new dependency

**Storage**: sidematter YAML files and front matter beside the pages; the answer cache under `work/cache/context`

**Testing**: pytest with the `hashing` embedder and the scripted fake model of `src/development/kb_testing.py`; pytest-bdd for `features/`

**Target Platform**: Linux, macOS, Windows

**Project Type**: library and command-line tool

**Performance Goals**: no model call for a migration or for a re-run with an unchanged prompt

**Constraints**: the default prompt keeps its cache key, so existing caches stay valid

**Scale/Scope**: one manifest key, one sidematter key, three commands touched (`init`, `annotate`, `annotate --check`)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
| --- | --- | --- |
| I. Frugal and embeddable | No new dependency; migration and cache hits call no model | Pass |
| II. Retrieval quality is a measured ladder | Shorter contexts are a new rung to measure with `evaluate-campaign`; the setting lives in the manifest | Pass |
| III. House code conventions | Pydantic `PromptsConfig`, `X \| None`, flat layout kept | Pass |
| IV. Verification gate | `make lint`, `make test`, end-to-end on a copy of `fixtures/tagged/` | Pass |
| V. Tag-driven releases | `CHANGES.md` under `## Unreleased`, with upgrade notes | Pass |
| VI. Documentation discipline | Manifest, CLI and tags references, model-context workbook, generation procedure; `make build-documentation` | Pass |

Re-check after Phase 1: pass.

## Project Structure

### Documentation (this feature)

```text
specs/120-context-prompt/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source code (repository root)

```text
src/duckdb_vectors/
├── generation/prompts.py      # parse_prompt, custom_prompt, check_prompt, Prompt.label
├── manifest.py                # PromptsConfig, prompts.generate-section-context
├── annotation/annotate.py     # context key, migration, prompt-aware blocks and cache
└── cli/
    ├── annotate.py            # manifest prompt passed to annotate
    └── manage.py              # init writes the prompt, proposes context: $.context
tests/
├── test_duckdb_vectors_generation.py
├── test_duckdb_vectors_manifest.py
├── test_duckdb_vectors_annotation_annotate.py
├── test_duckdb_vectors_cli.py
└── test_features_context_prompt.py
features/
├── contexts-sit-at-context.feature
├── the-manifest-tunes-the-context-prompt.feature
└── init-shows-the-context-prompt.feature
```

**Structure Decision**: no new module; the prompt helpers join `generation/prompts.py`, the manifest model joins `manifest.py`.

## Design notes

- Text is told from a path by `{chunk}`: a prompt always holds it, a file name never does.
- The cached prefix ends at the first blank line after `{document}`, so any prompt that puts the page first keeps prompt caching.
- A custom prompt is named by the first 12 hexadecimal digits of the sha256 of its system and user text; text equal to the packaged prompt is the packaged prompt.
- `manifest.py` imports `generation` inside functions, to avoid an import cycle.

## Complexity Tracking

None.
