---
sidebar_label: Retrieval annotations
description: "Which retrieval annotation to try for which symptom, what it costs, what it was measured to give, and the path from a vocabulary to a measured decision."
---
# Retrieval annotations

A chunk cut from its page loses what the page said around it: the product, the chapter, the concept. A retrieval annotation puts some of that back, next to the chunk, before it is embedded. This page compares the five annotations that `duckdb-vectors` writes, says which symptom each one answers, and gives the path from a folder of pages to a decision measured on your own questions.

## What is a retrieval annotation?

An annotation is a value that `duckdb-vectors annotate` writes for each section of a page, in the sidematter file next to it, or that a person writes in the front matter. It changes nothing on its own. A projection, declared in the manifest, puts the values you choose before the chunk text (the prefix), after it (the suffix), and in the keyword index (`bm25: true`). The [tags reference](tags-reference) defines a tag, a prefix, a suffix and sidematter once; this page and its children never redefine them.

| Term | Meaning here |
| --- | --- |
| Annotation | A value written for a section, by `annotate` or a person, kept apart from the page text |
| Tag | An annotation that a projection reads, as `label: $.path` |
| Prefix, suffix | Where a projection puts the tags: before or after the chunk text, in the embedding |
| Tagged retrieval | Search over chunks embedded with their tags |
| Vocabulary | The list of labels a collection is described with: a SKOS scheme or a topic list |

## Which annotations exist?

There are two kinds. Three methods read only the pages, and need nothing prepared. Two match the pages against a vocabulary of the collection, which must exist, and be reviewed by a person, before `annotate` runs.

| Method | Kind | Uses a model? | Stored under | Projection example | Page |
| --- | --- | --- | --- | --- | --- |
| Section context | Page-derived | Yes, once per page | `context` | `context: $.context` | [Model contexts](model-context-workbook) |
| Breadcrumbs | Page-derived | No | `breadcrumbs` | `breadcrumbs: $.breadcrumbs` | [Breadcrumbs](breadcrumbs-workbook) |
| Notes | Page-derived | No | `notes` | `notes: $.notes` | [Notes](notes-workbook) |
| SKOS concepts | Collection-derived | No | `skos.subject`, resolved into `skos` | `concepts: $.skos.labels[*]` | [SKOS concepts](skos-concepts-workbook) |
| Topics | Collection-derived | No | `topics` | `topics: $.topics[*]` | [Topics](topics-workbook) |

