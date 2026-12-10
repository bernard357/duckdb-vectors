---
sidebar_label: Topics
description: "A short, reviewed list of the themes of a collection, put in front of each chunk: when to use it, how to assess it, and what is known of its effect."
---
# Topics

Searchers often ask about a theme, "invoicing" or "returns", that runs through many pages under many words. A topic list names the main themes of the collection, 20 by default and at most 50, each with its aliases. `annotate` finds them in each section, and a projection puts their labels in front of the chunk. This page says when to use topics, how to draft the list from the pages, and what is known of their effect. The [annotations hub](annotations-workbook) compares them with the other methods.

## How do topics work?

The list is a small YAML file, `.topics.yaml`, at the root of the pages:

```yaml
version: 1
topics:
  - id: invoicing
    label: Invoicing
    aliases: [invoice, invoices, billing]
    description: Issuing, correcting and paying the invoices of an order.
  - id: returns
    label: Returns
    aliases: [return, refund]
    description: Taking an item back and giving the money back.
```

`annotate` matches each label and alias in each section, its headings included, whole word and case ignored, with no model. It writes the labels it found, never the ids, under `topics` in the sidematter. A section adds its topics to those of its page. The chunkers carry the reserved `topics` key on every chunk, and a projection reads it:

```yaml
prefix:
  fields:
    - "topics: $.topics[*]"
bm25: true
```

The `[*]` matters: it joins the labels with commas. Without it, the chunk is embedded with the JSON list, brackets and quotes included. A chunk about return labels is then embedded as:

```text
topics: Shipping, Returns

When a customer asks for a return, email the prepaid label and log the request.
```

Topics need no extra install. Unlike SKOS, the list is flat: no broader, no narrower, no graph.

## When should I use them?

- Queries name a theme, and the pages spread it over many words.
- The collection has a handful of themes that people agree on, and no taxonomy.
- You want a cheap, reviewable alternative to model contexts, with no model call.

Prefer [SKOS concepts](skos-concepts-workbook) when the hierarchy matters, when "database" must find "DuckDB". Prefer the native front matter when the pages already carry a reliable `category` or `product`.

## How do I assess the pages?

`assess-topics` reads the pages and proposes the list, with no model:

```shell
$ duckdb-vectors assess-topics pages
Proposed 14 topics from 59 pages; 5 pages match no label; 2 aliases folded
wrote pages/.topics.yaml
```

- __Candidates__ come from the front matter, the page titles, the headings, the bold terms and the link texts, each with the pages it covers. Spelling variants fold into aliases.
- __Spread.__ A candidate qualifies when it covers two pages. A collection of fewer than 30 pages, such as a book split into chapters, is counted in sections instead: a candidate qualifies when it covers two sections, ranked by the sections it covers, and a chapter title qualifies alone. Code blocks, the numbers of numbered headings and a title prefix that every page shares, such as the name of the book, are left out.
- __The bound__ is `--max-topics`, 20 by default, from 1 to 50. A book of many chapters can keep up to 50 topics: `--check` accepts the largest proposal. A list that covers every page with everything retrieves nothing.
- __Page furniture__, such as "Next steps", is dropped, however often it appears.
- __The report__ names the pages that match no label: they are the gaps of the list.
- __Nothing is replaced.__ An existing `.topics.yaml` is printed, never overwritten, without `--force`; `--dry-run` only prints.

Every proposed description reads "Proposed from the pages: … Rewrite this description." It says where the candidate was found, and asks for a person.

## Who reviews the list?

A person, before `annotate` runs, and after the reference questions are frozen:

1. Drop the candidates that are layout, not subject, and the ones too narrow to matter.
2. Merge near-duplicates, and keep the losers as aliases.
3. Add the aliases that searchers use and the pages do not; take them from the search log.
4. Rewrite every description in one sentence.
5. Run `duckdb-vectors assess-topics --check`. It checks the shape of the file and the topics that pages name in their front matter without the list defining them, and exits with status 1 on a finding. In this repository, `make lint-topics` runs it on `documentation/`.

The rules of the file: `id` matches `[a-z][a-z0-9-]*` and is unique; `label` is unique and not empty; aliases are unique within their topic; `description` is not empty; the list stays within the bound.

## Can a page set its own topics?

Yes. A `topics` list in the front matter of a page is what the page says, and it wins: `annotate` leaves that page alone, and the chunks carry the topics of the front matter. Name the labels of the list, so `--check` can tell a typo from a new topic. The fixture in [`fixtures/topics/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/topics) shows both cases, with the text each chunk is embedded with.

## How do I annotate and project?

There is no separate procedure. The sequence is:

1. Freeze the reference questions, as the [evaluation workbook](evaluation-workbook) explains.
2. `duckdb-vectors assess-topics`, then review the list.
3. `duckdb-vectors annotate`, which writes `topics` for every section.
4. Add the projection to the manifest, or to a scenario manifest, and run `index`.
5. `annotate --check` lists the pages whose topics no longer match the list. A changed label makes the stored value stale.

The repository ships the scenario `fixtures/scenarios/topics.yaml`. The annotation skill runs these steps and writes it for a campaign.

## What gain can you expect?

__No gain shown on one book.__ The topics suffix was scored once, on the test split of a French book with a curated list of 26 topics, Pass@10, hybrid search: -0.006 [-0.016, +0.004] with potion-256 and -0.003 [-0.023, +0.018] with mpnet-768, neither counted, as the [footnotes results](footnotes-results-workbook#do-projected-annotations-help-on-this-book) report. The other evidence is the native page tags of the public corpora, which are topics in all but name. Pass@20, hybrid search, test split, as the [results workbook](tagged-retrieval-results-workbook#what-else-do-the-runs-show) reports:

| Corpus | Native tags | Effect |
| --- | --- | --- |
| SEC filings, FinanceBench | Company, document type, period, sector | +0.127 with bge-small-384; nothing with potion-256 |
| Contracts and policies, LegalBench-RAG | Collection and document names | +0.055 with potion-256, +0.141 with bge-small-384 |
| Code, Anthropic cookbook | Repository, directory, extension | Nothing |

The lesson carries over: a topic helps when it names what the questions ask about, and does nothing when it names the form of a page. On the book, the topics added nothing, probably because its questions ask what a passage says rather than name a theme.

## What does it cost?

| Item | Cost |
| --- | --- |
| Model calls | None |
| Assess | Seconds; the review takes a person about an hour for 20 topics |
| Upkeep | A changed label re-embeds only the chunks whose projected text changed |
| Time to embed | Not measured; a line of a few words per chunk |

## What are the limits?

- __Labels must be written.__ A theme the section implies but never names is not found. Add aliases.
- __Flat.__ No hierarchy: "database" does not find "DuckDB" unless it is an alias.
- __Bounded on purpose.__ Raising `--max-topics` toward 50 makes every chunk carry several topics, and the projection says less.
- __No gain shown yet.__ Measure on your own questions before you keep it.

## Next steps

- Draft the list with `assess-topics`, and replay the [`fixtures/topics/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/topics) example.
- Measure it with a campaign, as the [evaluation workbook](evaluation-workbook#how-does-a-campaign-run) explains.
- Compare with a hierarchy on the [SKOS concepts page](skos-concepts-workbook).
