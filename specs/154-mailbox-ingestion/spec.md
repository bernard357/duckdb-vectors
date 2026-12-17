# Feature Specification: Mailbox ingestion

**Feature Branch**: `154-mailbox-ingestion` (trunk-based, no branch is created)

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "Ticket #154: index local mailboxes and archived messages (`.eml`, Maildir, mbox, Outlook `.msg`); PST/OST are out of scope."

**Ticket**: #154 (synced 2026-12-17)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Search a local mailbox (Priority: P1)

A person points the tool at a Maildir folder or a folder of saved `.eml` messages and gets a searchable knowledge base. Every message becomes its own document, keeping its sender, recipients, date, subject and message id as metadata. A phrase in a body is found semantically, and a sender or a subject narrows a search with the existing filters.

**Why this priority**: This is the core value of the feature, and it works with no external tool and no extra install.

**Independent Test**: Index a small Maildir fixture, search a phrase that appears in one body, then filter the results on that message's sender.

**Acceptance Scenarios**:

1. **Given** a Maildir directory or a folder of `.eml` files, **When** it is indexed, **Then** every message yields its own chunks and the report counts one document per message.
2. **Given** the resulting index, **When** a phrase from one body is searched, **Then** that message is returned; **When** the results are filtered on its sender, **Then** only messages from that sender remain.
3. **Given** a message with both a plain-text and an HTML rendition, **When** it is indexed, **Then** the plain text is the indexed body and the HTML rendition is not indexed twice.
4. **Given** an already indexed mailbox with nothing changed, **When** it is indexed again, **Then** nothing is embedded or written.

---

### User Story 2 - Index an mbox archive without disturbing it (Priority: P1)

An archive exported from Thunderbird, Apple Mail or a mail provider is one large mbox file holding thousands of messages. It should be indexed message by message, a message appended later should not change the identity of the earlier ones, and one corrupt message should not stop the run.

**Why this priority**: mbox is the common archive format and the case where a naive "one file, one document" approach fails.

**Independent Test**: Build an mbox with a handful of messages, index it, append one message, re-index, and compare the stored entries before and after.

**Acceptance Scenarios**:

1. **Given** an mbox file with N messages, **When** it is indexed, **Then** N documents are produced, one per message, each with its envelope metadata.
2. **Given** the same archive after one message is appended, **When** it is re-indexed, **Then** only the new message's content is embedded and the earlier messages keep their identity.
3. **Given** an archive containing a malformed message, **When** it is indexed, **Then** the malformed message is reported and skipped while every other message is indexed.
4. **Given** an archive larger than the default size limit for a text file, **When** it is indexed, **Then** it is still indexed instead of being skipped as oversized.

---

### User Story 3 - Read saved Outlook messages (Priority: P2)

A person holding messages saved from Outlook (`.msg` files) can index them once the optional mail support is installed. Without that support, the run stops with a message that says what to install instead of silently skipping the files.

**Why this priority**: It covers the legacy-Microsoft workstation case that `.eml` and mbox do not, but it depends on an optional component.

**Independent Test**: Index a folder holding one `.msg` file with the optional support installed, then run the same index without it and check the error.

**Acceptance Scenarios**:

1. **Given** the optional mail support is installed, **When** a folder holding `.msg` files is indexed, **Then** each message yields the same envelope metadata and body treatment as an equivalent `.eml`.
2. **Given** the optional mail support is missing, **When** a folder holding `.msg` files is indexed, **Then** the run stops with an actionable message naming what to install, rather than skipping the files as unreadable.
3. **Given** a `.msg` whose body is HTML-only, **When** it is indexed, **Then** its text is searchable.
4. **Given** a `.msg` with attachments, **When** it is indexed, **Then** its attachments follow the same rules as those of an `.eml`.

---

### User Story 4 - Attachments stay findable and attributable (Priority: P2)

Attachments are never silently lost. A supported attachment is indexed and its content stays attributed to the message that carried it. An unsupported one is still listed with its name, type and size. A user can turn attachment indexing off for a huge archive.

**Why this priority**: The attachment is often the substance of the message, but this refines a working ingestion rather than enabling it.

**Independent Test**: Index a message carrying a PDF attachment and one carrying an unknown type; search a phrase from the PDF and inspect the metadata of both attachments.

**Acceptance Scenarios**:

