# Contract: `.questions-and-answers.yaml`

Location: the root of the `pages` folder of a knowledge base. One YAML document per question, separated by `---`. No metadata envelope.

```yaml
# One document per question. Comment a document out to set it aside.
id: q-7f3c9a1b2e4d
question: How soon must the on-call engineer acknowledge a page?
hash: 9f2a3c1b7d4e
answer: Within 5 minutes.
split: dev
evidence:
- page: incident-response.md
  quote: The on-call engineer acknowledges a page within 5 minutes.
  grades: {agent: 2, human: 1}
---
id: q-91b0de4421a7
question: When does an incident need a written review?
hash: 4c2e8a1f9b3d
split: test
evidence:
- quote: A written review follows every incident that lasted longer than one hour.
  grades: {agent: 2}
```

## Guarantees

- Reading accepts both `---`-separated documents and a file that starts with comments before the first document; empty documents (a trailing `---`) are skipped.
- A single-document file with a `questions:` list is refused with a message pointing to the migration.
- Evidence with `chunk` instead of `page`/`quote` is refused: version 1 is no longer read.
- `page` is optional. Without it, a quote is matched against the whole knowledge base and all matching chunks form one group.
- `grades` holds at least one channel; the effective grade is `human` when present, else `agent`.
- `hash` covers the normalized question and the sorted normalized quotes only.
- Comments and commented-out documents survive every write.
- Writing the same input twice gives the same bytes.
- The set digest ignores order, comments, `hash` and the grading channel that produced the effective grade.

## Refused inputs

| Input | Message |
| --- | --- |
| Empty stream or comments only | the reference set holds no question |
| Non-mapping document | document {index} is not a mapping |
| Duplicate id | duplicate question id: {id} |
| Legacy single document | migrate it with `scripts/migrate_questions_and_answers.py` |
| Chunk-id evidence | version 1 is no longer read |
| Unknown grade channel or grade outside 0-2 | not a valid grade |
| Invalid question without golden evidence | valid but has no golden evidence |
