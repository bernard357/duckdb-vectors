---
name: annotate-duckdb-vectors
license: MIT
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
  or to group and label documents over MCP (use duckdb-vectors), or for PDF-only
  collections, which have no headings to assess.
---
# Annotate a knowledge base with duckdb-vectors

Help a user put back, next to each chunk, what it loses when it is cut from its
page: a context, its headings, its footnotes, its topics or its concepts. The
method pages are the reference; this skill runs their commands and never
replaces a person's review, unless they delegate it. Start from the
[retrieval ladder](https://bernard357.github.io/duckdb-vectors/improve-retrieval-workbook),
and read [references/annotation-methods.md](references/annotation-methods.md)
to pick a method and
[references/projection-recipes.md](references/projection-recipes.md) to project
it.

## Prerequisites

- `duckdb-vectors` installed, or run with `uv run --with duckdb-vectors python`.
  A section context needs the extra of the provider in `annotation.model`, such
  as `duckdb-vectors[bedrock]`.
- A manifest, `.duckdb-vectors.yaml`, next to the pages: `duckdb-vectors init`.
- Provider keys come from the environment, as `${VAR}` references in the
  manifest. Never write a key in a file, and never ask the user to paste one.
- The reference questions frozen first, if the user will measure the result:
  a vocabulary must not be designed after the test questions are seen. Hand
  over to `evaluate-duckdb-vectors` for that.

## Workflow

These are the stages "explore", "structure" and "annotate" of the
[cycle](https://bernard357.github.io/duckdb-vectors/build-knowledge-base-procedure).
`duckdb-vectors status` tells which one comes next. The stage "evaluate" comes
before them: without questions, hand over to `evaluate-duckdb-vectors` first.

1. __Name the symptom.__ Run `duckdb-vectors gaps`, ask which questions fail, or read the failing hits.
   Pick the cheapest method that answers it, from the decision table in
   `references/annotation-methods.md`. Breadcrumbs first; a context when pages
   carry little metadata; topics or SKOS when queries use words the pages lack.
2. __Assess,__ only for topics or SKOS. Run
   `python scripts/assess_collection.py PAGES --topics` (or `--skos`). It
   writes the proposals and `coverage.md` to `assess-proposals/`, never over a
   curated file. Show the user the widest candidates and the pages that match
   nothing. After `duckdb-vectors explore`, `duckdb-vectors assess-topics
   --dry-run` also lists the clusters that no candidate names: propose a name for
   each clear one, since headings miss these subjects.
3. __Review once.__ Show all the proposals together, and wait for one answer. When
   the request delegates the decision, such as "do not wait for me", review them
   yourself, and report every name that you kept. The review drops furniture, merges duplicates, adds the
   aliases searchers use and rewrites every description. Then copy the reviewed `.topics.yaml` to the root
   of the pages, or run `duckdb-vectors assess-skos PAGES` and replace its
   `.skos.ttl` with the reviewed one, and run `duckdb-vectors assess-topics
   --check` or `assess-skos --check` until it exits 0.
4. __Annotate.__ For breadcrumbs, notes, topics or SKOS alone, run
   `duckdb-vectors annotate --no-context`: no model is called. For section
   contexts, `annotation.model` must be set: never invent one. Run
   `duckdb-vectors annotate --dry-run`, show the count of calls, then
   `duckdb-vectors annotate`. Exit status 3 means batch jobs are running: run
   it again later. A delegation does not cover a paid model: without a clear yes,
   use `--no-context`, and say what you skipped. For a subject that the text does
   not name, preview `duckdb-vectors assign-labels LABEL --group corpus/3
   --dry-run`, then write with the same arguments.
5. __Check.__ Run `python scripts/inspect_annotations.py`. Fix every problem it
   reports before going on: stale pages, collisions between the front matter and
   the sidematter, text past the window of the model.
6. __Write the scenarios.__ Run
   `python scripts/write_scenarios.py --method breadcrumbs --method context`,
   one scenario per method, plus `--combine` for the union. Hand the printed
   `evaluate-campaign` command to `evaluate-duckdb-vectors`.
7. __Index and report.__ Run `duckdb-vectors index`, then `duckdb-vectors gaps`.
   Report the names added, each label with its number of sections, and how to undo:
   `assign-labels --remove`, or git.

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
