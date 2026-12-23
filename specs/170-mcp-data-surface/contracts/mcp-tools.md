# MCP tool contract: data surface

Eleven tools replace eight. `cluster` and `clusters` keep their contract of [#159](../../159-mcp-cluster-verbs/spec.md).

## Shared conventions

- The title of the manifest becomes the title of the server, and the instructions start with the title and the description.
- Results are JSON objects, returned as text and as structured content.
- Tools that read declare `readOnlyHint: true`. `index` declares `readOnlyHint: false`, `destructiveHint: false`, `idempotentHint: true`. All declare `openWorldHint: false`.
- `filters` is optional everywhere. An empty object is refused.
- A list returns `returned`, `total` and `next_cursor`, which is null on the last page. `limit` is 50 by default, from 1 to 200, except for `list_chunks`: 20 by default, up to 100.
- `attributes` takes up to 20 names. Without it, no metadata is returned. A name that no chunk carries is an error.
- While the folder is being indexed, results carry `"indexing": "running"`, and the error about a missing index says that the first documents are being indexed. `clusters` keeps its result, without this field.
- A path without scheme, as `clusters` returns it, is accepted where a locator is expected.
- Errors name what is wrong and what is valid, with at most 20 alternatives, the closest first.

## Filters

| Operator | Applies to |
| --- | --- |
| `eq`, `ne`, `in`, `nin` | attributes and built-in fields |
| `gt`, `gte`, `lt`, `lte` | attributes, `position`, `indexed_at` |
| `prefix`, `contains` | text attributes, `locator`, `title` |
| `all`, `exists`, `type` | attributes |
| `under` | `skos.subject` |

`caseInsensitive` stays an option of text comparisons.

## Describe

### `describe_database()`

`{title, description, documents, chunks, indexed_at, folders, topics, sample_titles, attributes, concepts, embedding, prefix_fields, suffix_fields, indexing, clustering}`

- `folders`, `topics`: the ten largest, as `{value, documents}`. `sample_titles`: ten.
- `attributes`, `concepts`: numbers, which tell whether the matching tools are useful.
- `embedding`: `{model, dimensions}`. `clustering`: the state only.
- `indexing`: the current object of `report`, with `last_job`.

An empty or missing index gives zero documents, and never an error.

### `describe_attributes(names?, filters?, cursor?)`

- Without `names`: `{attributes: [{name, type, list, documents}]}`, a page, the most frequent first.
- With 1 to 10 `names`: `{attributes: [{name, type, list, level, documents, missing, distinct, shape, top_values, operators, example}]}`. `top_values` holds ten.

### `describe_documents(locators)`

1 to 20 locators. `{documents: [{locator, title, chunks, characters, indexed_at, attributes, outline, outline_truncated}]}`, in the order asked. The outline holds `{title, position, chunks}` for at most 100 sections, and an equal share of 400 when more than four documents are asked. An unknown locator is an error that names it. An attribute keeps at most 20 values and 200 characters in all; `attributes_truncated` names those that were cut, and is absent otherwise.

## List and count

### `count_documents(filters?)`

`{documents, chunks}`: the matching documents and all the chunks they hold.

### `list_documents(filters?, attributes?, order?, limit?, cursor?)`

`{documents: [{locator, title, chunks, indexed_at, attributes?}]}`. `order` is `locator` (default), `title` or `indexed_at`, the latest first.

### `list_chunks(filters?, attributes?, order?, limit?, cursor?)`

`{chunks: [{chunk_id, fragment, locator, position, title, text, attributes?}]}`. `order` is `reading` (default: locator, then position) or `indexed_at`, the latest first.

### `list_values(attribute, filters?, prefix?, limit?, cursor?)`

`{attribute, values: [{value, documents, chunks}]}`, the most frequent first, then by value. A list attribute counts a document once for each of its values. A value longer than 200 characters is cut, with `truncated: true`.

### `list_concepts(root?, depth?, limit?)`

`{available, concepts: [{id, label, level, broader, documents, documents_under}], returned, total, findings, findings_total}`. Without `root`, it starts from the top concepts. `depth` is the number of levels, the root included, 2 by default. Concepts come in tree order, and a concept with two parents is listed once. No cursor: a larger tree is read by branch. `findings` holds the first 20 of `findings_total`. A cycle without a top concept is listed from one of its concepts.

Without a scheme: `{available: false, reason}`.

## Read and search

### `search(query, filters?, attributes?, top_k?, format?)`

`{result: [{chunk_id, fragment, locator, title, text, score, attributes?}], returned}`. The ranking and the `context` format do not change. `source` and `metadata` leave the hits.

### `read_document(reference, from_line?, max_lines?, max_bytes?, line_numbers?)`

The contract of the current `get`. `reference` replaces `locator` and the older `document`.

## Refresh

### `index(cancel?, workers?)`

Unchanged. The description points to `describe_database` to follow the job, then to `list_documents` with `{"indexed_at": {"gte": <started_at>}}` to see what was indexed again.

## Removed tools

| Removed | Replacement |
| --- | --- |
| `report` | `describe_database`; `list_documents` for the locators |
| `schema` | `describe_attributes` |
| `stat` | `describe_attributes` with `names`; `list_values` for all values |
| `find` | `list_chunks`; the order `stamp` becomes `indexed_at`, `locator` becomes `reading`; `title` and `chunk_id` have no replacement |
| `get` | `read_document` |
| `count` | `count_documents`; `list_values` for `group_by` |
| `documents` | `list_documents`; `describe_documents` |
| `vocabulary` | `list_concepts` |
