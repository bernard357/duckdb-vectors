# Research: Mailbox ingestion

Phase 0 decisions for #154. Each entry states the decision, why, and what was
rejected.

## 1. Mailbox as a chunker, not a conversion script

- **Decision**: `MailChunker(FilesystemChunker)`, registered as `mail`.
- **Rationale**: the folder walk, ignore/include rules, size cap, report and
  pruning all come from the framework; the composite picks the chunker up from
  the registry and dispatches by MIME type like `pdf` or `text`.
- **Alternatives**: a pre-conversion script (rejected: it bypasses the walk,
  the report and incremental reuse), delegating to docling (rejected: docling
  reads only `.eml`, not mbox, Maildir or `.msg`).

## 2. Addressing: `.eml`, Maildir, mbox, `.msg`

- **Decision**: `message/rfc822` (`.eml`), `application/mbox` (`.mbox`, `.mbx`),
  Maildir message files (`cur/`, `new/` of a directory that has `tmp/`),
  extension-less mbox detected by a leading `From ` line, and
  `application/vnd.ms-outlook` (`.msg`, mapped at import time).
- **Rationale**: MIME matching alone misses Maildir (no suffix) and
  Thunderbird-style `Inbox` files (no suffix). Detection stays cheap: a suffix
  check, a cached Maildir parent check, and one 5-byte read for suffix-less
  files.
- **Alternatives**: claiming every file named `Inbox`/`Sent` (rejected: blind
  to renamed archives), putting mail suffixes in `DEFAULT_TEXT_EXTENSIONS`
  (rejected: the text cap and NUL sniff would then skip real mboxes).

## 3. mbox reading

- **Decision**: `mailbox.mbox(path, create=False)`, one message read at a time
  with `get_bytes(key)` then `email.message_from_bytes(..., policy=default)`.
- **Rationale**: stdlib, handles `From ` escaping and the file's table of
  contents; streaming keeps memory bounded on a multi-GB archive.
- **Alternatives**: splitting the file by hand on `From ` (rejected: escaping
  rules and `Content-Length` variants), reading the whole file (rejected:
  memory).

## 4. Outlook `.msg`

- **Decision**: `python-oxmsg` (import `oxmsg`) as a core dependency;
  normalize to `email.message.EmailMessage`.
- **Rationale**: MIT, pure Python over `olefile`, small, exposes headers,
  bodies and attachments. Normalizing gives one body/attachment code path for
  `.eml`, mbox, Maildir and `.msg`.
- **Alternatives**: `extract-msg` (GPL-3, rejected for an MIT project unless
  RTF fidelity is later required), `msg-parser` (less maintained), Aspose
  (commercial), PST libraries (out of scope).
- **Missing dependency**: `handles()` raises an actionable error for a `.msg` when
  `oxmsg` cannot be imported; the walk calls `handles()` outside its per-file
  guard, so the run stops instead of silently skipping the file.

## 5. .msg fixture

- **Decision**: take one small `.msg` sample from the MIT-licensed
  `python-oxmsg` test data, strip it of personal data, and record the
  provenance next to the fixture.
- **Rationale**: a valid `.msg` is a binary CFB container; no library in the
  dependency set can write one, and hand-writing CFB is not worth it.
- **Alternatives**: a fake `oxmsg` module in tests only (kept as an extra unit
  test for the error path, but it does not exercise the real parser), deriving
  a `.msg` from Outlook (not available in CI).

## 6. Body selection

- **Decision**: walk parts; keep `text/plain`; convert `text/html` with a small
  stdlib `HTMLParser` when no plain part exists; `multipart/alternative` is
  resolved in favor of plain; `message/rfc822` parts recurse with a depth cap.
- **Rationale**: most mail carries both renditions; indexing both duplicates
  content and pollutes the ranking. The conversion is local and dependency-free.
- **Alternatives**: pulling docling or markitdown just for HTML (rejected:
  heavy for a text extraction), indexing raw HTML (rejected: tags pollute
  tokenization and embeddings).

## 7. Envelope metadata

- **Decision**: a `mail` metadata group: `from`, `from_name`, `to`, `cc`,
  `date` (ISO 8601), `subject`, `message_id`, `in_reply_to`, `references`,
  `key`, `part` (`body`/`attachment`), and `attachment: {index, name, mime,
  size, indexed, page?, section_path?}` on attachment chunks. `document.title`
  carries the subject.
- **Rationale**: `document`, `section` and `skos` are reserved; `mail.*` is
  filterable with the existing dotted-path filters, and arrays (`to`, `cc`)
  work as set attributes. `document.path` is rewritten by the walk to the mail
  file, so message identity lives in `mail.key`/`mail.message_id`, not in
  `document.path`.
- **Alternatives**: `document.path` per message (rejected: the base walk
  overwrites it), top-level keys `from`/`to` (rejected: collision with ordinary
  metadata and no namespace).

## 8. Stable chunk ids

- **Decision**: `_message_key` = sanitized `Message-ID`, else a short hash of
  date + sender + subject + byte offset; duplicate ids within one archive are
  disambiguated with a hash of the raw message. Chunk id =
  `{source}#{key}:{part}[:a{index}]:{local}` where `local` is the position
  within the message part and `position` remains monotonically increasing
  across the whole source.
- **Rationale**: appending a message to an mbox must not renumber earlier
  messages (the current `{source}:{position}` scheme would). `position` stays
  global so fragment ranks and document reassembly stay in reading order.
- **Alternatives**: positional ids (rejected: unstable), message-id only
  (rejected: missing or duplicated ids), `mail.local` in metadata (rejected as
  noise; `MailChunker` keeps a pending map from global position to stable id).

## 9. Attachment delegation

- **Decision**: resolve the registered filesystem chunkers once per run (a
  shared helper also used by the composite factory), pick the first that
  `handles` the extracted temp file, call its `chunk_file` directly, then
  rebase `source`, `document.path`, ids and attachment metadata. Never go
  through the composite. `MailChunker.begin_indexing`/`end_indexing` call the
  members' hooks (all no-ops except the PDF OCR engine, which is lazy and
  idempotent). Reuse `max_file_bytes` per attachment, cap the part count and
  the `message/rfc822` recursion. `attachments=off|supported|pdf+md` (default
  `supported`) controls content indexing; names are always recorded.
- **Rationale**: the composite's `_chunk_id` depends on a single active member
  and the walk rewrites ids, so nested use is unsafe. One source per mail file
  keeps `kb_documents`, fragments, reassembly and global pruning intact.
- **Alternatives**: materializing attachments as files in the indexed folder
  (rejected: double indexing, pollution), synthetic sources (rejected: breaks
  include/ignore matching and staleness), separate documents in the store
  (rejected: no embedding saving thanks to etag reuse, and it breaks
  source-based reassembly).

## 10. Malformed messages

- **Decision**: per-message `try/except`: log a warning, count the message as
  unreadable, continue with the next one.
- **Rationale**: matches the walk's policy for an unreadable file; an archive
  with one corrupt message must still index.

## 11. Size cap and binary sniff

- **Decision**: claim mail files by MIME/context, not through the text
  extensions, so `_textual()` is false and the 5 MiB cap and NUL sniff do not
  apply. Per-attachment limits are enforced by the mail chunker itself.
- **Rationale**: a real mbox is far above 5 MiB and may contain binary parts.

## 12. Manifest option

- **Decision**: add `chunking.attachments` (default `supported`) validated
  like the other chunking keys, and pass it through `ChunkingConfig.spec()`.
- **Rationale**: users configure chunking through the manifest; a variant that
  cannot be set there would be half-exposed.
