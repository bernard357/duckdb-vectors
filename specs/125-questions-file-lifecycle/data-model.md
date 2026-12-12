# Data Model: Questions File Lifecycle

## File

`.questions-and-answers.yaml` at the root of a knowledge base's pages. It is a multi-document YAML stream; each non-empty document is one question record, in file order. There is no envelope document. A document made only of comments is ignored on read and preserved on write.

## QuestionRecord

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `id` | string | after review | unique in the file; `q-` plus 12 lowercase hex; generated when missing |
| `question` | string | yes | non-empty; the text users type |
| `hash` | string | after review | 12 lowercase hex; `content_hash(question, quotes)` |
| `answer` | string | no | reference answer, default `""`; never hashed |
| `split` | `dev` or `test` | after review | assigned when missing, never moved; excluded from the hash |
| `evidence` | list of Evidence | no | at least one golden quote once reviewed |

Extra fields are refused by the Pydantic model (`extra="forbid"`).

## Evidence

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `page` | string | no | when set, must be a page of the knowledge base; excluded from the hash |
| `quote` | string | yes | non-empty, normalized for matching and hashing |
| `grades` | mapping channel -> int | yes | one entry per grading channel; values 0, 1 or 2; channels `agent` and `human` are known. An empty mapping loads (an intermediate file) and `lint-questions` reports it |

## Grading channels

- `agent`: a grade from a model.
- `human`: a grade from a person.
- The effective grade is `human` when present, else `agent`; a `--grades` option forces `human`, `agent` or `effective`.
- A *golden* quote has an effective grade of 1 or more.

## ReferenceSet (in memory)

| Member | Type | Rules |
| --- | --- | --- |
| `questions` | list of QuestionRecord | at least one after `check()` |

Methods: `load_reference_set(path)`, `dump_reference_set(reference, path)`, `ReferenceSet.check()`, `ReferenceSet.digest()`, `content_hash(question, quotes)`.

## Derived values

| Value | Definition | Used by |
| --- | --- | --- |
| `hash` | `sha256(normalize(question) + NUL + NUL.join(sorted(normalize(q) for q in quotes)))[:12]` | review, hash-questions, lint |
| `split` | `assign_split(first evidence page or id, dev_share, seed)` | review, evaluate selection |
| `digest` | SHA-256 over canonical records (id, question, answer, split, evidence page/quote/effective grade), sorted by id | result files, campaign.json, file header |
| `split_digest` | SHA-256 over sorted `id=split` pairs, 16 hex | reports |

## Lifecycle

```text
generate-questions   -> record with question, answer?, evidence quotes, hash
human edit           -> any field; hash may become stale
review-questions     -> hash refreshed; evidence filled or regenerated on a stale hash;
                        agent grades where missing; id and split filled
hash-questions       -> hash only, after a cosmetic edit
lint-questions       -> no write; reports stale hashes, stale quotes, missing id/split, bad grades
```

## Validation rules

1. The stream holds at least one question.
2. Ids are unique; a duplicate is refused naming the id.
3. Each document is a mapping; a non-mapping is refused with its 1-based index.
4. `split` is `dev` or `test`.
5. `hash` equals the current question and quotes.
6. Every evidence quote is still in the knowledge base: in its page when `page` is set, anywhere otherwise.
7. Every grade channel is known and every grade is 0, 1 or 2.
8. Every question has at least one golden quote before it is scored.
9. A legacy single-document file is refused with a message pointing to the migration.
10. A version 1 file (chunk-id evidence) is refused by the migration and no longer read at runtime.

## Edge cases

- Empty stream or comments only: refused as holding no question.
- A quote that matches no chunk: unreachable under the chunking, left out of the score and reported.
- A quote absent from the knowledge base: stale, lint fails.
- A stale hash with no model available: review reports it and exits non-zero without dropping evidence; `hash-questions` is the explicit override.
- A quote found on several pages with no `page`: one group holding every matching chunk.
- An unknown grading channel or a grade outside 0-2: refused.
