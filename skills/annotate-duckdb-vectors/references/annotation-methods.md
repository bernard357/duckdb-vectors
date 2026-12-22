# Annotation methods: the decision table

One page to pick a method. The figures and their intervals live on the method
pages of the documentation; this table only points at them.

| Method | Symptom it answers | Needs assess? | Model? | Cost | Evidence | Method page |
| --- | --- | --- | --- | --- | --- | --- |
| Breadcrumbs | Right kind of passage, wrong page or section | No | No | None; about 8% more time to embed | Measured on 4 corpora, 3 embedders: positive everywhere, counted on some, no default | [improve-retrieval-workbook](https://bernard357.github.io/duckdb-vectors/improve-retrieval-workbook) |
| Notes | The answer is in a footnote far from its call | No | No | None | No gain on one book with two embedders; the removed `attach` option gained +0.02 to +0.05, none counted | [project-tags-in-embeddings-procedure](https://bernard357.github.io/duckdb-vectors/project-tags-in-embeddings-procedure#what-about-footnotes) |
| Section context | Short sections that only make sense with their page | No | Yes, once per page | Model calls; 17% to 21% more time to embed | Measured: 4 of 6 tests help on 3 corpora; hurt on a French book with English contexts | [generate-contextual-tags-procedure](https://bernard357.github.io/duckdb-vectors/generate-contextual-tags-procedure) |
| Topics | Queries name a theme spread over many pages | Yes: `assess-topics` | No | A reviewed list of 20 topics, at most 50 | No gain on one book; native page tags as a proxy | [project-tags-in-embeddings-procedure](https://bernard357.github.io/duckdb-vectors/project-tags-in-embeddings-procedure#what-about-a-list-of-topics) |
| SKOS concepts | Queries use a synonym or a broader term the pages lack | Yes: `assess-skos` | No | A reviewed scheme of at most 20 concepts, depth 3; the `skos` extra | Measured on one French book: a loss with 2 embedders, counted with mpnet | [organize-concepts-with-skos-procedure](https://bernard357.github.io/duckdb-vectors/organize-concepts-with-skos-procedure) |

## Order of adoption

1. Breadcrumbs, and the title, `document.title`: free.
2. Notes, when the pages have footnotes: free.
3. A section context, when the pages carry little metadata.
4. Topics or SKOS, when the search log shows words the pages never use.

Stop at the first step that fixes the user's questions, measured with
`evaluate-duckdb-vectors`.

## The phase order

```text
reference questions + frozen split
  -> assess-topics / assess-skos   (topics and SKOS only)
  -> a person reviews the vocabulary
  -> annotate
  -> index, or evaluate-campaign with the scenarios
```

## Where each annotation is stored

| Method | Key in the sidematter entry of a section |
| --- | --- |
| Breadcrumbs | `breadcrumbs` |
| Notes | `notes` |
| Section context | `context` |
| Topics | `topics` (labels, not ids) |
| SKOS concepts | `skos.subject`, resolved by `index` into `skos.labels`, `skos.broader`, `skos.narrower`, `skos.related` |

A value in the front matter of a page wins over the sidematter.
