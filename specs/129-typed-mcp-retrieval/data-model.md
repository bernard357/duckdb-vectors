# Data model: typed MCP retrieval surface

## Chunk (existing)

The retrievable unit. Fields used by this feature: `chunk_id` (stable identity), `source`, `position`, `title`, `text`, `metadata` (JSON mapping), `stamped_at` (last write time) and `embedding`. Re-indexing a document that did not change keeps its `stamped_at`, so the field is a change time and the ordering key for `find`.

## Attribute (derived at indexing time)

A metadata path, recorded once per indexed corpus in a `kb_attribute` table.

| Field | Meaning |
| --- | --- |
| `path` | dotted metadata path, e.g. `topics`, `skos.subject`, `document.title` |
| `kind` | `scalar` or `array` |
| `type` | `string`, `number`, `boolean`, `date` or `mixed` |
| `coverage` | number of chunks carrying the path, and the fraction of all chunks |
| `distinct` | number of distinct values; for arrays, distinct elements |
| `filterable` | whether the filter compiler accepts the path |
| `origin` | `core` (always present) or `projected` (set by a projection) |
| `operators` | applicable operator names from the shared grammar |
| `top_values` | bounded list of `{value, count}` pairs |
| `shape` | distribution summary: min/median/max for numbers and dates, boolean counts otherwise |
| `sample` | a few real values drawn from the index |
| `example` | one filter object that matches the attribute |

Rules: `schema` reads only identity, kind, type, coverage, filterability, origin and operators; `stat` adds the distribution fields. Statistics carry a version, generation time and the index stamp of the job that produced them. Missing or stale statistics are reported as unavailable, never as empty results.

## Chunk attribute (derived at indexing time)

A normalized projection of chunk metadata into rows, in a `chunk_attributes` table.

| Field | Meaning |
| --- | --- |
| `chunk_id` | foreign key to the chunk |
| `path` | dotted metadata path |
| `value` | scalar value as text, one row per array element |
| `num` | numeric value, for typed comparison |
| `flag` | boolean value, for typed matching |
| `type` | `string`, `number`, `boolean` or `mixed` |

One row per scalar leaf and one row per array element. Indexes on `(path, value)` and `chunk_id` support equality, `in`, `exists`, grouping and coverage without parsing JSON at query time. Rows are inserted, updated and deleted together with their chunk.

## Filter (shared contract)

A mapping from attribute path to a mapping of operator to value. The top level is AND; multiple operators on one attribute are AND; `in`, `nin` and `all` take value lists with OR or superset semantics. Operators: `eq`, `ne`, `in`, `nin`, `all`, `exists`, `gt`, `gte`, `lt`, `lte`, `prefix`, `contains`, `type`, plus the optional `caseInsensitive` flag on string comparisons. Values are typed and never coerced. Array attributes match if any element satisfies the condition, except `all`, which requires every supplied value. A missing path never matches `ne` or `nin`; `exists: false` expresses absence. Unknown paths and operators produce corrective errors naming valid alternatives.

The same filter object is accepted by `search`, `find` and `count`, and compiled by one module so `count(filters)` and `find(filters)` cannot diverge.

## Cursor (opaque contract)

A short encoded token carrying: tool version (`2`), an order identifier (`stamp`, `source`, `title` or `chunk_id`), the full last sort tuple for that order, a hash of the filter object and an index identity. Keyset paging uses the whole tuple, including the `chunk_id` tiebreaker where the order has one. A token whose version, order, filter hash or index identity does not match the request is rejected with a corrective message that names the order and asks the agent to restart from the first page.

## Vocabulary concept (derived at indexing time)

A concept from the configured SKOS Turtle scheme, stored in a `kb_vocabulary` table.

| Field | Meaning |
| --- | --- |
| `iri` | concept identity |
| `pref_label` | preferred label, when the scheme supplies one |
| `level` | distance from a root concept |
| `broader`, `narrower`, `related` | hierarchy relations |
| `chunks` | number of indexed chunks tagged with the concept |
| `validation` | findings such as missing preferred label or cycle |

The table also records the source scheme path, a source hash and the generation time, so a scheme edit without re-indexing is detectable. `vocabulary` reads this table and applies `root`, `depth`, `prefix` and `limit` bounds.

## Relationships

```text
chunk 1---* chunk_attribute   (cascade on delete)
attribute 1---* top_values    (bounded, stored with the attribute)
concept 1---* chunk           (via subject attribution, counted at index time)
filter *---1 search | find | count  (same compiled predicate)
cursor *---1 find page        (bound to filter and index identity)
```

## State transitions

Indexing writes chunks, attribute rows and statistics in one job; statistics become visible only when the job finishes. A partial index is visible to `search` with a `running` signal, but `schema`, `stat` and `vocabulary` report the previous complete generation or unavailable state, never a mixture of the two.
