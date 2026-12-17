# Implementation Plan: Mailbox ingestion

**Branch**: `154-mailbox-ingestion` (trunk-based, no branch is created) | **Date**: 2026-12-17 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/154-mailbox-ingestion/spec.md`

## Summary

Add a `MailChunker` to the chunker registry: it walks `.eml` files, Maildir
directories, mbox archives and Outlook `.msg` files, and emits one indexed
document per message with the envelope as filterable metadata. `.msg` reading
uses `python-oxmsg` behind an optional `mail` extra; everything else uses the
standard library (`email`, `mailbox`, `html.parser`). Attachments are delegated
by MIME type to the registered format chunkers and stay attributed to their
message. PST/OST are out of scope and documented as an export step.

## Technical Context

**Language/Version**: Python >= 3.12 (the package supports 3.12, 3.13 and 3.14)

**Primary Dependencies**: standard library `email`, `mailbox`, `mimetypes`,
`html.parser`, `tempfile`; optional `python-oxmsg` (MIT) behind the `mail` extra;
the existing `duckdb-vectors` chunker framework (`FilesystemChunker`, registry,
`pdf`/`markdown`/`text`/`code` chunkers)

**Storage**: the existing DuckDB vector store; no new storage or schema

**Testing**: pytest with the `hashing` embedder (no network, no model download);
unit tests of the chunker plus an end-to-end index/search over `fixtures/mail/`

**Target Platform**: cross-platform library and CLI (macOS, Linux, Windows);
no Windows-only code, no Outlook installation required

**Project Type**: library / CLI

**Performance Goals**: index a multi-GB mbox without loading it in memory: one
message is parsed, chunked and yielded at a time; per-message work is linear in
the message size

**Constraints**: fully offline; no new runtime dependency outside the `mail`
extra; the archive must not be subject to the 5 MiB text-file cap or the NUL
sniff; 88-character lines, ruff and mypy clean

**Scale/Scope**: mailboxes and archives with thousands of messages and
gigabyte mbox files; one chunker, one test module, one documentation section

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Frugal and embeddable**: PASS. Mailbox parsing and HTML conversion use
  the standard library; the only new dependency is `python-oxmsg`, MIT-licensed,
  pure Python, behind the optional `mail` extra and justified in the commit body.
- **II. Retrieval quality**: PASS. The envelope is exposed as metadata, so the
  existing tag filters narrow by sender and subject before any ranking change.
- **III. House conventions**: PASS. Flat layout, Pydantic models where data
  classes are needed, `X | None`, 88-character lines, ruff and mypy clean.
- **IV. Verification gate**: PASS. `make lint`, `make test`, and an end-to-end
  index of `fixtures/mail/` then a search and a sender filter.
- **V. Tag-driven releases**: PASS. No version string, no `CHANGES.md` edit.
- **VI. Documentation discipline**: PASS. `chunkers-reference.md` and the user
  guide are updated, flat pages, within their word budget.

No violation to track.

## Project Structure

### Documentation (this feature)

```text
specs/154-mailbox-ingestion/
├── spec.md
├── plan.md              # this file
├── research.md          # Phase 0 decisions
├── data-model.md        # Phase 1: metadata, ids, variants
├── contracts/
│   └── mail-chunker.md  # Phase 1: public chunker contract
├── quickstart.md        # Phase 1: end-to-end validation
└── tasks.md             # Phase 2 output (/speckit.tasks)
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── chunkers/
│   ├── mail.py          # new MailChunker
│   ├── registry.py      # register "mail"; share the filesystem member list
│   └── composite.py     # consumes the shared member list (refactor only)
├── manifest.py          # chunking.attachments key
pyproject.toml           # mail extra: python-oxmsg
fixtures/mail/           # mbox, Maildir, .eml with HTML+PDF, .msg
tests/test_duckdb_vectors_chunkers_mail.py
documentation/chunkers-reference.md
documentation/duckdb-vectors-guide.md
```

**Structure Decision**: single project, the existing flat
`src/duckdb_vectors/` layout. The mail chunker is a `FilesystemChunker` like
`pdf`, `text` and `markdown`, so the composite picks it up from the registry
without a special case.

## Complexity Tracking

No constitution violation.
