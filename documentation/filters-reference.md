---
sidebar_label: Filters
description: "How to limit a search to some documents: the operators, the values they accept, and what differs between Python, MCP and the command line."
---
# Filters

A filter keeps the chunks whose metadata has the values that you ask for. The metadata comes from the front matter of your pages, their sidematter files, and what `index` adds, such as the title and the address of each document.

A filter is not an access control: the caller chooses it. To keep readers apart, use [one database per audience](confidential-content-procedure).

## Places that accept a filter

| Where | How | Short form `{"kind": "faq"}` | Unknown attribute |
| --- | --- | --- | --- |
| Python: `query`, `query_vectors` | `filter=` | Yes | No result, and no error |
| MCP tools: `search`, `find`, `count` | `filters` | Yes | An error with the valid names |
| LangChain: `DuckDBVectorsStore` | `filter=` | Yes | As in Python |
| Command line: `search` | __No option__ | | |
| Command line: `sql` | `WHERE` | | SQL error, or no row |

`duckdb-vectors search` has no filter option. To list the chunks of some documents from a shell, use [SQL](sql-reference):

```shell
$ duckdb-vectors sql "SELECT locator, title FROM kb_chunks
    WHERE json_extract_string(metadata, '$.kind') = 'faq'"
```

To rank with a filter, use Python or the MCP tools.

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

For the others, an agent calls the MCP tools [`schema`](mcp-reference#the-shape-of-a-schema-result) and [`stat`](mcp-reference#the-shape-of-a-stat-result), and a person asks SQL:

```sql
SELECT path, count(DISTINCT chunk_id) AS chunks, any_value(value) AS example
FROM kb_annotations
GROUP BY path
ORDER BY chunks DESC;
```

SQL writes the path with `$.` in front, such as `$.topics[*]`. In a filter, leave out the `$.`: write `topics`.

## Filters and ranking SQL

Your `SELECT` then owns its `WHERE`, and the filter is ignored for this ranking. The [ranking SQL reference](ranking-sql-reference) shows how to write the condition in the `SELECT`.

## See also

- [Python API](python-api-reference#query): `query` and its arguments.
- [MCP](mcp-reference): `search`, `find`, `count`, `schema` and `stat`.
- [SQL](sql-reference): the views.
- [Tags](tags-reference): where the metadata comes from.
