# Data model: Mailbox ingestion

The feature adds no database schema. It defines what a mail chunk carries and
how its ids are built, in the existing `Chunk` model (`chunk_id`, `text`,
`source`, `position`, `title`, `metadata`, `etag`).

## Entities

### Mailbox

A walked file or directory that holds messages.

| Kind | Addressed by | Holds |
| --- | --- | --- |
| `.eml` file | `message/rfc822` | one message |
| mbox file | `application/mbox`, or a leading `From ` line | many messages |
| Maildir | a file under `cur/` or `new/` of a directory with `tmp/` | one message per file |
| `.msg` file | `application/vnd.ms-outlook` (`.msg` mapped at import) | one message |

### Message

One indexed document. Derived from an `email.message.EmailMessage` after
normalization (`.msg` is converted to an `EmailMessage`).

| Field | Where it lives | Notes |
| --- | --- | --- |
| key | `metadata.mail.key` | sanitized message id, or fallback hash |
| message id | `metadata.mail.message_id` | from `Message-ID`, may be absent |
| in reply to | `metadata.mail.in_reply_to` | from `In-Reply-To` |
| references | `metadata.mail.references` | list, from `References` |
| sender | `metadata.mail.from`, `metadata.mail.from_name` | address and display name |
| recipients | `metadata.mail.to`, `metadata.mail.cc` | lists of addresses |
| date | `metadata.mail.date` | ISO 8601, from `Date` |
| subject | `metadata.mail.subject`, `document.title`, `Chunk.title` | decoded |
| part | `metadata.mail.part` | `body` or `attachment` |

### Attachment

A MIME part of a message, never a separate `source`.

| Field | Where it lives | Notes |
| --- | --- | --- |
| index | `metadata.mail.attachment.index` | 0-based within the message |
| name | `metadata.mail.attachment.name` | filename, or a generated name |
| MIME type | `metadata.mail.attachment.mime` | declared, else guessed |
| size | `metadata.mail.attachment.size` | bytes |
| indexed | `metadata.mail.attachment.indexed` | true when content was chunked |
| page | `metadata.mail.attachment.page` | from the PDF sub-chunker |
| section | `metadata.mail.attachment.section_path` | from the Markdown sub-chunker |

## Chunk identity

```text
{source}#{key}:{part}:{local}          body
{source}#{key}:attachment:{i}:{local}  attachment i
```

- `source`: the walked file, assigned by `FilesystemChunker.chunk_folder`.
- `key`: `[A-Za-z0-9._@-]` from the message id, truncated with a hash when long;
  fallback `sha256(date|from|subject|offset)[:16]`; duplicates get
  `-{sha256(raw)[:8]}`.
- `part`: `body` or `attachment`.
- `i`: the attachment index.
- `local`: the chunk index within the part, starting at 0.

`Chunk.position` stays monotonic across the whole source so fragment ranks and
`inspect` reassembly read in order.

## Chunker variant

```text
mail
mail:attachments=off
mail:attachments=supported        # default
mail:attachments=pdf+md           # + separated MIME list, no comma
```

`attachments=off` indexes no attachment content but still records attachment
metadata. `supported` indexes every attachment whose MIME type a registered
chunker claims. A `+`-separated list restricts content indexing to those MIME
types (or filename suffixes).

## Errors

| Situation | Behavior |
| --- | --- |
| `.msg` found, `oxmsg` missing | `handles()` raises an actionable error naming the `mail` extra; the run stops |
| malformed message | warning, counted unreadable, other messages continue |
| unsupported attachment | metadata with `indexed: false`, never dropped |
| attachment over the size limit | metadata with `indexed: false`, never dropped |
| encrypted message | warning, counted unreadable |
| PST/OST | not claimed; documented export step |
