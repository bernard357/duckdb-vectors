---
sidebar_label: Browse by concept (SKOS)
description: "Keep a reviewed concept scheme with your pages, to browse them as a graph and filter them by concept. It does not improve the ranking."
---
# Browse and filter by concept with SKOS

__A concept scheme did not improve the ranking when we measured it. It made it worse.__ On the one book where we tested it, Pass@10 [fell by 0.018 to 0.038](#what-does-a-scheme-do-to-the-ranking). To find better passages, follow [the ladder](improve-retrieval-workbook) instead.

A scheme remains useful for three things: to draw the collection as a graph of concepts and pages, to filter the pages by concept, and to find the pages that speak about none. This procedure drafts a scheme from your pages, has a person review it, and uses it that way. The scheme is written in [SKOS](https://www.w3.org/TR/skos-reference/), the W3C standard for thesauri, so other tools can read it.

## What do you need?

- A knowledge base with a manifest; the [build procedure](build-knowledge-base-procedure) writes one.
- The `skos` extra, which brings the Turtle parser:

```shell
$ pip install 'duckdb-vectors[skos]'
```

- The definitions of tag, prefix and sidematter are in the [tags reference](tags-reference). This page does not repeat them.

## Step 1: assess the pages

Run `assess-skos` on the pages, before any annotation, so the scheme describes the collection you have rather than the one you expect:

```shell
$ duckdb-vectors assess-skos --name cedar
Proposed 18 concepts from 42 pages; 3 pages match no concept; 6 aliases folded
wrote pages/.skos.ttl
wrote pages/.skos.yaml
set skos.scheme in ./.duckdb-vectors.yaml
```

The proposal reads the front matter, the page titles, the headings, the bold terms and the link texts. Each candidate carries the pages it covers, case variants fold into its label and plurals into its aliases, and `broader` comes from the heading above it. The proposal calls no model, gives the same result on every run, and stops at 20 concepts and a depth of three. It writes two files at the root of the pages, so the scheme travels with them:

- `.skos.ttl`, the concept scheme, with the namespace `urn:local:cedar:`. It is the only source of labels.
- `.skos.yaml`, the policy that the scheme is checked against: the namespace, the language of the labels to project, the properties every concept must have, the relations it may use, and the deepest level of the tree.

The labels carry the language of the pages: the `lang` or `language` key of their front matter, else the language whose frequent words they use most, English, French, German or Spanish. Pass `--language fr` to set it. Concept ids keep plain letters, so `Maïs` becomes `kb:mais`.

If you already [curated topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics) for these pages, `assess-skos` starts from them instead of the pages: each topic becomes a concept with its id, its aliases as alternative labels and its description as definition. Your review is then the hierarchy: add `skos:broader` where one concept is a kind or a part of another.

Review the proposal before you go on: drop the candidates that name the furniture of the pages rather than their subject, merge the ones that mean the same thing, and rewrite every definition. A second run prints the new proposal and leaves your files alone; `--force` replaces them, and `--dry-run` only prints. The manifest gains the key that names the scheme, and keeps its comments:

```yaml
skos:
  scheme: pages/.skos.ttl
```

A `urn:local:` namespace needs no web server. If you publish the scheme one day, set an HTTP namespace in `.skos.yaml` and in the `@prefix` line of the scheme.

## Step 2: write the concepts

Curate the proposed concepts. Each concept has one preferred label per language, as many alternative labels as searchers use, and hidden labels for misspellings:

```turtle
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix kb: <urn:local:cedar:> .

kb:scheme a skos:ConceptScheme ;
  dct:title "Cedar concepts"@en ;
  skos:hasTopConcept kb:database .

kb:database a skos:Concept ;
  skos:inScheme kb:scheme ;
  skos:topConceptOf kb:scheme ;
  skos:prefLabel "database"@en .

kb:duckdb a skos:Concept ;
  skos:inScheme kb:scheme ;
  skos:prefLabel "DuckDB"@en ;
  skos:altLabel "Duck DB"@en ;
  skos:hiddenLabel "DuckBD"@en ;
  skos:broader kb:database ;
  skos:related kb:parquet .

kb:parquet a skos:Concept ;
  skos:inScheme kb:scheme ;
  skos:prefLabel "Parquet"@en .
```

State `skos:broader` or `skos:narrower`, not both: `duckdb-vectors` reads each as the inverse of the other. `skos:related` works both ways too. Then check the scheme against its policy:

```shell
$ duckdb-vectors assess-skos --check
kb:alpha: is in a cycle of broader: kb:alpha > kb:beta > kb:alpha
1 findings
```

The check reports a document that was given a concept that no longer exists, a concept with no preferred label, two preferred labels in one language, a concept outside the scheme or the namespace, a relation that the policy does not allow, a reference to a concept that does not exist, a cycle of `broader`, and a tree deeper than `max_depth`. It exits with status 1 on a finding, so it fits a CI job. `status` shows the same findings. Keep the scheme in git and review its changes like code.

## Step 3: annotate the pages

`annotate` finds the labels of the scheme in each section of each Markdown page, and in each page of each PDF file. It writes the concepts found under `skos.subject` in the sidematter, as prefixed names:

```shell
$ duckdb-vectors annotate
```

```yaml
# storage.md.sidematter.yaml
sections:
  storage/single-file:
    skos:
      subject:
        - kb:duckdb
```

Matching needs no model: labels are matched on whole words, with no regard to case, and the longest label wins, so "DuckDB extension" is not read as "DuckDB". A label that two concepts share matches neither, and `annotate` says so: give one of them another label, or keep it and accept that the label does not decide.

`annotate` rewrites the subjects on every run, and leaves alone what people write:

- A page-level list, under the top-level `skos.subject` of the front matter or the sidematter, applies to every chunk of the page. Write it when the whole page is about a concept that its text does not name.
- A section whose subjects the front matter of the page sets is left out of the sidematter: the front matter wins.
- The concepts under the `assigned` key of the sidematter were [given by an agent](document-clustering-workbook#how-do-groups-become-labels), with your approval. They add to the others.

`annotate --check` lists the pages whose stored subjects differ from what the scheme and the page give now, so a renamed label shows up like a renamed heading. Run it in CI next to `assess-skos --check`, or `make lint-skos` in this repository.

## Step 4: draw the graph

`index` also writes three tables to the database: `concepts`, `concept_edges` and `chunk_subjects`. `graph` reads them, and prints the concept tree with the pages linked to each concept:

```shell
$ duckdb-vectors graph > concepts.mmd
$ duckdb-vectors graph --format turtle > concepts.ttl
```

Mermaid draws a broader concept above its narrower ones, a related pair with a dotted line, and each page linked to its concepts. Turtle exports the same graph with one `dct:subject` per page and concept, for an RDF store or a SPARQL query. The [inspection procedure](inspect-knowledge-base-procedure#step-7-walk-the-concept-graph) queries the tables with SQL. Look for two kinds of gap: a concept that no page uses, and a page that uses no concept.

## Step 5: filter by concept

After `index`, each chunk carries its concepts in its metadata, under `skos`. `labels` holds the names of the concepts of the chunk, and `broader` the concepts one level up. With the MCP tools, the [filter](filters-reference) is:

```json
{"skos.broader": {"in": ["database"]}}
```

The value is a list, and one matching item is enough.

It finds the pages about DuckDB for someone who asks about databases, and leaves the ranking alone.

## What does a scheme do to the ranking?

We scored the two ways to project the concepts once on the test split of *Homo sapiens var. hortus*, a French book of 360 sections, each against the index without it. A person who knows the book curated the scheme first: 32 concepts in a hierarchy of depth 3, with six concepts that tag more than a quarter of the sections kept out of the embeddings. Pass@10, hybrid search, on the 337 test questions of the reference set `92a5108879726846`, with Holm over the two tests of each embedder:

| Embedder | Scenario | Failure@10 of the baseline | Gain | 95% interval | Verdict |
| --- | --- | --- | --- | --- | --- |
| potion-256 | `skos-labels` | 0.265 | -0.018 | [-0.038, +0.002] | No effect shown |
| potion-256 | `skos-hierarchy` | 0.265 | -0.023 | [-0.043, -0.002] | Not shown after correction |
| mpnet-768 | `skos-labels` | 0.393 | -0.032 | [-0.061, -0.003] | Counted loss |
| mpnet-768 | `skos-hierarchy` | 0.393 | -0.038 | [-0.068, -0.009] | Counted loss |

No interval reaches a gain of +0.003. The loss is largest on the 56 contextual questions with mpnet, -0.091 [-0.176, -0.010] for the hierarchy, where a concept label was meant to help. A label such as "Climat" or "Cycle du carbone" names what a section is about, but the questions of this book name what it says, and the label takes room in a chunk that an embedder of 128 or 256 tokens reads in part. The dev split, 174 questions, pointed the same way before the test run, with a scheme proposed by `assess-skos` and with the curated one: curation cut the loss with mpnet from -0.092 to -0.064, and did not turn it into a gain.

These questions were scored on test before, by #103 and #110, so this run is one more family of tests on the same split. The result files are in the work folder of the book, under `annotations/results/skos/`. One book is not every corpus: a scheme may still help where queries use a synonym or a broader term that the pages lack, which these questions seldom do. Keep a SKOS projection only after a campaign on your own questions shows a gain.

## How to test the concepts in the ranking anyway?

When your searchers use words that your pages never write, your collection may differ from ours. Test it, and keep the result only if it wins.

Each chunk gets the subjects of its page, then those of its section. With a scheme, `index` resolves them into the reserved `skos` key of its metadata: `labels` holds the preferred and alternative labels of its concepts, and `broader`, `narrower` and `related` hold the preferred labels one step away. Hidden labels help matching, and never reach the embedding. Project them like any other tag, in the manifest:

```yaml
prefix:
  fields:
    - "concepts: $.skos.labels[*]"
suffix:
  fields:
    - "broader: $.skos.broader[*]"
    - "narrower: $.skos.narrower[*]"
bm25: true
```

Each value is a list, so the path ends with `[*]`, which joins the items with commas. A chunk about DuckDB extensions is then embedded as:

```text
concepts: DuckDB extension, DuckDB

A DuckDB extension adds functions to DuckDB at run time.

broader: DuckDB, database
```

The chunk text never says "database", yet the keyword index and the embedding both see it. Editing a label of the scheme embeds again only the chunks whose projected text changed. `related` is resolved too, but leave it out at first: association is not hierarchy, and it often brings noise.

A concept that tags most sections, such as "water" in a gardening book, adds the same words to nearly every chunk and pulls every vector the same way. `assess-skos --check` warns about each concept that tags more than `max_share` of the sections, 25% by default, as `annotate` would find them. Keep such a concept as a subject, and keep its label out of the embeddings, in `.skos.yaml`:

```yaml
projection:
  exclude: [water, climate]     # ids, or prefixed names such as kb:water
  max_share: 0.25
```

An excluded concept stays in the sidematter and in the graph, and gives no label to `labels`, `broader`, `narrower` or `related`. The keyword index needs no such list, since BM25 already weighs a word that most chunks hold close to nothing.

Then score the two variants against the baseline, as [Measure a change](evaluate-retrieval-procedure) explains. `fixtures/scenarios/` has both, `skos-labels.yaml` and `skos-hierarchy.yaml`:

```shell
$ duckdb-vectors --manifest skos-labels.yaml evaluate-retrieval --split dev
$ duckdb-vectors --manifest skos-hierarchy.yaml evaluate-retrieval --split dev
$ duckdb-vectors compare-results .duckdb-vectors/results/skos-labels.json \
    .duckdb-vectors/results/skos-hierarchy.json
```

To measure an exclusion, copy `.skos.ttl` to `.skos-pruned.ttl` and `.skos.yaml` to `.skos-pruned.yaml`, list the concepts under `projection.exclude` of the copy, and add a scenario that sets `skos.scheme` to the copy. The path is read from the folder of the scenario file. Both schemes share their ids, so one `annotate` serves both.

## Next steps

- [Improve retrieval step by step](improve-retrieval-workbook): the methods that do improve the ranking.
- [Inspect a knowledge base](inspect-knowledge-base-procedure#step-7-walk-the-concept-graph): query the graph tables.
- [Add the metadata you have](project-tags-in-embeddings-procedure#what-about-a-list-of-topics): a flat list of topics, which is simpler to maintain.
- [CLI reference](cli-reference#assess-skos): every option of `assess-skos`, `annotate` and `graph`.
