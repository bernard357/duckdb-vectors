---
sidebar_label: SKOS concepts
description: "A reviewed concept scheme of the collection, with synonyms and broader concepts put next to each chunk: when to use it, how to assess it, and what is known of its effect."
---
# SKOS concepts

A chunk that says "DuckDB" does not say "database", and a question about databases misses it. A concept scheme lists the concepts of the collection, their synonyms and which concept is broader than which. `annotate` finds the concepts in each section, and a projection puts their labels next to the chunk. This page says when to use a scheme, how to draft one from the pages, and what is known of its effect. The [annotations hub](annotations-workbook) compares it with the other methods.

## How do SKOS concepts work?

The scheme is a [SKOS](https://www.w3.org/TR/skos-reference/) file, `.skos.ttl`, at the root of the pages. `annotate` matches the preferred, alternative and hidden labels of each concept in each section, with no model, and writes the concepts found under `skos.subject` in the sidematter. `index` resolves them into the reserved `skos` key: `labels` holds the labels of the concepts, and `broader`, `narrower` and `related` the labels one step away. A projection reads them like any tag:

```yaml
prefix:
  fields:
    - "concepts: $.skos.labels[*]"
suffix:
  fields:
    - "broader: $.skos.broader[*]"
bm25: true
```

The keyword index and the embedding then see "database" next to a chunk that only says "DuckDB". `index` also writes the concept graph to three tables, and `duckdb-vectors graph` draws it as Mermaid or Turtle. SKOS needs the `skos` extra: `pip install "duckdb-vectors[skos]"`.

## When should I use them?

- Searchers use a broader term, or a synonym, that the pages never write: "database" for "DuckDB", "refund" for "chargeback".
- The domain already has a thesaurus or a taxonomy that people agree on.
- You want a graph of the collection, to see which pages talk about which concept.

Do not use a scheme as a list of every word in the pages. A concept that annotates every page tells the search nothing; that is why the proposal is bounded.

## How do I assess the pages?

A scheme written from memory either matches nothing or reflects what its author believes the pages say. `assess-skos` reads the pages instead, and proposes a draft:

```shell
$ duckdb-vectors assess-skos --name cedar
Proposed 18 concepts from 42 pages; 3 pages match no concept; 6 aliases folded
wrote pages/.skos.ttl
wrote pages/.skos.yaml
```

- __Candidates__ come from the front matter, the page titles, the headings, the bold terms and the link texts, each with the pages it covers. Case variants fold into one label and plurals into its aliases.
- __Spread__ is counted in pages, or in sections when the collection has fewer than 30 pages, as for [topics](topics-workbook#how-do-i-assess-the-pages).
- __Broader__ comes from the heading above the candidate.
- __Curated topics come first.__ When the pages have a curated `.topics.yaml`, or `topics.scheme` in the manifest, each topic becomes a concept with its id, aliases and description, and none is cut to the bound. Only the hierarchy is left to add.
- __The language__ of the labels is that of the pages, from their front matter or their frequent words, unless `--language` names it. Ids fold accents into plain letters.
- __The bound__ is 20 concepts and a depth of three. A heading that opens more than a share of the pages, such as "Next steps", is page furniture and is dropped.
- __The report__ names the pages that match no concept. They are the gaps in the scheme.
- __Nothing is replaced.__ An existing `.skos.ttl` is printed, never overwritten, without `--force`; `--dry-run` only prints.

`.skos.yaml` holds the policy the scheme is checked against: namespace, language, required properties, allowed relations, maximum depth.

## Who reviews the proposal?

A person, before `annotate` runs. The proposal is a draft: it does not know which candidates are subjects and which are accidents of the layout.

1. Drop the candidates that name the furniture of the pages rather than their subject.
2. Merge the candidates that mean the same thing, and keep the others as alternative labels.
3. Rewrite every definition.
4. Add the synonyms that searchers use and the pages do not; take them from the search log when you have one.
5. Run `duckdb-vectors assess-skos --check`. It exits with status 1 on a finding, such as a cycle of `broader` or a tree deeper than the policy, so it fits a CI job. In this repository, `make lint-skos` runs it on `documentation/`.

The reference questions must exist, with a frozen split, before this review. Otherwise the scheme is tuned to the test.

## How do I annotate and project?

The [SKOS procedure](organize-concepts-with-skos-procedure) is the canonical sequence: assess, write the concepts, annotate, project, measure, draw the graph. In short:

1. `duckdb-vectors annotate` writes `skos.subject` for every section.
2. Add the projection to the manifest, or to a scenario manifest, and run `index`.
3. `duckdb-vectors graph` draws the concepts and the pages linked to each.
4. `annotate --check` lists the pages whose subjects no longer match the scheme.
5. `assess-skos --check` warns about a concept that tags more than a quarter of the sections. List it under `projection.exclude` of `.skos.yaml`: it stays a subject, and its label never reaches the embeddings.

The repository ships two scenarios: `skos-labels.yaml`, the labels before the chunk, and `skos-hierarchy.yaml`, which adds the broader and narrower labels after it. The annotation skill writes them for a campaign.

## What gain can you expect?

__A loss, on the one book where it was measured.__ Issue #119 scored the two SKOS projections once on the test split of *Homo sapiens var. hortus*, a French book of 360 sections, each against the index without it. A person who knows the book curated the scheme first: 32 concepts in a hierarchy of depth 3, with six concepts that tag more than a quarter of the sections kept out of the embeddings. Pass@10, hybrid search, on the 337 test questions of the reference set `92a5108879726846`, with Holm over the two tests of each embedder:

| Embedder | Scenario | Failure@10 of the baseline | Gain | 95% interval | Verdict |
| --- | --- | --- | --- | --- | --- |
| potion-256 | `skos-labels` | 0.265 | -0.018 | [-0.038, +0.002] | No effect shown |
| potion-256 | `skos-hierarchy` | 0.265 | -0.023 | [-0.043, -0.002] | Not shown after correction |
| mpnet-768 | `skos-labels` | 0.393 | -0.032 | [-0.061, -0.003] | Counted loss |
| mpnet-768 | `skos-hierarchy` | 0.393 | -0.038 | [-0.068, -0.009] | Counted loss |

No interval reaches a gain of +0.003. The loss is largest on the 56 contextual questions with mpnet, -0.091 [-0.176, -0.010] for the hierarchy, where a concept label was meant to help. A label such as "Climat" or "Cycle du carbone" names what a section is about, but the questions of this book name what it says, and the label takes room in a chunk that an embedder of 128 or 256 tokens reads in part. The dev split, 174 questions, pointed the same way before the test run, with a scheme proposed by `assess-skos` and with the curated one: curation cut the loss with mpnet from -0.092 to -0.064, and did not turn it into a gain.

These questions were scored on test before, by #103 and #110, so this run is one more family of tests on the same split. The result files are in the work folder of the book, under `annotations/results/skos/`. One book is not every corpus: a scheme may still help where queries use a synonym or a broader term that the pages lack, which these questions seldom do. Keep a SKOS projection only after a campaign on your own questions shows a gain, as the [evaluation workbook](evaluation-workbook) explains. The scheme stays useful without the projection, to annotate, to filter in SQL and to draw the graph.

## What does it cost?

| Item | Cost |
| --- | --- |
| Model calls | None |
| Assess | Seconds; the review takes a person an hour or two for 20 concepts |
| Upkeep | Review every change of the scheme like code; `annotate` and `index` re-embed only the chunks whose projected text changed |
| Time to embed | Not measured |

## What are the limits?

- __Labels must be written.__ A concept matches only where one of its labels appears in the section, whole word, case ignored. A concept the pages imply but never name is not found.
- __`related` brings noise.__ Association is not hierarchy; leave it out of the projection at first.
- __One language per projection.__ The policy names the language of the labels that are projected.
- __Extra dependency.__ Without the `skos` extra, `assess-skos` exits with status 1 and names the install command.

## Next steps

- Follow the [SKOS procedure](organize-concepts-with-skos-procedure).
- Compare with a flat list on the [topics page](topics-workbook).
- Measure the two scenarios with the [evaluation workbook](evaluation-workbook).
