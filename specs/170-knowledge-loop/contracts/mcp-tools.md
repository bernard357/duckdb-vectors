# Contract: MCP tools of the knowledge loop

`cluster_documents` and `describe_clusters` replace `cluster` and `clusters`. `update_vocabulary` and `assign_labels` exist only with `mcp.write: true` and a served folder.

## `cluster_documents`

Writes the database, never a file. Idempotent.

| Parameter | Type | Default |
| --- | --- | --- |
| `kind` | `categories`, `facets`, `revisions` | `categories` |
| `filters` | as in `count_documents` | none |
| `groups` | 2 to 100, refused for `revisions` | see [R2](../research.md) |
| `name` | text | the kind |
| `dry_run` | boolean | `false` |
| `delete` | boolean: delete the draft `name` instead | `false` |

Number 0 is for the members in no group: `categories/0` is a valid group id in a filter.

Returns `name`, `kind`, `saved`, `replaced`, `members`, `ungrouped`, and `groups`, each with `id`, `documents`, `sections` (for `facets`), and `terms`. With `delete`: `name` and `deleted`.

Errors: an invalid name, a filter that matches nothing, a scope above the limit, an unknown draft to delete, a running indexing job, a read-only database without `dry_run`.

## `describe_clusters`

Reads only.

| Parameter | Type | Default |
| --- | --- | --- |
| `name` | text | none: list the drafts |
| `groups` | group ids or numbers, at most 20 | the ten largest |

Without `name`: `drafts`, each with `name`, `kind`, `created_at`, `state` and `groups`.

With `name`: the same fields for the draft, its `request`, `ungrouped`, and `groups`, each with `id`, `documents`, `sections`, `terms`, `headings`, `passages` (`chunk_id`, `title`, `text` cut), `topics` and `concepts` (the share of the members that have each), and `members` (the three most central, or one for `facets`). `more` gives the number of groups left out. Every member comes from `list_documents` with `{"cluster_group": {"eq": id}}`.

## `update_vocabulary`

Writes the topic list or the concept scheme.

| Parameter | Type | Default |
| --- | --- | --- |
| `changes` | 1 to 50 changes, see the [data model](../data-model.md) | required |
| `dry_run` | boolean | `false` |

Returns `written`, `files`, and `entries`, the ids of the entries concerned. With `dry_run`, also `text`, what would be added to each file. All the changes are applied, or none: an error lists every finding.

## `assign_labels`

Writes sidematter files.

| Parameter | Type | Default |
| --- | --- | --- |
| `label` | id or label of a topic, or id of a concept, in the vocabulary | required |
| `group` | a group id | one of `group` or `targets` |
| `targets` | locators, or `locator#section`, at most 200 | |
| `exclude` | same form as `targets` | none |
| `remove` | boolean | `false` |
| `share` | more than 0, at most 1: the part of a `facets` group that gets the label | 0.25 |
| `dry_run` | boolean | `false` |

Returns `label`, `kind` (`topic` or `concept`), `written`, `changed` and `unchanged` (numbers of documents), `documents` (the first 50 that change), `skipped` (the first 50, each with `target` and `reason`), `skipped_total`, and, when something was written, `next`, which says to run `index`.

For a group of a `facets` draft, the sections are ranked by the sum of two ranks: closeness to the centre of the group, and closeness to the name and description of the label. The first `share` of them get the label. The answer adds `left_out`, the number of other sections, and with `dry_run`, `examples`: up to 6 sections at regular intervals, from the best to the weakest kept, each with `target` and `text`. `exclude` applies afterwards: an excluded section is not replaced. With `remove`, or with `share: 1`, the whole group is taken. `share` with `targets`, with `remove` or with a group of documents is refused.

Declared as destructive, because `remove` takes labels away.

## Filters

`cluster_group` is a built-in field of the filters of every tool: `eq`, `ne`, `in`, `nin`, with group ids.

## Prompt

`organise_knowledge_base(subject?)`: the recipe, with the approval of the person before `update_vocabulary` and `assign_labels`.

## Budget

At most 4,000 tokens for all the definitions, with the permission to write.