Two other keys, `document.title` and `document.locator` (with the deprecated `document.path`), are added by every chunker. They are not annotations, and the [tags reference](tags-reference#which-keys-are-reserved) covers them; the measurements of the title are on the [breadcrumbs page](breadcrumbs-workbook#what-gain-can-you-expect).

## Which annotation for which symptom?

Read the failing hits first, as the [troubleshooting procedure](troubleshoot-retrieval-procedure) explains, and name the symptom. Then start with the cheapest method that answers it.

| Symptom | First method to try | Cost | Evidence | Page |
| --- | --- | --- | --- | --- |
| The right kind of passage, from the wrong page or product | Breadcrumbs, then a section context | None; then one model call per page | Measured on 4 corpora; context on 3 | [Breadcrumbs](breadcrumbs-workbook), [model contexts](model-context-workbook) |
| A short section that only makes sense with its page | Section context | One model call per page, 17% to 21% more time to embed | Measured: 4 of 6 tests help | [Model contexts](model-context-workbook) |
| The answer sits in a footnote | Notes | None | No gain on one book, with two embedders | [Notes](notes-workbook) |
| Queries use a broader or a synonym term the page never says | SKOS concepts | A curated scheme | A loss on one book, counted with mpnet | [SKOS concepts](skos-concepts-workbook) |
| Queries name a theme that spans many pages | Topics | A curated list of 20 topics, at most 50 | No gain on one book; native page tags as a proxy | [Topics](topics-workbook) |

Every method is now measured on at least one corpus, and none helps everywhere: a gain or a loss on one book does not carry to your pages, so measure a method before you keep it.

## Which files hold a vocabulary?

The two collection-derived methods read dot files at the root of the pages. The dot keeps them out of the page list, the index and the Markdown lint, with no ignore rule, and they travel with the pages.

| File | Holds | Written by | Read by |
| --- | --- | --- | --- |
| `.skos.ttl` | The SKOS concept scheme, the only source of labels | `assess-skos` drafts it, a person curates it | `annotate`, `index`, `graph` |
| `.skos.yaml` | The policy: namespace, language, required properties, relations, depth | `assess-skos` | `annotate`, `assess-skos --check` |
| `.topics.yaml` | The bounded topic list: id, label, aliases, description | `assess-topics` drafts it, a person curates it | `annotate`, `index`, `assess-topics --check` |

The `skos.scheme` and `topics.scheme` keys of the [manifest](manifest-reference) override the convention when a collection keeps a file elsewhere.

## In which order do the phases run?

```mermaid
flowchart LR
    Q[Reference questions<br/>and frozen split] --> A[assess-skos<br/>assess-topics]
    A --> R{Person reviews<br/>the vocabulary}
    R --> N[annotate]
    Q --> N
    N --> I[index]
    I --> E[evaluate-campaign]
```

1. __Questions first.__ Write or import the reference questions, judge them and freeze the split before any vocabulary exists, so the vocabulary cannot shape the test. The [evaluation workbook](evaluation-workbook) says why.
2. __Assess,__ only for SKOS and topics. `assess-skos` and `assess-topics` read the pages and propose a bounded vocabulary, with no model, and report the pages that match nothing. An existing file is printed, never replaced, without `--force`.
3. __Review.__ A person rewrites the descriptions, merges or drops candidates, and checks the result with `--check`.
4. __Annotate.__ `annotate` writes the breadcrumbs, notes, concept subjects and topics to the sidematter with no model, and the contexts too when `annotation.model` is set. `--no-context` skips the contexts and the model.
5. __Index__ with the projection under test.
6. __Evaluate.__ `evaluate-campaign` scores every scenario against one baseline, on one reference set, with one correction.

## What is the progressive path?

Each step is a stopping point. Stop when the measured gain is enough.

1. __Project what you already have.__ Breadcrumbs and the title cost nothing. Follow the [projection procedure](project-tags-in-embeddings-procedure).
2. __Measure.__ Build the questions once with the [evaluation procedure](evaluate-retrieval-procedure), and keep them as `.questions-and-answers.yaml` at the root of the pages.
3. __Write a section context__ when the pages carry little metadata. Follow the [generation procedure](generate-contextual-tags-procedure).
4. __Add a vocabulary__ when queries use words that the pages do not: [SKOS concepts](skos-concepts-workbook) for synonyms and hierarchy, [topics](topics-workbook) for a flat list of themes.
5. __Run a campaign__ over every scenario that you consider, as the [evaluation workbook](evaluation-workbook#how-does-a-campaign-run) explains, and keep only what counts.

## Which skills automate it?

Two agent skills ship in the repository, and both link back here instead of repeating it:

- `skills/annotate-duckdb-vectors/` assesses a folder, reports the candidates for review, runs `annotate`, checks the coverage and writes the scenario manifests.
- `skills/evaluate-duckdb-vectors/` validates a reference set, runs a campaign and prints the gains with their intervals and provenance.

The [skills procedure](setup-skills-search-procedure) shows how to give an agent the skills of a folder.

## Next steps

- Pick a method page from the table above, and follow its procedure.
- Read the [evaluation workbook](evaluation-workbook) before you trust a gain.
- Look up the projection syntax in the [tags reference](tags-reference).
- Browse a whole archive with [document clustering](document-clustering-workbook), which groups documents by similarity instead of projecting values into each chunk.