1. **Given** a message with a PDF attachment, **When** it is indexed, **Then** the PDF text is searchable and every attachment chunk names its message and attachment.
2. **Given** an attachment in an unsupported format, **When** it is indexed, **Then** its name, type and size appear in the metadata and it is marked as not indexed.
3. **Given** attachment indexing is turned off, **When** the mailbox is indexed, **Then** no attachment content is indexed and attachment names are still recorded.
4. **Given** two messages of one archive that both carry an attachment, **When** the archive is indexed, **Then** their attachment chunks do not collide.

---

### Edge Cases

- A message without a message id (a draft, a malformed message): it is indexed under a fallback identity that stays stable across runs.
- Two messages sharing a message id in one archive: both are indexed without collision.
- Headers encoded in a legacy charset, and bodies in a non-UTF-8 charset: they are decoded to readable text, with undecodable bytes replaced.
- An HTML body with inline images: only the text is indexed; the images are recorded as attachments.
- A message attached inside another message: recursion is bounded and the nested message is treated as an attachment beyond the limit.
- Maildir bookkeeping files (`dovecot-uidlist`, `subscriptions`, `maildirfolder`) and the `tmp/` area: they are not messages and are not indexed.
- A message with no body, or an encrypted message: it is reported, not silently dropped.
- An attachment larger than the size limit: it is skipped and still listed in the metadata.
- PST and OST archives: not accepted; the documentation says how to export them to mbox or `.eml` first.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Users MUST be able to index a folder of `.eml` files, a Maildir directory, an mbox file and (with the optional mail support) `.msg` files.
- **FR-002**: Every message MUST become one document, with its envelope fields exposed as filterable attributes: sender, recipients, date, subject, message id and the id of the message it replies to.
- **FR-003**: A message identity MUST be stable across runs and independent of the message's position in an archive, falling back to a deterministic identity when no message id exists.
- **FR-004**: The body MUST prefer the plain-text rendition, MUST convert an HTML-only body to readable text, and MUST NOT index both renditions of the same content.
- **FR-005**: A supported attachment MUST be indexed by its type through the same format handling as a standalone file, and its chunks MUST remain attributed to their message and attachment.
- **FR-006**: An unsupported or oversized attachment MUST be recorded with its name, type and size, marked as not indexed; no attachment is silently dropped.
- **FR-007**: Users MUST be able to turn attachment content indexing off while keeping attachment names.
- **FR-008**: One malformed message MUST NOT abort the indexing of the other messages of the same mailbox.
- **FR-009**: Indexing `.msg` files without the optional mail support MUST fail with an actionable message naming what to install.
- **FR-010**: PST and OST archives MUST NOT be claimed; the documentation MUST describe how to export them to a supported format.
- **FR-011**: A mailbox or archive larger than the default text-file size limit MUST still be indexed.
- **FR-012**: Mailbox ingestion MUST work entirely offline and MUST NOT send message content anywhere.

### Key Entities

- **Message**: one indexed document; carries envelope fields (sender, recipients, date, subject, message id, reply-to id), a body, and zero or more attachments.
- **Mailbox / archive**: a Maildir directory, an mbox file, a folder of `.eml` files or a collection of `.msg` files; holds many messages.
- **Attachment**: a part of a message with a name, a type, a size and an indexed/not-indexed state; belongs to exactly one message.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For a fixture corpus of well-formed messages, 100% of them produce exactly one document, with sender, date and subject present whenever the message carries those headers.
- **SC-002**: A search for a phrase unique to one message body returns that message among the top results, and a filter on its sender returns only that sender's messages.
- **SC-003**: Re-indexing an unchanged mailbox embeds 0 chunks.
- **SC-004**: After one message is appended to an archive, a re-index embeds only the new message's chunks.
- **SC-005**: 100% of attachments appear in the metadata of their message; the count of silently dropped attachments is 0.
- **SC-006**: With one malformed message in a mailbox of N, the run completes and indexes N-1 messages.
- **SC-007**: The whole feature works with no network access.

## Assumptions

- The plain-text body is the default; HTML is converted with a light, local conversion that preserves readable text but not the original layout.
- Attachment content is indexed by default for supported formats and can be turned off; attachment names are always recorded.
- PST and OST are out of scope; users export them to mbox or `.eml` first (Outlook, `readpst` or `pffexport`).
- Threading is out of scope: messages carry the ids needed to group them later, but no thread document is built now.
- Apple `.emlx` files and Outlook `.msg` files without the optional support are out of scope for this ticket.
- The existing tag-filter mechanism is reused for sender and subject filters; no new query language is introduced.
