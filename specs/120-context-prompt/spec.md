# Feature Specification: Section contexts under `context`, with a tunable prompt

**Feature Branch**: `120-context-prompt`

**Created**: 2026-12-10 (retrofit of a shipped change)

**Status**: Complete — shipped as `8c79a61`

**Sources**: #120; `documentation/model-context-workbook.md#how-do-i-tune-the-prompt`; `documentation/manifest-reference.md`

## User Scenarios & Testing

### User Story 1 - Contexts sit at `context` (Priority: P1)

`annotate` writes the context of each section and of each PDF page under one short key, `context`, beside the breadcrumbs and the notes. The projection reads `context: $.context`, which says plainly where the text goes. Pages annotated by an earlier version keep their contexts: the next run moves them, with no model call.

**Why this priority**: The former key, `retrieval.context`, was hard to match and to explain; every knowledge base annotated before #120 has to keep working.

**Independent Test**: Annotate a copy of `fixtures/tagged/`, move its contexts under `retrieval.context`, run `annotate --check`, then `annotate` with a model that refuses every call.

**Acceptance Scenarios**:

1. **Given** a folder of Markdown pages and a model, **When** `annotate` runs, **Then** every section of the sidematter holds a `context` and no `retrieval.context`.
2. **Given** a folder of PDF files and a model, **When** `annotate` runs, **Then** every page of the sidematter holds a `context`.
3. **Given** sections whose context sits under `retrieval.context`, **When** `annotate --check` runs, **Then** it lists the page and exits 1.
4. **Given** the same sections, **When** `annotate` runs, **Then** each context moves to `context`, the model is not called, and `retrieval` stays only where it still holds tags.

---

### User Story 2 - The manifest tunes the prompt (Priority: P1)

The default prompt asks for a context of 50 to 100 words, too long for the chunk sizes of small embedders. A person puts their own prompt under `prompts.generate-section-context` in `.duckdb-vectors.yaml`, as text or as the name of a file, and `annotate` uses it.

**Why this priority**: The length and the focus of the contexts decide how much of each chunk they crowd out; this is the friction #120 reports.

**Independent Test**: Annotate a copy of `fixtures/tagged/` with a short prompt in the manifest; the report names the prompt, and a second run calls no model.

**Acceptance Scenarios**:

1. **Given** a manifest with prompt text, **When** `annotate` runs, **Then** the model answers that prompt and the report names it by a hash of its text.
2. **Given** a manifest that names a prompt file beside it, **When** `annotate` runs, **Then** the file is used.
3. **Given** a run with a custom prompt, **When** `annotate --force` runs again with the same prompt, **Then** the model is not called.
4. **Given** a manifest with the default prompt pasted in, **When** `annotate` runs, **Then** the report names the default prompt and its saved answers are reused.
5. **Given** a manifest with a missing prompt file, a prompt without `{document}`, with `{chunk}` before `{document}`, with an unknown placeholder, or an unknown prompt name, **When** the manifest is loaded, **Then** it fails with an error that names the key.

---

### User Story 3 - `init` shows the prompt (Priority: P2)

`init` writes the full default prompt into the new manifest, so the person sees what drives the contexts and edits it in place.

**Why this priority**: A prompt that nobody sees is not tuned; the manifest is where settings are discovered.

**Independent Test**: Run `init` in an empty folder and load the manifest.

**Acceptance Scenarios**:

1. **Given** an empty folder, **When** `init` runs, **Then** the manifest holds an active `prompts` section with the full default prompt, recognised as the default when it is loaded.
2. **Given** sidematter that holds a context, under `context` or under `retrieval.context`, **When** `init` runs, **Then** the manifest proposes `context: $.context`.

### Edge Cases

- A prompt with no blank line after `{document}` is sent as one block, with no cached prefix.
- A section with a legacy context and a matching `crc` counts as complete: the context moves, it is not regenerated.
- Text without `{chunk}` is read as a file name, so a prompt that forgets `{chunk}` fails as a missing file.
- A prompt file with front matter and `## System` / `## User` sections sets the system message too; plain text keeps the default system message.

## Requirements

### Functional Requirements

- **FR-106**: `annotate` MUST write the context of each Markdown section at `sections.<path>.context` and of each PDF page at `pages.<n>.context`, in the sidematter or the front matter, and keep document tags under `retrieval`.
- **FR-107**: Every `annotate` run that writes MUST move a context found under `retrieval.context` or `llm.context` to `context` with no model call, drop the legacy namespace when it is left empty and keep it when it still holds tags; a legacy context MUST count as present.
- **FR-108**: `annotate --check` MUST list the pages whose context sits under a legacy key, and exit 1.
- **FR-109**: The manifest MUST accept `prompts.generate-section-context` as prompt text, recognised by `{chunk}`, or as a file path resolved against the manifest folder; a file in the packaged format MUST set both the system and the user message. Since #124, a text is recognised by any placeholder: FR-115 of `specs/124-prompts-section/spec.md`.
- **FR-110**: Loading the manifest MUST fail, naming the key, on an unknown prompt name, a missing prompt file, a prompt without `{document}` or `{chunk}`, `{chunk}` before `{document}`, or an unknown placeholder.
- **FR-111**: `annotate` MUST key saved answers on the prompt text, so a changed prompt calls the model again and an unchanged one does not; a prompt equal to the default MUST keep the cache key of the default.
- **FR-112**: `context-report.json` MUST name the prompt that ran: `contextual-header.v1` for the default, `generate-section-context@` and 12 hexadecimal digits for another.
- **FR-113**: `init` MUST propose `context: $.context` when existing sidematter holds a context under either key. Until #124, it also wrote an active `prompts` section with the full default prompt; FR-118 of `specs/124-prompts-section/spec.md` replaces that part.

### Key Entities

- **Section context**: a short text that situates a section in its page, stored at `context`.
- **Prompt**: the instructions sent with each section, named by its key under `prompts`.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A knowledge base annotated before #120 is brought to the new key in one run with 0 model calls.
- **SC-002**: A second run with an unchanged custom prompt makes 0 model calls.
- **SC-003**: The manifest written by `init` loads with the default prompt and makes the same contexts, from the same saved answers, as a manifest without `prompts`.

## Assumptions

- Only one prompt is tunable today; the `prompts` section has one key per prompt so that more can be added.
- Contexts are written per section and per PDF page, not per chunk, hence the name `generate-section-context`.
