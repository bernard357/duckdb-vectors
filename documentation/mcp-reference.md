---
description: "The MCP tools of duckdb-vectors, with the JSON shape of the search, find, get, count, schema, stat, vocabulary, documents, clusters, report, cluster and index results."
budget: 3300
---
# MCP

The third surface turns retrieval into a tool an agent can call over the
[Model Context Protocol](https://modelcontextprotocol.io). `duckdb-vectors mcp`
starts a Model Context Protocol server over stdio: it reads JSON-RPC from
stdin and writes to stdout, so any MCP client — Docker Agent, Claude Desktop,
Claude Code, Cursor — spawns it as a local subprocess and talks to it
in-process, with no network and no port. It is the same serving path
as the SDK and CLI, exposed as callable tools.

```shell
$ duckdb-vectors mcp                       # serve over stdio (reads a baked index)
```

The server exposes ten read-only tools, plus `cluster` to regroup the documents
and `index` to refresh the index when a folder is configured. They are backed
by a `VectorStore` resolved from the usual configuration (`--manifest`,
`--database` / `--embeddings` or the `DUCKDB_VECTORS_*` environment variables):

| Tool | Does |
| --- | --- |
| `search` | Hybrid semantic + keyword search over the knowledge base, with optional filters; one ranked set of chunks, no cursor |
| `find` | Every chunk matching filters, in one of four stable orders (default most recent change), paged with an opaque cursor |
| `get` | A whole document by reference, with line numbers and caps |
| `count` | Number of chunks matching filters, optionally grouped by one attribute |
| `schema` | The attributes available as filters, with their type, coverage, origin and operators |
| `stat` | KB-wide values, distributions and a valid example filter for selected attributes |
| `vocabulary` | The SKOS subjects of the corpus, with counts, hierarchy and validation findings |
| `documents` | The indexed documents with their chunk counts, filtered by a path prefix and capped |
| `clusters` | The document groups with their state, the latest parameters and a pinned flag; the members of one group |
| `report` | Meta-information: database path, backend, dimensions, counts of chunks, documents, topics and subjects, sources, and the state of the indexing job |
| `cluster` | Regroup the documents by embedding similarity, replacing the previous groups |
| `index` | Re-index the configured folder in the background, with `cancel` and `workers`; present only when a folder is configured |

The server is self-describing at the `initialize` handshake: alongside the
per-tool descriptions it returns a server-level `description` and an
`instructions` block that frame the tools together — scope the index with
`report`, learn attributes with `schema` and `stat` and subjects with
`vocabulary`, then ground answers with `search`, enumerate in the order you
need with `find` or count with `count`, call `index` after documents were
added or changed, then `cluster` and `clusters` to regroup the archive and
read the groups back. No tool
changes your documents: the read-only tools only read the index (opening it for
`search` or `report` can create an empty database file), and `index` writes the
index only. All tools return JSON, so a client gets that guidance even with no
skill or docs wired in.

A client wires it in by command, not by discovery. For example, a Docker Agent
`mcp` toolset points at the command directly:

```yaml
toolsets:
  - type: mcp
    command: duckdb-vectors
    args: ["mcp"]
    env:
      DUCKDB_VECTORS_DATABASE: /app/vectors.duckdb
```

See the [Docker Agent guide](docker-agent-guide.md) for a complete, runnable
integration. Stdio is the default transport, which fits the co-located
subprocess model; `--http` serves the same tools over Streamable HTTP for
clients that expect a URL instead.

## Serve over HTTP

`--http` serves the same tools over Streamable HTTP, so several clients share
one process, one warm index and one loaded model; it binds loopback only:

```shell
$ duckdb-vectors mcp --http                    # http://127.0.0.1:8000/mcp
$ curl -s http://127.0.0.1:8000/health
{"status": "ok"}
```

`--host` defaults to `127.0.0.1` and accepts only a loopback address;
`--port` defaults to 8000, and 0 picks a free port. `/health` answers without
touching the index. There is no TLS and no authentication, so any local
process can reach the port: the Origin/Host checks only stop a browser page
from rebinding DNS to it. Their allowlists default to the loopback names on
any port, and `DUCKDB_VECTORS_ALLOWED_ORIGINS` / `DUCKDB_VECTORS_ALLOWED_HOSTS`
override them with comma-separated values (`:*` matches any port). A foreign
`Origin` gets 403, a foreign `Host` 421.

Each tool call still opens its own store, over the one shared embedder, and
`index` remains the single writer, followed through `report` as over stdio.

## Index a folder when the server starts

With `--index FOLDER`, the server indexes that folder into its database when
it starts. Indexing runs in the background: the server answers the client at
once, then serves searches over what is already indexed while the rest is
chunked and embedded. Chunks are written in batches of whole files, so the
first index of a large folder becomes searchable step by step instead of all
at the end. Call `report` to follow the job; while it runs, `search` says that
its results may be incomplete.

```shell
$ duckdb-vectors mcp --index docs/               # serve at once, index in the background
$ duckdb-vectors mcp --index docs/ --foreground  # index first, then serve
```

With `--foreground`, the server indexes the whole folder before it answers the
client, as it did before background indexing. A search then always sees the
complete index, but the first index of a large folder can take longer than the
start-up time an MCP client allows, and the client gives up. In both modes
indexing is incremental: an unchanged folder is re-read but nothing is
re-embedded or rewritten. The index report goes to stderr, because stdout
carries the protocol.

A failed indexing job does not stop the server: `report` shows the error, and
searches keep working on what was indexed.

## Refresh the index from the agent

When documents are added to the folder or changed, the agent calls the `index`
tool to bring the index up to date, with no CLI and no restart of the server.
The tool takes no folder argument: it re-indexes only the folder the server was
configured with, so an agent cannot index an arbitrary path of the machine.
It returns at once with the live fields of the `indexing` object described
under `report`, and the agent calls `report` until `state` is `idle` again. A
call while a job is running starts nothing: it returns the running job. Pass
`cancel=true` to ask the running job to stop at its next batch boundary; the
batches already written stay in the index, and a later call resumes cheaply
through etag reuse.

The tool is registered only when a folder is configured: `--index FOLDER`, or
a manifest that names its `pages`. A search-only server keeps its read-only tools.
With a manifest alone, the server does not index at start-up; it waits for a
call of `index`. Sub-folders are indexed unless `--no-recursive` is given or the
manifest says `recursive: false`.

```shell
$ duckdb-vectors mcp --index docs/          # index at start-up, refresh with `index`
$ duckdb-vectors --manifest kb/ mcp         # refresh the manifest's pages with `index`
```

The job indexes exactly as `duckdb-vectors index` does: with the chunking
settings of the manifest and without the files it excludes, such as the work
folder. Indexing is incremental, so a refresh after a few new files embeds
those files only. `index` writes the database, so leave it out of the tools a
client approves automatically and confirm each call.

A successful index invalidates every derived cluster: the values set by hand
survive, the state record becomes `invalidated`, and `clusters` reports it.
Call `cluster` afterwards to regroup the archive.

## Regroup the archive from the agent

`cluster` groups documents by embedding similarity, with the same contract as
`duckdb-vectors cluster`: `threshold`, `min_size`, `force` and `dry_run`. It
writes `$.cluster` and `$.cluster_label` and replaces the groups of the previous
run, so only the latest parameters are kept and a group id may change. Unlike
`index` it is always registered: it needs a writable database, not a folder to
index. It refuses to run while an index job is running: wait for
`report().indexing.state` to be `idle`.

`clusters` reads the result back and tells the agent whether the groups it
holds are still current: the state, the parameters of the latest run, and the
groups with their document and chunk counts. A group set in front matter
survives an index and carries `pinned: true`.

## The shape of a `search` result

`search` takes a `query` string, an optional `top_k` (default 20, the `top_k` setting of the server), an optional `filters` object and an optional `format` (`json` by default, or `context`). It returns a JSON array of the top-ranked chunks, best first, with `returned` as the number of hits. With `format="context"` it returns one numbered text block instead, ready to paste into a prompt: each passage carries its id, file, title and text, followed by an instruction to cite as `[(<seqNo>)](citation#<chunk_id> '<source>')`. Each JSON element is an object with these fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `chunk_id` | string | Stable identifier of the chunk, derived from its source and position at index time. |
| `fragment` | string | Readable alias, `document-slug#N`: N is the 1-based rank of the chunk in its document. A re-chunk or a rename changes it; `chunk_id` stays the durable key. |
| `text` | string | The passage itself, to read or quote as grounding. |
| `locator` | string | The scheme-prefixed locator of the document the chunk came from: `file://faq/billing.md`, or `memory://` for injected content. |
| `source` | string | Deprecated name of `locator`, with the path only; kept for one release. |
| `title` | string | The section heading for Markdown, or `Page N` for a PDF page. |
| `metadata` | object | The front matter of the source document, plus the `section_path` of the heading for Markdown. Empty when the document had none. |
| `score` | number | The fused Reciprocal Rank Fusion score, higher is better. It is not a probability: compare scores within one result set only. |

```json
[
  {
    "chunk_id": "faq/billing.md:0",
    "fragment": "faq-billing#1",
    "text": "Refunds are processed within 14 days of the request.",
    "locator": "file://faq/billing.md",
    "source": "faq/billing.md",
    "title": "Refund window",
    "metadata": {"kind": "faq", "section_path": "Refund window"},
    "score": 0.0328
  }
]
```

With `format="context"`, the same hit becomes:

```text
# Context
1. id: faq/billing.md:0 | fragment: faq-billing#1 | file: faq/billing.md | title: Refund window
Refunds are processed within 14 days of the request.

# Objective
When you use a passage, cite it as [(<seqNo>)](citation#<chunk_id> '<source>'), for example [(1)](citation#faq/billing.md:0 'faq/billing.md').
```

While the server indexes a folder in the background, the array keeps this
shape, the result carries `"indexing": "running"` in its `_meta` object, and
the text content ends with a notice that the index is being built and the
results may be incomplete.

## The shape of a `report` result

`report` takes no argument. It returns one JSON object:

| Field | Type | Meaning |
| --- | --- | --- |
| `db_path` | string | Path of the DuckDB file behind the index. |
| `backend` | string | The embedding backend that produced the vectors. `search` refuses another model than the one that built the database. |
| `dimensions` | integer | The width of the embedding vectors. |
| `chunks` | integer | The number of chunks in the index. Zero means an empty index. |
| `documents` | integer | The number of documents, one per distinct `locator`. |
| `topics` | integer | The number of distinct topics, as `kb_topics` lists them. |
| `subjects` | integer | The number of distinct SKOS subjects, as `kb_subjects` lists them. |
| `document_locators` | array of strings | The sorted list of distinct `locator` values. |
| `sources` | array of strings | Deprecated name of `document_locators`, with the path only; kept for one release. |
| `indexing` | object | The state of the indexing job that `--index` or the `index` tool starts, described below. |

The `indexing` object has these fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `state` | string | `running` while the job runs, `failed` when it stopped on an error, `idle` otherwise, including before any job has run. |
| `folder` | string or null | The folder of the last job, or null before any job has run. |
| `files_done` | integer | Files chunked so far. |
| `files_total` | integer | Files to index in the folder. |
| `chunks` | integer | Chunks written or kept so far. |
| `embedded` | integer | Chunks embedded so far. |
| `reused` | integer | Chunks that reused a stored vector. |
| `started_at` | string or null | When the job started, in ISO 8601. |
| `ended_at` | string or null | When the job ended, in ISO 8601; null while it runs. |
| `error` | string or null | The error that stopped the job, when `state` is `failed`. |
| `last_job` | object or null | The persisted record of the last indexing run, or null when the database has none. It survives a restart. |

`last_job` is additive: `state`, `folder`, counters and timestamps keep their meaning for the running job. The record has `version`, `run_id`, `status`, `folder`, `recursive`, `started_at`, `updated_at`, `files_done`, `files_total`, `chunks`, `embedded`, `reused`, `written`, `pruned` and `error`. `status` is `running`, `succeeded`, `failed`, `cancelled` or `interrupted`; a `running` record left by a process that is gone is reported as `interrupted` the next time the database is opened for writing.

```json
{
  "db_path": "vectors.duckdb",
  "backend": "local:minishlab/potion-multilingual-128M",
  "dimensions": 256,
  "chunks": 1204,
  "documents": 48,
  "topics": 17,
  "subjects": 0,
  "document_locators": ["file://faq/billing.md", "file://faq/limits.md"],
  "sources": ["faq/billing.md", "faq/limits.md"],
  "indexing": {
    "state": "running",
    "folder": "docs",
    "files_done": 12,
    "files_total": 48,
    "chunks": 310,
    "embedded": 310,
    "reused": 0,
    "started_at": "2026-12-08T09:14:02+00:00",
    "ended_at": null,
    "error": null,
    "last_job": null
  }
}
```

## The shared `filters` object

`search`, `find` and `count` take the same `filters` object: a mapping from
attribute path to a mapping of operators. The top level is AND, and each
attribute's operators are AND-combined. Operators are `eq`, `ne`, `in`, `nin`,
`all`, `exists`, `gt`, `gte`, `lt`, `lte`, `prefix`, `contains` and `type`;
`in`, `nin` and `all` take lists, `exists: false` means absence, and string
operators accept `caseInsensitive: true`. Values are typed and never coerced.
A list can mix types: `{"in": ["staff", 3]}` matches the string `staff` or the
number `3`. An empty list returns a corrective error.
Array attributes match on any element, except `all`, which requires every
value; write their path with or without the final `[*]`: `topics` and
`topics[*]` are the same filter. Missing attributes never match `ne` or `nin`.
Call `schema` and `stat` for valid paths and values; an unknown attribute or
operator returns a corrective error.

```json
{"audience": {"eq": "staff"}, "topics": {"in": ["sql", "duckdb"]}}
```

The reserved `document.locator`, `document.path` (deprecated) and `document.title` attributes are present: `{"document.locator": {"prefix": "file://src/"}}` scopes a search to a repository subtree.

## The shape of a `schema` result

`schema` takes an optional `prefix` and `limit` (default 100, maximum 500). It
returns the attributes produced by the last indexing job, not SQL views or
statements:

| Field | Type | Meaning |
| --- | --- | --- |
| `path` | string | Dotted, `$.`-prefixed metadata path, with `[*]` for arrays. |
| `kind` | string | `scalar` or `array`. |
| `type` | string | `string`, `number`, `boolean`, `date` or `mixed`. |
| `coverage` | integer | Number of chunks carrying the attribute. |
| `filterable` | boolean | Whether the filter compiler accepts it. |
| `origin` | string | `core` (indexer-attached) or `projected`. |
| `operators` | array of strings | Operators valid for this attribute. |

## The shape of a `stat` result

`stat` takes one to ten attribute paths, with or without the leading `$.`. It
returns a mapping from each requested name to KB-wide `kind`, `type`,
`coverage`, `distinct`, `top_values` with counts, a distribution `shape`,
`sample` values and one valid `example` filter. It has no filter argument;
use `count` for conditional questions. Figures that were not generated by the
current index are reported as unavailable rather than returned as empty.

## The shape of a `find` result

`find` requires a non-empty `filters` object, and accepts `limit` (default 20,
maximum 100), an opaque `cursor` and an `order`. `order` is a closed enum of
`stamp` (the default), `locator`, `title` and `chunk_id`; any other value is
rejected with the four valid values named. It returns full chunks with
`returned`, `has_more` and a `next_cursor` when more remain. Every chunk
satisfies the filters.

The order selects the sort tuple, and paging uses that whole tuple as a keyset,
not an offset:

| `order` | Sort expression |
| --- | --- |
| `stamp` (default) | `stamped_at DESC, chunk_id ASC` |
| `locator` | `locator ASC, position ASC, chunk_id ASC` |
| `title` | `title ASC, locator ASC, position ASC, chunk_id ASC` |
| `chunk_id` | `chunk_id ASC` |

Use `locator` to read a document in section order, `title` to group chunks under
their heading, and `chunk_id` for stable identity order. Chunks that share the
named value are separated by the remaining tuple, so paging produces every
matching chunk exactly once on an unchanged index.

Each returned chunk also carries its `fragment`.

The cursor is opaque version 2. It carries `order`, the full last sort tuple, a
hash of the filter object and an index identity. A cursor is rejected as stale
when its version, order, filter hash or index identity differs from the
request; the error names the order and asks the agent to restart paging from
the first page. A version 1 cursor is rejected the same way. `search` does not
page: it returns one ranked set and may return fewer than `top_k` hits under a
selective filter.

## The shape of a `get` result

`get` takes a `locator` reference (a locator, slug, fragment or chunk id; `document` is the deprecated parameter name) plus optional `from_line`, `max_lines`, `max_bytes` and `line_numbers`. It returns `locator` (`source` is the deprecated name, with the path only), `slug`, `fragment`, `text` (line-numbered unless disabled), `lines_returned`, `total_lines`, `truncated`, `truncation_reason`, `next_from_line`, `reassembled` and `stale`. The byte cap defaults to `get_max_bytes`, clamped to `get_hard_max_bytes`; truncation cuts at a line boundary.

## The shape of a `count` result

`count` takes `filters`, optional `group_by`, and for grouped calls optional `limit` (default 20, maximum 100) and an opaque `cursor`. Without grouping it returns `{"count": 42, "unit": "chunks"}`. Grouped with neither `limit` nor `cursor`, it adds `groups` (typed values with counts, at most 20), `other` and `truncated`, unchanged. With `limit` or `cursor` it pages groups in `count DESC, value ASC, type ASC` order and returns `groups`, `returned`, `has_more` and `next_cursor`; `other` and `truncated` are omitted on every paged response, including the last. A cursor bound to a different filter, `group_by` or index is stale. Array attributes contribute to each value, so group counts may exceed the total. `count(filters)` agrees with the chunks `find(filters)` returns.

## The shape of a `vocabulary` result

<!-- example: skip, this source is the scheme, not the document -->
`vocabulary` takes optional `root`, `depth` (1 to 3), `prefix` and `limit`. It
returns `concepts` with `iri`, `pref_label`, `level`, `broader`, `narrower` and
a chunk count, plus `roots`, `validation` findings, `source` identity,
`returned` and `truncated`, all as JSON. With no configured scheme it returns
`available: false` and leaves the other tools working.

## The shape of a `documents` result

`documents` takes an optional `prefix` and `limit` (default and maximum 100).
It returns indexed documents by locator as `documents` (each with `locator`
and `chunks`), `returned` and `has_more`. Use it to scope a search by
`document.locator`.

## The shape of a `cluster` result

`cluster` takes optional `threshold` (0 to 2, default 0.25), `min_size`
(minimum 1, default 3), `force` and `dry_run`. It returns the `ClusterReport`
of the CLI: `threshold`, `min_size`, `documents`, `chunks`,
`clustered_documents`, `noise_documents`, `noise_chunks`, `skipped` (the
documents whose cluster was set by hand), `clusters` (each with `id`, `label`,
`medoid`, `documents` and `chunks`) and `written`, false on a dry run.

## The shape of a `clusters` result

`clusters` takes optional `cluster` (one group id), `prefix` (on the id) and
`limit` (1 to 1000, default 100). It returns `available`, `state` (`current`,
`invalidated` or `unknown`), `invalidated_at`, `parameters` (the latest run:
`threshold`, `min_size`, `generated_at`, `documents`, `noise_documents`, or
null), `clusters` (each with `id`, `label`, `medoid`, `documents`, `chunks` and
`pinned`; the one selected by id also has `members`), `returned` and
`truncated`. An unknown id is an error; `noise` is read with
`find(filters={"cluster": "noise"})`.

## The shape of an `index` result

`index` takes an optional `cancel` flag. It returns the live fields of the `indexing` object of `report`, with `state` set to `running` when it starts a job: the job it started, or the job that was already running. With `cancel=true`, it asks the running job to stop and returns its current state; `report().indexing.last_job.status` gives the outcome once it has stopped. Follow the job with `report`.

## See also

- [Connect to your agent or editor](connect-guide): when to pick MCP, and when to call the library.
- [CLI reference](cli-reference): the `mcp` verb and its options.
- [Python API reference](python-api-reference): the same store and indexer from code.
- [SQL reference](sql-reference): the `kb_*` views and the reference statements.
