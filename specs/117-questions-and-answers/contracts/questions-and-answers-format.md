# Contract: `.questions-and-answers.yaml`

Location: the root of the `pages` folder of the manifest. Version 2 of the reference set of #110; the [data model](../data-model.md) gives the rules of each field.

```yaml
# Questions and answers of HSVH-3.0.2; digest 3f1c…
# Score them with `duckdb-vectors evaluate-retrieval` or `evaluate-campaign`.
version: 2
corpus: HSVH-3.0.2
licence: CC-BY-NC-SA-4.0
provenance:
  verified_by: Bernard Paques
  quoted_from: {source: reference-set.yaml, digest: 92a51088…, chunker: composite}
strata: [contextual, footnote, local]
split: {dev_share: 0.35, seed: 7}
questions:
- id: local-b891880e6d
  question: Quels sont les effets de la biodiversité sur les services écosystémiques de régulation?
  answer: Les effets de la biodiversité sont clairement positifs sur les services de régulation et de support.
  stratum: local
  source: 14-13-services-ecosystemiques-au-potager.md
  split: test
  valid: true
  evidence:
  - page: 14-13-services-ecosystemiques-au-potager.md
    quote: Les effets de la biodiversité sont clairement positifs sur les services de régulation et de support.
    grade: 2
```

## Guarantees

- Loading applies every check of version 1 (FR-051 of #110), and refuses a blank quote or an evidence item that mixes `chunk` with `page` and `quote`.
- The digest ignores order, comments, licence and provenance; it changes with any page, quote or grade.
- Writing the same input twice gives the same bytes.
- A version 1 file is still accepted wherever a reference set is, and scored by chunk id.
