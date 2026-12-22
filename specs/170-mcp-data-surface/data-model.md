# Data model: MCP data surface for agents

No new table and no new column. Two additions: two manifest keys, one `index_state` key.

## Stored

| Where | Name | Type | Rule |
| --- | --- | --- | --- |
| Manifest | `title` | text, optional | One line, at most 100 characters |
| Manifest | `description` | text, optional | At most 1,000 characters, since it is sent to every agent |
| `index_state` | `graph_prefixes` | JSON object | Prefix to namespace, written and dropped with the graph tables |
| `chunks` | `stamped_at` | `TIMESTAMP`, unchanged | Now written in UTC |

## Derived

### Document

One per distinct `locator` of `chunks`.

| Field | Source |
| --- | --- |
| `locator` | `chunks.locator` |
| `title` | `document.title`, else the last part of the locator |
| `chunks` | number of chunks |
| `characters` | sum of the lengths of the chunks |
| `indexed_at` | latest `stamped_at` of its chunks |
| `attributes` | union of the values of its chunks, a list when there are several |
| `outline` | one entry per section: title, first position, number of chunks |

### Attribute

One per distinct path of `chunk_attributes`, named without `$.` nor `[*]`.

| Field | Meaning |
| --- | --- |
| `name` | accepted as is in a filter |
| `type` | `string`, `number`, `boolean`, or `mixed` |
| `list` | true when a chunk can carry several values |
| `level` | `document` when all chunks of every document have the same values, else `section` |
| `documents`, `missing` | documents with and without the attribute |
| `distinct`, `shape`, `top_values` | values in use |
| `operators`, `example` | how to filter on it |

### Concept

One per row of `concepts`.

| Field | Meaning |
| --- | --- |
| `id` | compact form, accepted by `eq`, `in` and `under` on `skos.subject` |
| `label`, `level`, `broader` | position in the scheme; the level is the shortest path from a top concept |
| `documents` | documents that carry the concept itself |
| `documents_under` | documents that carry it or a narrower one, each counted once |

### Filter

`{name: {operator: value}}`, an AND. The unit is the document for `count_documents`, `list_documents`, `list_values` and `describe_attributes`, and the chunk for `search` and `list_chunks`.

### Cursor

Opaque. It carries a version, the tool, the order, the hash of the arguments, the identity of the index and an offset. Any difference on the first five makes it stale.

## Indexing job

Unchanged: `running`, then `succeeded`, `failed`, `cancelled` or `interrupted`. `describe_database` returns the live job and the last recorded one.
