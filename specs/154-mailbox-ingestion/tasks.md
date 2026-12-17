# Tasks: Mailbox ingestion

**Input**: Design documents from `specs/154-mailbox-ingestion/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/mail-chunker.md, quickstart.md

**Tests**: Included: the repository works test-first (AGENTS.md, constitution IV).

**Organization**: Tasks are grouped by user story; each story is an independently
testable increment.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3, US4)
- Exact file paths are in each description

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: dependency, fixtures and module scaffolding

- [X] T001 Add the `mail` optional extra (`python-oxmsg`) to `pyproject.toml` and sync the lock
- [X] T002 [P] Create `fixtures/mail/` with a README that records provenance and the anonymization rule
- [X] T003 [P] Add the mail suffix MIME mappings (`application/mbox` for `.mbx`, `application/vnd.ms-outlook` for `.msg`) at import time in `src/duckdb_vectors/chunkers/mail.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: shared pieces every story uses

**⚠️ CRITICAL**: no user story work begins until this phase is done

- [X] T004 Extract the "resolve every registered filesystem chunker" loop of `_composite_factory` into a shared helper in `src/duckdb_vectors/chunkers/registry.py`, and make `src/duckdb_vectors/chunkers/composite.py` consume it with no behavior change
- [X] T005 Register the `mail` factory in `src/duckdb_vectors/chunkers/registry.py` with `options=frozenset({"attachments"})`
- [X] T006 Create `src/duckdb_vectors/chunkers/mail.py`: `MailSupportError`, `MailChunker(FilesystemChunker)`, `from_variant`, and the `attachments` option parsing (`off`, `supported`, `+`-separated list) per `contracts/mail-chunker.md`
- [X] T007 Add `chunking.attachments` to `ChunkingConfig` in `src/duckdb_vectors/manifest.py`, with validation, and emit it from `ChunkingConfig.spec()`

**Checkpoint**: the registry resolves `mail`, the option is settable from the manifest, and no story is needed to build the scaffolding.

---

## Phase 3: User Story 1 - Search a local mailbox (Priority: P1) 🎯 MVP

**Goal**: `.eml` files and Maildir directories index into one document per message, with envelope metadata, plain-over-HTML body selection and stable ids.

**Independent Test**: index a Maildir fixture, search a phrase from one body, filter results on its sender.

### Tests for User Story 1 (write first, expect failure)

- [X] T008 [P] [US1] Detection tests (`.eml`, Maildir `cur/`/`new/`, control files and `tmp/` rejected) in `tests/test_duckdb_vectors_chunkers_mail.py`
- [X] T009 [P] [US1] Message tests: one document per message, envelope fields, plain preferred over HTML, HTML-only conversion, fallback key without message id, id stability across two runs in `tests/test_duckdb_vectors_chunkers_mail.py`

### Implementation for User Story 1

- [X] T010 [P] [US1] Create the Maildir and `.eml` fixtures (plain, multipart/alternative, HTML-only) under `fixtures/mail/`
- [X] T011 [US1] Implement `MailChunker.handles` (suffix, cached Maildir context, leading `From ` sniff) in `src/duckdb_vectors/chunkers/mail.py`
- [X] T012 [US1] Implement message reading for `.eml` and Maildir, envelope metadata under `mail.*`, `document.title`/`title`, and ISO date normalization in `src/duckdb_vectors/chunkers/mail.py`
- [X] T013 [US1] Implement body selection (`text/plain` first, `multipart/alternative` resolution, `text/html` via a stdlib `HTMLParser`) in `src/duckdb_vectors/chunkers/mail.py`
- [X] T014 [US1] Implement `_message_key` and `_chunk_id` (`{source}#{key}:{part}:{local}`) with the monotonic `position` and the pending-id map in `src/duckdb_vectors/chunkers/mail.py`
- [X] T015 [US1] Run `make test-wip` with the `wip` mark and make the US1 tests pass

**Checkpoint**: a Maildir or an `.eml` folder is searchable with sender/subject filters, independently of the other stories.

---

## Phase 4: User Story 2 - Index an mbox archive without disturbing it (Priority: P1)

**Goal**: an mbox indexes message by message, appending one message does not renumber the earlier ones, a malformed message does not abort the run, and a multi-GB archive is not skipped as oversized.

**Independent Test**: build an mbox of several messages, index it, append one message, re-index, and compare ids.

### Tests for User Story 2

- [X] T016 [P] [US2] mbox tests: N messages → N documents, append keeps earlier ids, malformed message skipped and reported, a file over the 5 MiB text cap still indexed in `tests/test_duckdb_vectors_chunkers_mail.py`
- [X] T017 [P] [US2] Create the mbox fixture (plain, HTML, multipart with attachment) under `fixtures/mail/`

### Implementation for User Story 2

- [X] T018 [US2] Implement mbox reading with `mailbox.mbox` + `email.message_from_bytes(policy=default)`, per-message error isolation and the duplicate-id disambiguation in `src/duckdb_vectors/chunkers/mail.py`
- [X] T019 [US2] Verify the mbox path is not subject to the text size cap or NUL sniff (claim by MIME/context, never through `DEFAULT_TEXT_EXTENSIONS`) and cover it with the T016 test
- [X] T020 [US2] Run `make test-wip` and make the US2 tests pass

