# Data model: Questions and answers that travel with the pages

All classes are Pydantic v2 models in `src/duckdb_vectors/evaluation/reference.py`, extended from #110. Field names are the YAML keys of the [file format](contracts/questions-and-answers-format.md).

## ReferenceSet

| Field | Type | Rule |
| --- | --- | --- |
| `version` | `1` or `2` | 2 for quoted evidence; every evidence item must match the version |
| `corpus` | str | name of the knowledge base |
| `licence` | str | required, not blank |
| `provenance` | dict | free; not in the digest; the conversion script adds `quoted_from` (source file or work folder, its digest, chunker spec) |
| `strata` | list[str] | every question's stratum must be declared |
| `split` | dict | `dev_share`, `seed`; carried over, never recomputed |
| `questions` | list[ReferenceQuestion] | at least one, unique ids |

`digest()`: SHA-256 over corpus, strata, split rule and the canonical questions, sorted by id. Version 1 digests do not change.

## ReferenceQuestion

Unchanged from #110: `id`, `question`, `answer`, `stratum`, `source`, `split` (`dev` or `test`), `valid` (true or false, never blank), `evidence`, `alternatives` (version 1 only). A valid question needs at least one evidence item graded 1 or more.

## Evidence

| Field | Version 1 | Version 2 |
| --- | --- | --- |
| `chunk` | required | absent |
| `page` | absent | required: path relative to the pages root, as `Chunk.source` |
| `quote` | absent | required, not blank after normalization |
| `grade` | 0, 1 or 2 | 0, 1 or 2 |

Golden: `grade >= 1`. Canonical form: `(chunk, grade)` in version 1, `(page, normalize(quote), grade)` in version 2.

## Resolved question (in memory, per run)

Built from a version 2 question and the chunks of the current chunking; becomes an `Item` of `evaluation/validation.py`.

| Item field | Value |
| --- | --- |
| `alternatives` | one group per golden quote: ids of the chunks of its page that match it |
| `golden` | empty |
| `grades` | chunk id → highest grade among the quotes it matches |
| `pooled` | every chunk id in the groups |

## Exclusions (per run)

```text
question ──(quote not in page body, or page gone)──▶ stale        (any chunking)
question ──(a golden quote matches no chunk)──────▶ unreachable  (this chunking)
question ──(otherwise)────────────────────────────▶ scored
```

Stale is tested first; a stale question is not tested for reachability. Both lists go to the result file under `excluded`.

## Conversion summary

| Key | Meaning |
| --- | --- |
| `questions` | questions written |
| `quotes` | golden quotes written |
| `fallback` | quotes kept as the first sentences, for review, with question ids |
| `inside_matches` | chunk–quote matches by the inside rule on the source chunking |
| `stale` | ids of questions stale against the folder of the output file |
| `digest` | digest of the written file |
