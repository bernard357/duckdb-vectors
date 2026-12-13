# MCP tool contract: typed retrieval surface

## Shared conventions

All tools return JSON. Chunk-shaped results use the same fields: `chunk_id`, `text`, `source`, `title`, `metadata` and, for ranked results only, `score`. Every response that returns a list also reports `returned`. Errors are corrective: an unknown attribute, operator, cursor or group names what is valid instead. The general `sql` tool is absent from this surface.

`filters` is an object mapping an attribute path to an operator object:

```json
{"audience": {"eq": "staff"}, "topics": {"in": ["sql", "duckdb"]}}
```

The top level is AND. Supported operators: `eq`, `ne`, `in`, `nin`, `all`, `exists`, `gt`, `gte`, `lt`, `lte`, `prefix`, `contains`, `type`. String comparisons accept an optional `caseInsensitive` flag. Values are typed and never coerced; array attributes match on any element except `all`. A missing path never matches `ne` or `nin`; `exists: false` expresses absence.

## `search`

**Arguments**: `query` (string, required), `top_k` (integer, default 20), `filters` (object, optional).

**Returns**: `{chunks: [...], returned: n}` where chunks are ranked by hybrid retrieval. `top_k` is a cap; a selective filter may yield fewer hits. There is no cursor and no promise of a next page. Every hit satisfies every filter.

**Errors**: empty query; invalid filter path, operator or value type; index not present.

## `find`

**Arguments**: `filters` (object, required and non-empty), `limit` (integer, default 20, maximum 100), `cursor` (string, optional), `order` (one of `stamp`, `source`, `title`, `chunk_id`; default `stamp`).

**Returns**: `{chunks: [...], returned: n, has_more: bool, next_cursor: string | null}`. Chunks are full content. `order` selects the sort tuple, and each page uses keyset paging on that full tuple:

| `order` | Sort expression | Keyset predicate on the last tuple |
| --- | --- | --- |
| `stamp` (default) | `stamped_at DESC, chunk_id ASC` | `stamped_at < ? OR (stamped_at = ? AND chunk_id > ?)` |
| `source` | `source ASC, position ASC, chunk_id ASC` | `source > ? OR (source = ? AND (position > ? OR (position = ? AND chunk_id > ?)))` |
| `title` | `title ASC, source ASC, position ASC, chunk_id ASC` | `title > ? OR (title = ? AND (source > ? OR (source = ? AND (position > ? OR (position = ? AND chunk_id > ?)))))` |
| `chunk_id` | `chunk_id ASC` | `chunk_id > ?` |

The cursor is opaque and version 2. It carries `v`, `order`, the full last sort tuple for that order, a hash of the filter object and the index identity. A page must be requested with the same `order` that issued its cursor.

**Errors**: empty filter object; invalid filter; unknown `order`, naming the four valid values; malformed cursor; stale cursor when the version, order, filter hash or index identity differs, with an instruction to restart paging; limit above the maximum.

## `count`

**Arguments**: `filters` (object, optional), `group_by` (attribute path, optional), `limit` (integer, default 20, maximum 100, optional), `cursor` (string, optional).

**Returns**: `{count: n, unit: "chunks"}` without grouping. With grouping and neither `limit` nor `cursor`, `{count: n, unit: "chunks", groups: [{value, count}], other: n, truncated: bool}`: at most 20 groups sorted by count descending and stored value ascending, with the rest folded into `other`. With grouping and an explicit `limit` or a `cursor`, `{count: n, unit: "chunks", groups: [...], returned: n, has_more: bool, next_cursor: string | null}`: `other` and `truncated` are omitted on every paged response, including the last page. Paged groups are typed values ordered by `count DESC, value ASC, type ASC`, and the opaque cursor carries the filter hash, grouping attribute and index identity. For array attributes one chunk contributes to each of its values, so group counts may exceed the total.

**Errors**: invalid filter; unknown grouping attribute; grouping by an attribute that is not filterable; limit above the maximum; malformed cursor (`invalid cursor`); stale cursor when the filter, `group_by` or index identity differs, with an instruction to restart paging.

## `schema`

**Arguments**: `prefix` (string, optional), `limit` (integer, default 100, maximum 500).

**Returns**: `{attributes: [{path, kind, type, coverage, filterable, origin, operators}], returned: n, truncated: bool}`. No SQL views or statements are included.

**Errors**: no statistics generated yet, reported as unavailable with the remedy to re-index.

## `stat`

**Arguments**: `attributes` (list of 1 to 10 paths, required).

**Returns**: a mapping from each requested path to `{kind, type, coverage, distinct, top_values, shape, sample, example}`. All values derive from the indexing-time statistics table; the tool has no filter argument.

**Errors**: unknown attribute; statistics unavailable; more than 10 attributes requested.

## `vocabulary`

**Arguments**: `root` (concept identifier, optional), `depth` (integer, default 1, maximum 3), `prefix` (string, optional), `limit` (integer, default 100).

**Returns**: `{concepts: [{iri, pref_label, level, broader, narrower, chunks}], roots: [...], validation: [{severity, concept, message}], source: {path, hash, generated_at}, returned: n, truncated: bool}` in JSON. Raw Turtle is not returned.

**Errors**: no scheme configured, parser unavailable, or vocabulary table not generated; reported as unavailable without affecting other tools.

## `report`

Unchanged contract, except that its description no longer directs the agent to `sql`; topic and subject names come from `stat` and `vocabulary`.

## `index`

Unchanged contract. The job rebuilds attribute statistics and vocabulary at the end of a successful indexing run.

## Removed from the MCP surface

`sql(statement, max_rows)` is removed. The CLI verb `duckdb-vectors sql`, its `--check`, `--list` and `--init` options, and the `kb_*` views are unchanged.