**Checkpoint**: both P1 stories work; an archive is searchable and stable across appends.

---

## Phase 5: User Story 3 - Read saved Outlook messages (Priority: P2)

**Goal**: `.msg` files index through `python-oxmsg` when the extra is installed, and the run stops with an actionable message when it is missing.

**Independent Test**: index one `.msg` with the extra, then run the same index without it and check the error.

### Tests for User Story 3

- [X] T021 [P] [US3] `.msg` tests: normalization (subject, sender, date, body, attachments), HTML-only body, missing-extra `MailSupportError` via a blocked import, in `tests/test_duckdb_vectors_chunkers_mail.py`
- [X] T022 [P] [US3] Add one anonymized `.msg` fixture under `fixtures/mail/` with its provenance in the README

### Implementation for User Story 3

- [X] T023 [US3] Implement `oxmsg` loading and normalization to `email.message.EmailMessage` in `src/duckdb_vectors/chunkers/mail.py`
- [X] T024 [US3] Raise the actionable `MailSupportError` from `handles()` for a `.msg` when `oxmsg` cannot be imported, naming `duckdb-vectors[mail]`
- [X] T025 [US3] Run `make test-wip` and make the US3 tests pass (skip the real-fixture test when the extra is absent)

**Checkpoint**: `.msg` joins the same pipeline as `.eml`.

---

## Phase 6: User Story 4 - Attachments stay findable and attributable (Priority: P2)

**Goal**: supported attachments are indexed and attributed to their message; unsupported ones are recorded, never dropped; content indexing can be turned off; ids never collide.

**Independent Test**: index a message with a PDF attachment and one with an unknown type; search PDF text and inspect both attachments' metadata.

### Tests for User Story 4

- [X] T026 [P] [US4] Attachment tests: PDF delegated and searchable, ids namespaced and collision-free across two messages, unsupported recorded with `indexed: false`, oversized recorded, `attachments=off` keeps names, in `tests/test_duckdb_vectors_chunkers_mail.py`
- [X] T027 [P] [US4] Create the `.eml` fixture with an HTML part, a PDF attachment and an unsupported attachment under `fixtures/mail/`

### Implementation for User Story 4

- [X] T028 [US4] Implement attachment extraction (filename, declared MIME, size, disposition), temp-file writing with a suffix, and direct per-MIME dispatch through the shared registry members in `src/duckdb_vectors/chunkers/mail.py`
- [X] T029 [US4] Rebase sub-chunk `source`, ids, `document.title` and move `page`/`section_path` under `mail.attachment.*`; set `mail.part`/`mail.attachment.*` on every attachment chunk in `src/duckdb_vectors/chunkers/mail.py`
- [X] T030 [US4] Enforce the per-attachment size cap, the part count and the `message/rfc822` recursion cap; record unsupported or oversized parts as `indexed: false` in `src/duckdb_vectors/chunkers/mail.py`
- [X] T031 [US4] Call the members' `begin_indexing`/`end_indexing` from `MailChunker` so a standalone mail chunker releases the PDF OCR engine, and cover the composite double-call in `tests/test_duckdb_vectors_chunkers_mail.py`
- [X] T032 [US4] Run `make test-wip` and make the US4 tests pass

**Checkpoint**: all four stories work independently.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T033 Update `documentation/chunkers-reference.md`: the MailChunker row, mail ingestion section, attachment rules and the `mail` extra
- [X] T034 Update `documentation/duckdb-vectors-guide.md` with mailbox ingestion and the PST/OST export note
- [X] T035 Remove every `wip` mark, run `make lint`, `make test`, and rebuild the documentation (`make build-documentation`)
- [X] T036 Run the quickstart end to end: index `fixtures/mail/` with the hashing backend, search a body phrase, filter on the sender, check attachment metadata and the incremental re-index

---

## Dependencies & Execution Order

- **Setup (T001-T003)** → **Foundational (T004-T007)** → stories.
- **US1 (T008-T015)** is the base: US2, US3 and US4 all reuse its message pipeline. They can start once US1's T012-T014 are in place, but each is independently testable.
- **US2 (T016-T020)** and **US4 (T026-T032)** touch the same `mail.py`; run them sequentially or in separate worktrees.
- **US3 (T021-T025)** touches `mail.py` too; sequence it after US2.
- **Polish (T033-T036)** after every story.

## Parallel Execution Examples

- US1: T008 and T009 (tests) in parallel, then T010 (fixtures) while T011 starts.
- US2: T016 (tests) and T017 (fixture) in parallel.
- US3: T021 (tests) and T022 (fixture) in parallel.
- US4: T026 (tests) and T027 (fixture) in parallel.
- Polish: T033 and T034 in parallel.

## Implementation Strategy

**MVP first**: US1 alone delivers a searchable Maildir/`.eml` mailbox. US2 adds the archive case (also P1) before the P2 stories. Each story ends with a green `make test-wip`; the final gate is `make lint` + `make test` + the quickstart.
