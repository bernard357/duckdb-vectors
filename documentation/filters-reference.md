---
sidebar_label: Filters
description: "How to limit a search to some documents: the operators, the values they accept, and what differs between Python, MCP and the command line."
---
# Filters

A filter keeps the chunks, or the documents, whose metadata has the values that you ask for. The metadata comes from the front matter of your pages, their sidematter files, and what `index` adds, such as the title and the address of each document.

A filter is not an access control: the caller chooses it. To keep readers apart, use [one database per audience](confidential-content-procedure).

## Places that accept a filter

| Where | How | Short form `{"kind": "faq"}` | Unknown attribute |
| --- | --- | --- | --- |
| Python: `query`, `query_vectors` | `filter=` | Yes | No result, and no error |
| MCP tools that search, count, list or describe | `filters` | Yes | An error with the valid names |
| LangChain: `DuckDBVectorsStore` | `filter=` | Yes | As in Python |
| Command line: `search` | `--filter` | Yes | An error with the valid names |
| Command line: `sql` | `WHERE` | | SQL error, or no row |

On the command line, [`search --filter`](cli-reference#search) takes the same JSON object as the MCP tools, and ranks the passages that match:

```shell
$ duckdb-vectors search "refund window" --filter '{"kind": "faq"}'
```

It differs from the MCP tool on one point: it also returns the superseded and retired notes of the [memory](setup-agent-memory-procedure). The filter `{"memory.status": "active"}` leaves them out, and keeps notes only.

To list the chunks of some documents without ranking them, use [SQL](sql-reference):

```shell
$ duckdb-vectors sql "SELECT locator, title FROM kb_chunks
    WHERE json_extract_string(metadata, '$.kind') = 'faq'"
```

## Form of a filter

It is a mapping from an attribute to its conditions. All the conditions must hold: there is no "or" between two attributes. Use `in` for an "or" between values.

```json
{"kind": {"eq": "faq"}, "topics": {"in": ["Returns", "Billing"]}}
```

- __Nested attribute:__ use dots, such as `product.name`.
- __List:__ write its name, such as `topics`. The condition holds when one item matches. `topics[*]` means the same.
- __`ne` and `nin` on a list:__ one matching item is enough to leave the chunk out.
- __Short form:__ `{"kind": "faq"}` means `{"kind": {"eq": "faq"}}`.

## Operators

| Operator | Value | Keeps a chunk when the attribute |
| --- | --- | --- |
| `eq` | one value | is equal to it |
| `ne` | one value | exists, and is not equal to it |
| `in` | list | is one of them |
| `nin` | list | exists, and is none of them |
| `all` | list | is a list that holds all of them |
| `exists` | `true` or `false` | exists, or does not |
| `gt`, `gte`, `lt`, `lte` | one value | is greater, or smaller. `gte` and `lte` accept equality |
| `prefix` | text | starts with it |
| `contains` | text | contains it |
| `type` | `string`, `number` or `boolean` | has values of this type |
| `under` | id of a concept | is this concept, or a narrower one at any depth. MCP and command line, on `skos.subject` |

Add `"caseInsensitive": true` beside an operator to ignore the case of a text:

```json
{"product.name": {"eq": "cedar", "caseInsensitive": true}}
```

## Values

- __Types count.__ The text `"3"` is not the number `3`.
- __A list can mix types__, as in `{"in": ["staff", 3]}`, but it cannot be empty.
- __Dates are text__, written `2026-05-30`. This order is also the order of time, so `{"date": {"gte": "2026-01-01"}}` works.
- __A missing attribute does not match__, even with `ne` and `nin`. To find the pages that lack one, use `{"owner": {"exists": false}}`.
- __An empty filter is refused.__ Leave the filter out instead.

## Attributes

Three are always there after `index`: `document.locator`, `document.title`, and `document.path`, which is [deprecated](upgrade-reference). To search one folder:

```json
{"document.locator": {"prefix": "file://src/"}}
```

For the others, an agent calls the MCP tools [`describe_attributes`](mcp-reference#the-shape-of-a-describe-attributes-result) and [`list_values`](mcp-reference#the-shape-of-a-list-values-result), and a person asks SQL:

```sql
SELECT path, count(DISTINCT chunk_id) AS chunks, any_value(value) AS example
FROM kb_annotations
GROUP BY path
ORDER BY chunks DESC;
```

SQL writes the path with `$.` in front, such as `$.topics[*]`. In a filter, leave out the `$.`: write `topics`.

## Filters of the MCP tools

### Built-in fields

The MCP tools and `search --filter` accept five built-in fields beside the attributes: `locator`, `title`, `position`, `indexed_at` and `cluster_group`.

- __`title` is the heading of the section.__ The title of the document is `document.title`, and a front matter attribute named `title` is `$.title`.
- __`locator` accepts the path of a file alone__ when the whole value is compared, as in `{"locator": {"eq": "faq/billing.md"}}`.
- __`indexed_at` is a time in UTC__, such as `{"indexed_at": {"gte": "2026-12-01"}}`. It is the last write in the index, not the last edit of the file.
- __`cluster_group` also works in Python__, in the `filter` of `query` and `query_vectors`, with no other argument. The other four need `fields=True` in `query`.
- __`cluster_group` is a group of a [draft](document-clustering-workbook#how-does-an-agent-use-a-draft)__, such as `{"cluster_group": {"eq": "facets/3"}}`, with `eq`, `ne`, `in` or `nin`. For a group of sections, `search` and `list_chunks` give the sections, and the other tools give the documents that contain them. An attribute of yours with this name is `$.cluster_group`.

### A document or a passage

`count_documents`, `list_documents`, `list_values` and `describe_attributes` match whole documents, while `search` and `list_chunks` match passages one by one:

| Filter | A document matches when | A passage matches when |
| --- | --- | --- |
| `{"topics": {"eq": "sql"}, "audience": {"eq": "staff"}}` | one section has the topic, and one, maybe another, has the audience | it has both |
| `{"topics": {"ne": "sql"}}` | it has topics, and no section has `sql` | it has topics, without `sql` |
| `{"topics": {"exists": false}}` | no section has a topic | it has no topic |
| `{"priority": {"gte": 2, "lte": 4}}` | one section is in the range | it is in the range |

## Filters and ranking SQL

Your `SELECT` then owns its `WHERE`, and the filter is ignored for this ranking. The [ranking SQL reference](ranking-sql-reference) shows how to write the condition in the `SELECT`.

## See also

- [Python API](python-api-reference#query): `query` and its arguments.
- [MCP](mcp-reference): the tools that take a filter, and their results.
- [SQL](sql-reference): the views.
- [Tags](tags-reference): where the metadata comes from.
