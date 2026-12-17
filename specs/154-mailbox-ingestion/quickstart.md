# Quickstart: validating mailbox ingestion

Runs end to end with the `hashing` embedder: no network, no model download.

## Prerequisites

```shell
make setup            # venv and dev tools
```

## Unit and feature tests

```shell
UV_NO_SYNC=1 uv run pytest tests/test_duckdb_vectors_chunkers_mail.py -q
```

Expected: all pass; the `.msg` fixture test is skipped when `python-oxmsg` is
not installed, and the missing-extra error is tested with a fake module.

## Index the mail fixtures

```shell
UV_NO_SYNC=1 uv run duckdb-vectors index fixtures/mail \
    --db tmp/mail.duckdb --backend hashing --recursive
```

Expected: a report with the files of `fixtures/mail/` (an mbox, a Maildir, an
`.eml` with an HTML part and a PDF attachment, a `.msg`), one document per
message, and no file skipped as oversized.

## Search a body

```shell
UV_NO_SYNC=1 uv run duckdb-vectors search "the quarterly budget is approved" \
    --db tmp/mail.duckdb --backend hashing
```

Expected: the message whose body contains that phrase comes back, with its
`mail.subject` and `mail.from` in the metadata.

## Filter on the sender

The CLI search has no attribute filter; query the stored attributes:

```shell
UV_NO_SYNC=1 uv run duckdb-vectors sql \
    "SELECT DISTINCT c.source, a.value AS sender
     FROM kb_annotations AS a JOIN chunks AS c USING (chunk_id)
     WHERE a.path = '\$.mail.from' AND a.value = 'alice@example.com'" \
    --db tmp/mail.duckdb
```

Expected: only the messages from that sender.

## Attachment checks

```shell
UV_NO_SYNC=1 uv run duckdb-vectors sql \
    "SELECT json_extract_string(metadata, '\$.mail.attachment.name') AS name,
            json_extract_string(metadata, '\$.mail.attachment.indexed') AS indexed
     FROM chunks
     WHERE json_extract_string(metadata, '\$.mail.part') = 'attachment'
     ORDER BY name" --db tmp/mail.duckdb
```

Expected: one row per attachment of the fixtures; the PDF is `indexed = true`,
the unsupported sample is `indexed = false` and still listed.

## Incremental check

```shell
# append one message to a copy of the mbox, then re-index
UV_NO_SYNC=1 uv run duckdb-vectors index tmp/mailbox-copy --db tmp/mail.duckdb \
    --backend hashing --recursive
```

Expected: only the new message's chunks are embedded; the ids of the earlier
messages are unchanged.

## Missing extra

```shell
UV_NO_SYNC=1 uv run duckdb-vectors index fixtures/mail --db tmp/no-extra.duckdb \
    --backend hashing
```

Expected, in an environment without `python-oxmsg`: the run stops with a
message naming `duckdb-vectors[mail]`, not a silent skip of the `.msg` file.
