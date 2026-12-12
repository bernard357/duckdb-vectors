# Contract: commands

Every question command accepts `--file`, defaulting to `.questions-and-answers.yaml` at the root of the pages. `generate-questions` and `review-questions` also accept `--manifest` to locate the knowledge base.

## generate-questions

```text
duckdb-vectors generate-questions --file FILE [--manifest FILE]
```

- Reads the knowledge base and the existing file (or an empty stream).
- Appends one document per new question, with its answer, initial evidence quotes and hash.
- Skips a candidate whose normalized question already exists.
- Writes nothing else: no id, split or agent grade.
- Exit 0 on success, 2 on an unreadable knowledge base or file.

## review-questions

```text
duckdb-vectors review-questions --file FILE [--manifest FILE] [--dev-share 0.3] [--seed 0] [--stale] [--model SPEC]
```

For each document, in this order:

1. If `hash` is missing, compute it and keep the evidence.
2. If `hash` differs, drop the evidence, recompute the hash and recreate the evidence.
3. With `--stale`, if a golden quote is no longer in the pages, drop the evidence, recreate it and refresh the hash.
4. If the evidence list is empty, suggest quotes from the knowledge base.
5. For each evidence without an `agent` grade, grade it.
6. If `id` is missing, generate and write it.
7. If `split` is missing, assign it from the first evidence page or the id.

Existing values are never changed. Without a model, it fills the hash, id and split but does not drop evidence it cannot recreate; it reports the stale hashes and exits 2. A second run writes the same bytes. Exit 0 on success.

## hash-questions

```text
duckdb-vectors hash-questions --file FILE [--check]
```

- Recomputes `hash` for documents where it is missing or stale, rewriting only the `hash:` line.
- Prints the id and question text of each rehashed document.
- `--check`: writes nothing, exits 1 when at least one hash is stale, 0 otherwise.
- Exit 0 after a successful write.

## lint-questions

```text
duckdb-vectors lint-questions --file FILE [--output text|json]
```

Checks every rule of the file contract: documents, unique ids, id and split presence, hash alignment, quote presence in the knowledge base, grade channels and values, golden evidence. Exits 1 on any error, 0 when clean. Reports a missing hash as "run review-questions or hash-questions" and a stale hash as "question changed; run review-questions".

## Migration

```text
uv run python -m scripts.migrate_questions_and_answers --file FILE [--channel human|agent] [--dry-run]
```

- Reads a legacy single-document file with its private reader.
- Keeps id, split, page and quote; maps `grade` to the chosen channel (default `agent`); drops the envelope; computes the hash; writes the multi-document stream.
- Refuses a version 1 file and an already migrated file.
- `--dry-run` writes nothing.
- Exit 0 written, 1 already migrated and kept, 2 a source that cannot be converted.
