# Contract: `MailChunker`

The public surface other code and users rely on.

## Chunker spec

| Spec | Effect |
| --- | --- |
| `mail` | default: attachments of supported types are indexed |
| `mail:attachments=off` | no attachment content; names/types/sizes still recorded |
| `mail:attachments=supported` | same as the default |
| `mail:attachments=pdf+md` | only the listed MIME types or suffixes are content-indexed |

Manifest equivalent: `chunking.attachments` (string, default `supported`).

## Claims

`handles(path)` is true for:

- `.eml` (`message/rfc822`)
- `.mbox`, `.mbx` (`application/mbox`)
- a message file under `cur/` or `new/` of a Maildir
- an extension-less file whose first line starts with `From `
- `.msg` (`application/vnd.ms-outlook`), when `oxmsg` is importable

It is false for sidematter files, Maildir bookkeeping files
(`dovecot-uidlist`, `subscriptions`, `maildirfolder`, ...), `tmp/`, PST and OST.

A `.msg` when `oxmsg` is not importable raises `MailSupportError` with a
message naming `duckdb-vectors[mail]`.

## Emitted chunks

- `source`: the walked mail file (set by the framework).
- `title`: the decoded subject.
- `metadata.mail`: the envelope group described in
  [data-model.md](../data-model.md).
- `metadata.document.title`: the subject, or `subject - attachment name` for
  attachment chunks.
- `chunk_id`: `{source}#{key}:{part}:{local}` (see data-model.md).

## Guarantees

1. One message yields at least one chunk unless it is empty or unreadable, and
   every chunk of a message carries the same `mail.key`.
2. The ids of earlier messages do not change when a message is appended to an
   archive.
3. No attachment is silently dropped: every attachment yields at least one
   metadata-bearing chunk or is listed on the message's body chunks. (It is
   listed in `mail.attachment` of the message's chunks; attachments with no
   indexable content produce no chunk of their own only when the message has
   no body either, in which case a metadata-only chunk is emitted.)
4. A malformed message never aborts the walk.
5. No network access.
