# Data model: Knowledge loop over MCP

## In the database

### `cluster_drafts`

| Column | Type | Rule |
| --- | --- | --- |
| `name` | text, key | Small letters, digits and dashes, at most 50 characters. The kind by default |
| `kind` | text | `revisions`, `categories` or `facets` |
| `created_at` | timestamp, UTC | |
| `request` | JSON | `filters` and `groups`, as asked |
| `fingerprint` | text | Of the scope, see [R5](research.md) |
| `evidence` | JSON | For each group: `terms`, `headings`, `passages` (chunk ids) |

Saving a draft under an existing name replaces its rows in both tables, in one transaction.

### `cluster_members`

| Column | Type | Rule |
| --- | --- | --- |
| `draft` | text | A name of `cluster_drafts` |
| `number` | integer | From 1, the largest group first; 0 for ungrouped members |
| `locator` | text | |
| `section` | text | Null for a whole document; else the `section_path`, or the page number of a PDF, or an empty text |
| `rank` | integer | From 1, the most central member first |

A group is named `<draft>/<number>`.

### State of a draft

| State | When |
| --- | --- |
| `current` | The fingerprint of the scope is the same |
| `outdated` | It differs, or the filter is no longer valid |

## In the sidematter

`assigned` holds `topics`, `skos.subject`, `sections` and `pages`. The entries of `sections` and `pages` hold `topics` and `skos.subject`. Every label is a list without duplicates, in the order of assignment. An empty list, entry or key is removed, and so is a file left empty.

A chunk has the labels of its page, then those of its section, then the assigned ones, without duplicates.

## In the manifest

| Key | Type | Default |
| --- | --- | --- |
| `mcp.write` | boolean | `false` |

## In the vocabulary

| `add` | Fields | Rules |
| --- | --- | --- |
| `topic` | `label`, `id?`, `aliases?`, `description?` | `id` made from the label; at most 50 topics |
| `concept` | `label`, `id?`, `broader?`, `aliases?`, `description?` | `broader` exists already, or earlier in the same request; `description` is written as `skos:definition` |
| `aliases` | `of`, `aliases` | `of` is a topic or a concept |
