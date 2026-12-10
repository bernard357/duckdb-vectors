---
description: "Keep a SKOS concept scheme with the pages, put the synonyms and the broader and narrower concepts of each chunk in its embedding, and draw the knowledge base as a graph."
---
# Organize concepts with SKOS

A chunk that says "DuckDB" does not say "database", so a question about databases misses it. A chunk that says "database" does not name the engines below it, so a question about DuckDB misses it too. A concept scheme closes both gaps: it lists the concepts of your domain, their synonyms, and which concept is broader than which. This procedure keeps such a scheme next to your pages, finds its concepts in each section with no model, puts their labels in front of and after each chunk, and draws the result as a graph.

The scheme is written in [SKOS](https://www.w3.org/TR/skos-reference/), the W3C standard for thesauri and taxonomies, so other tools can read it. Measure each step on your own questions with the [evaluation procedure](evaluate-retrieval-procedure), because a label in the embedding helps only when searchers use it.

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

If you already [curated topics](topics-workbook#how-do-i-assess-the-pages) for these pages, `assess-skos` starts from them instead of the pages: each topic becomes a concept with its id, its aliases as alternative labels and its description as definition. Your review is then the hierarchy: add `skos:broader` where one concept is a kind or a part of another.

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

The check reports a concept with no preferred label, two preferred labels in one language, a concept outside the scheme or the namespace, a relation that the policy does not allow, a reference to a concept that does not exist, a cycle of `broader`, and a tree deeper than `max_depth`. It exits with status 1 on a finding, so it fits a CI job. `status` shows the same findings. Keep the scheme in git and review its changes like code.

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

`annotate --check` lists the pages whose stored subjects differ from what the scheme and the page give now, so a renamed label shows up like a renamed heading. Run it in CI next to `assess-skos --check`, or `make lint-skos` in this repository.

## Step 4: project the concepts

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

## Step 5: measure the gain

Write each projection as a scenario manifest, next to the main one, and score it against the baseline, as the [evaluation procedure](evaluate-retrieval-procedure) explains:

```shell
$ duckdb-vectors --manifest skos-labels.yaml evaluate-retrieval --split dev
$ duckdb-vectors --manifest skos-hierarchy.yaml evaluate-retrieval --split dev
$ duckdb-vectors compare-results .duckdb-vectors/results/skos-labels.json \
    .duckdb-vectors/results/skos-hierarchy.json
```

The labels scenario puts only `$.skos.labels[*]` before the chunk; the hierarchy scenario adds the broader and narrower labels after it. Keep the scenario that wins on your questions, and copy its projection into the main manifest.

To measure an exclusion, copy `.skos.ttl` to `.skos-pruned.ttl` and `.skos.yaml` to `.skos-pruned.yaml`, list the concepts under `projection.exclude` of the copy, and add a scenario that sets `skos.scheme` to the copy. The path is read from the folder of the scenario file. Both schemes share their ids, so one `annotate` serves both.

## Step 6: draw the graph

`index` also writes three tables to the database: `concepts`, `concept_edges` and `chunk_subjects`. `graph` reads them, and prints the concept tree with the pages linked to each concept:

```shell
$ duckdb-vectors graph > concepts.mmd
$ duckdb-vectors graph --format turtle > concepts.ttl
```

Mermaid draws a broader concept above its narrower ones, a related pair with a dotted line, and each page linked to its concepts. Turtle exports the same graph with one `dct:subject` per page and concept, for an RDF store or a SPARQL query. The [inspection procedure](inspect-knowledge-base-procedure#step-7-walk-the-concept-graph) queries the tables with SQL. Look for two kinds of gap: a concept that no page uses, and a page that uses no concept.

## Next steps

- [Retrieval annotations](annotations-workbook): which annotation to try first, and how they compare.
- [SKOS concepts](skos-concepts-workbook): when a scheme helps, the review of the proposal, and the evidence.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): query the graph tables.
- [Evaluate retrieval on your own queries](evaluate-retrieval-procedure): measure each scenario.
- [Tags reference](tags-reference#which-keys-are-reserved): the reserved keys, `skos` among them.
- [CLI reference](cli-reference#assess-skos): every option of `assess-skos`, `annotate`, `index` and `graph`.
