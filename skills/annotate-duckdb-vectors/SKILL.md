---
name: annotate-duckdb-vectors
description: >
  Prepare the retrieval annotations of a duckdb-vectors knowledge base: assess a
  folder of pages, propose a bounded topic list or SKOS scheme for a person to
  review, run `duckdb-vectors annotate`, check the coverage, and write the
  scenario manifests that a campaign will measure.
  Use this whenever the user wants better retrieval from a folder of Markdown
  pages by adding section contexts, breadcrumbs, footnotes, topics or concepts,
  or wants to choose a projection before or after the chunk text.
  Triggers on: "assess a knowledge base", "propose topics", "build a SKOS
  scheme", "annotate a knowledge base", "add tags", "write section contexts",
  "SKOS concepts", "breadcrumbs", "notes", "topics", "prefix or suffix".
  Do NOT use to measure a gain (use evaluate-duckdb-vectors), to search an index
  (use search-duckdb-vectors), or for PDF-only collections, which have no
  headings to assess.
---
# Annotate a knowledge base with duckdb-vectors

Help a user put back, next to each chunk, what it loses when it is cut from its
page: a context, its headings, its footnotes, its topics or its concepts. The
method pages are the reference; this skill runs their commands and never
replaces a person's review. Start from the
[retrieval ladder](https://bernard357.github.io/duckdb-vectors/improve-retrieval-workbook),
and read [references/annotation-methods.md](references/annotation-methods.md)
to pick a method and
[references/projection-recipes.md](references/projection-recipes.md) to project
it.

## Prerequisites

- `duckdb-vectors` installed, or run with `uv run --with duckdb-vectors python`.
  SKOS needs the extra: `duckdb-vectors[skos]`. A section context needs the
  extra of the provider in `annotation.model`, such as `duckdb-vectors[bedrock]`.
- A manifest, `.duckdb-vectors.yaml`, next to the pages: `duckdb-vectors init`.
- Provider keys come from the environment, as `${VAR}` references in the
  manifest. Never write a key in a file, and never ask the user to paste one.
- The reference questions frozen first, if the user will measure the result:
  a vocabulary must not be designed after the test questions are seen. Hand
  over to `evaluate-duckdb-vectors` for that.

## Workflow

1. __Name the symptom.__ Ask which questions fail, or read the failing hits.
   Pick the cheapest method that answers it, from the decision table in
   `references/annotation-methods.md`. Breadcrumbs first; a context when pages
   carry little metadata; topics or SKOS when queries use words the pages lack.
2. __Assess,__ only for topics or SKOS. Run
   `python scripts/assess_collection.py PAGES --topics` (or `--skos`). It
   writes the proposals and `coverage.md` to `assess-proposals/`, never over a
   curated file. Show the user the widest candidates and the pages that match
   nothing.
3. __Stop for review.__ The user drops furniture, merges duplicates, adds the
   aliases searchers use and rewrites every description. Do not accept a
   proposal on their behalf. Then copy the reviewed `.topics.yaml` to the root
   of the pages, or run `duckdb-vectors assess-skos PAGES` and replace its
   `.skos.ttl` with the reviewed one, and run `duckdb-vectors assess-topics
   --check` or `assess-skos --check` until it exits 0.
4. __Annotate.__ For breadcrumbs, notes, topics or SKOS alone, run
   `duckdb-vectors annotate --no-context`: no model is called. For section
   contexts, `annotation.model` must be set: never invent one. Run
   `duckdb-vectors annotate --dry-run`, show the count of calls, then
   `duckdb-vectors annotate`. Exit status 3 means batch jobs are running: run
   it again later.
5. __Check.__ Run `python scripts/inspect_annotations.py`. Fix every problem it
   reports before going on: stale pages, collisions between the front matter and
   the sidematter, text past the window of the model.
6. __Write the scenarios.__ Run
   `python scripts/write_scenarios.py --method breadcrumbs --method context`,
   one scenario per method, plus `--combine` for the union. Hand the printed
   `evaluate-campaign` command to `evaluate-duckdb-vectors`.

## Label groups of documents over MCP

When a duckdb-vectors MCP server is connected and the user wants to organise the
documents rather than change the ranking, follow its prompt
`organise_knowledge_base`: group, describe, propose names, wait for the user's
approval, then `update_vocabulary`, `assign_labels` and `index`. Groups of kind
`facets` are experimental: show the user the `examples` of a dry run of
`assign_labels` before you write. The last three
write; if the first two are missing, the owner has not set `mcp.write: true` in
the manifest: tell the user, and stop at the proposals.

## Rules

- Never claim a gain. A method whose page says "not measured" is a hypothesis
  until a campaign on the user's questions says otherwise.
- Never write over `.topics.yaml`, `.skos.ttl` or `.skos.yaml` with `--force`
  unless the user asked for it in those words.
- Never edit the pages themselves; annotations go to the sidematter. Leave its
  `assigned` key alone: it holds labels that a person approved.
- Report the exact commands you ran, so the user can replay them.

## Links

- [Improve retrieval step by step](https://bernard357.github.io/duckdb-vectors/improve-retrieval-workbook)
- [Topics](https://bernard357.github.io/duckdb-vectors/project-tags-in-embeddings-procedure#what-about-a-list-of-topics) and
  [SKOS concepts](https://bernard357.github.io/duckdb-vectors/organize-concepts-with-skos-procedure)
- [Tags reference](https://bernard357.github.io/duckdb-vectors/tags-reference)
