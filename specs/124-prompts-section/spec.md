# Feature Specification: Every generating prompt under `prompts`, with reference files in `fixtures/prompts`

**Feature Branch**: `124-prompts-section`

**Created**: 2026-12-10

**Status**: Implemented

**Sources**: #124, a follow-up of #120 and #123; `documentation/model-context-workbook.md#how-do-i-tune-the-prompt`; `documentation/manifest-reference.md`

## User Scenarios & Testing

### User Story 1 - The manifest tunes every prompt (Priority: P1)

Issue #120 made the prompt of section contexts tunable under `prompts.generate-section-context`. The prompts that write test questions and grade pooled passages are still chosen in the code. A person who builds a reference set in French, or in a narrow domain, puts their own prompt under `prompts.generate-local-questions`, `prompts.generate-contextual-questions`, `prompts.generate-footnote-questions` or `prompts.judge-passage-relevance`, as text or as the path of a file, and `generate-questions` and `judge-passages` use it.

**Why this priority**: Generic questions and a generic judge are the only option today, short of editing the package.

**Independent Test**: Set `generate-local-questions` to a French text, run `generate-questions --local` with the fake model, and read the prompt label in `validation.json`.

**Acceptance Scenarios**:

1. **Given** a manifest whose `generate-local-questions` is a text, **When** `generate-questions --local` runs, **Then** the model receives that text and the validation set logs `generate-local-questions@` and a digest.
2. **Given** a manifest that sets a question key to the reference file of its packaged prompt, **When** the step runs again, **Then** the model is not called and the step logs the packaged label.
3. **Given** a prompt text without one of the placeholders of its key, or with an unknown one, **When** the manifest is loaded, **Then** it fails with an error that names the key.

---

### User Story 2 - The reference prompts sit in `fixtures/prompts` (Priority: P2)

The reference prompts live in `fixtures/prompts/`, beside the reference SQL statements of `fixtures/sql/`, and ship in the wheel under `duckdb_vectors/references/prompts`. A person who tunes a prompt finds the default text there, copies it and edits it.

**Why this priority**: A prompt that nobody finds is not tuned; the SQL statements set the precedent.

**Independent Test**: Build the wheel and list `duckdb_vectors/references/prompts/*.md`; in a checkout, load every packaged prompt from `fixtures/prompts/`.

**Acceptance Scenarios**:

1. **Given** a checkout, **When** a packaged prompt is loaded, **Then** it is read from `fixtures/prompts/`.
2. **Given** the wheel, **When** its files are listed, **Then** every reference prompt is under `duckdb_vectors/references/prompts`.

---

### User Story 3 - `init` names every prompt (Priority: P2)

`init` writes every key of `prompts` commented out, each set to the path of its reference file and followed by the label of its packaged prompt. A knowledge base that sets no key runs the packaged prompts and follows their new versions; an engineer reviews the whole configuration in one place and opens each prompt from its path.

**Why this priority**: Writing the text of a prompt in the manifest pins its version, so a better default would never reach that knowledge base.

**Independent Test**: Run `init` in an empty folder, read the `prompts` lines, uncomment one and load the manifest.

**Acceptance Scenarios**:

1. **Given** an empty folder, **When** `init` runs, **Then** the manifest names each of the five keys, commented out, with the path of an existing reference file and its label.
2. **Given** that manifest with one line uncommented, **When** it is loaded, **Then** the key runs the packaged prompt, with its label.

### Edge Cases

- A value with a `{placeholder}` is the text of a prompt; any other value is the path of a file, so a text without any placeholder fails as a missing file.
- Only `{document}` has a place: it comes before the other placeholders, since the page is sent as a cached prefix. The placeholders of the question prompts come in any order.
- Retired prompt versions (`query-generation.v1`, `query-local.v1`, `query-contextual.v1`) have no key: they stay packaged for their cached answers.
- The candidate prompts of #123 (`short.md`, `short-page-language.md`) ship in `fixtures/prompts/` as recipes; they are not packaged prompts.
- Manifests written by `init` since #120 hold the text of `contextual-header.v1`, which still loads as that packaged prompt.

## Requirements

### Functional Requirements

- **FR-114**: The reference prompts MUST live in `fixtures/prompts/` and ship in the wheel and the sdist; an installed package MUST read them from `duckdb_vectors/references/prompts`, a checkout from `fixtures/prompts/`.
- **FR-115**: The manifest MUST accept `generate-local-questions`, `generate-contextual-questions`, `generate-footnote-questions` and `judge-passage-relevance` under `prompts`, as text or as a file path, and fail, naming the key, on a missing file, a missing or unknown placeholder, or an unknown key; the error on an unknown key MUST list every key.
- **FR-116**: `generate-questions` and `judge-passages` MUST run the prompt of the manifest for each key, and key saved answers on its text, so an unchanged prompt calls no model.
- **FR-117**: Every question and judge step MUST log the label of the prompt it ran in `validation.json`: `name.vN` for a packaged prompt, the key, `@` and 12 hexadecimal digits for another.
- **FR-118**: `init` MUST write every key of `prompts` commented out, set to the path of its reference file and followed by its label; uncommenting a line MUST run the packaged prompt.

### Key Entities

- **Prompt key**: a key of `prompts`, named after a task and its unit, mapped to one packaged prompt and version in `PROMPTS`.
- **Reference prompt**: a `name.vN.md` file of `fixtures/prompts/`, with a front matter, a `## System` and a `## User` section.

## Success Criteria

### Measurable Outcomes

- **SC-001**: The five keys of `PROMPTS` and the fields of `PromptsConfig` are the same list.
- **SC-002**: A manifest with no `prompts` section, or with the lines of `init` uncommented, makes 0 new model calls on a cached reference set.

## Assumptions

- The question prompts are tuned rarely, so `init` does not write their text.
- No new packaged version ships with this change.
