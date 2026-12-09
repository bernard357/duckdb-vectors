# Implementation Plan: An all-inclusive Windows installer that runs offline

**Branch**: `114-windows-installer` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/114-windows-installer/spec.md`

## Summary

Turn the Briefcase spike of #114 into a released, offline Windows installer. Three code changes come first and work on every OS: a model folder and an offline mode read by both embedding backends, a `fetch-models` command, and EmbeddingGemma 2 as catalogue options on the `huggingface:` backend. Then the spike project in `src/windows_installer/` becomes the real app (models inside, `duckdb-vectors.exe` on the user's `PATH`, Visual C++ libraries beside it), built and checked by a tag-driven workflow that attaches the MSI to the GitHub release. Design decisions are in [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12 inside the MSI; the package keeps `>=3.12`

**Primary Dependencies**: existing only: fastembed 0.9, huggingface_hub, onnxruntime, tokenizers, Typer, RapidOCR. Briefcase is a build tool run with `uvx`, not a dependency.

**Storage**: the model folder, in the Hugging Face hub cache layout; DuckDB files unchanged

**Testing**: pytest with the `hashing` embedder and stubbed ONNX sessions and downloaders; the network is blocked in the new tests; the Windows build is checked in its workflow and on a clean VM by hand

**Target Platform**: Windows 10 and 11 on x86-64 for the MSI; macOS, Linux and Windows for the code changes

**Project Type**: library and CLI, plus a frozen desktop console app

**Performance Goals**: a missing model fails in under 5 seconds offline; EmbeddingGemma 2 indexes at about 0.5 s per chunk on a laptop CPU, in the background

**Constraints**: no network at run time; no admin rights at install; MSI under 1 GB; no new runtime dependency

**Scale/Scope**: 2 bundled models, 1 new command, 2 new settings, 6 new backend options, 1 workflow

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
| --- | --- | --- |
| I. Frugal and embeddable | No new runtime dependency; Briefcase runs through `uvx` at build time only; still a local DuckDB file | Pass |
| II. Retrieval quality is a measured ladder | EmbeddingGemma 2 ships only after the full HSVH reference set (FR-101); settings live once in the manifest | Pass |
| III. House code conventions | Options and settings are Pydantic fields; new code under `src/duckdb_vectors/` keeps the flat layout; the app shell lives in `src/windows_installer/`, like the example agents in `src/<example>/` | Pass |
| IV. Verification gate | `make lint`, `make test`, an end-to-end offline index and search, and the workflow's install check | Pass |
| V. Tag-driven releases | MSI version derives from the `vYYMMDD` tag (R8); CHANGES.md under `## Unreleased`; `wip` marks removed | Pass |
| VI. Documentation discipline | One new page `documentation/setup-windows-offline-procedure.md` with description, sidebar entry and word budget; configuration reference and guide updated; `llms.txt` regenerated | Pass |

Re-check after Phase 1: still a pass. The only cross-cutting change is to the embedder registry (new options) and settings (two keys), which the constitution flags for review: the tasks keep them in their own commits.

## Project Structure

### Documentation (this feature)

```text
specs/114-windows-installer/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/cli.md
├── checklists/requirements.md
└── tasks.md             # /speckit.tasks
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── config.py                  # models_folder and offline in SETTING_KEYS
├── manifest.py                # EmbeddingsConfig.models_folder, .offline
├── embedders/
│   ├── base.py                # ModelNotAvailableError
│   ├── fastembed.py           # cache_dir, local_files_only
│   ├── huggingface.py         # options, _KNOWN_MODELS, extra feeds, batching
│   └── registry.py            # pass settings to both factories
└── cli/
    └── manage.py              # fetch-models, a flat command like the others

src/windows_installer/
├── pyproject.toml             # Briefcase app duckdb-vectors-app, per-user MSI
├── src/duckdb_vectors_app/__main__.py  # defaults to bundled models, offline
└── src/duckdb_vectors_app/models/      # filled by the workflow, git-ignored

scripts/prepare_windows_bundle.py  # duckdb-vectors.exe, VC++ DLLs, flat models

.github/workflows/
├── deploy-windows.yml         # new: tag-driven MSI build, check, release upload
└── spike-windows-msi.yml      # removed

documentation/
├── setup-windows-offline-procedure.md   # new
├── configuration-reference.md           # models_folder, offline
├── duckdb-vectors-guide.md              # fetch-models, EmbeddingGemma 2
└── embedders-reference.md                   # huggingface: options, EmbeddingGemma 2

features/
├── models-are-found-offline.feature
└── a-long-window-model-embeds-long-chunks.feature

tests/
├── test_duckdb_vectors_config.py
├── test_duckdb_vectors_embedders.py
├── test_duckdb_vectors_cli.py
└── test_features_*.py
```

**Structure Decision**: library and CLI changes stay in the flat `src/duckdb_vectors/` layout; the Windows app shell stays in `src/windows_installer/` where the spike put it, renamed from `dvspike` once the exe name is handled by the template override (R5).

## Delivery order

1. Model folder and offline mode (US2), with `ModelNotAvailableError`: unblocks everything else, testable on any OS.
2. `fetch-models` (US3): the build depends on it.
3. EmbeddingGemma 2 options (US4), then the full HSVH score (FR-101) before bundling.
4. App shell, template override, Visual C++ libraries, and `deploy-windows.yml` (US1, US5), after #111 lands.
5. Documentation page, clean-VM check, CHANGES.md.

## Complexity Tracking

No constitution violation to justify.
