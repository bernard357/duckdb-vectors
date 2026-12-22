---
description: "The MCP tools of duckdb-vectors: describe a knowledge base, count and list its documents, search and read them, group them and refresh the index."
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

The server exposes eleven read-only tools, plus `cluster` to regroup the documents
and `index` to refresh the index when a folder is configured. Its settings come
from the usual configuration (`--manifest`, `--database` / `--embeddings` or the
`DUCKDB_VECTORS_*` environment variables):

| Tool | Answers |
| --- | --- |
| `describe_database` | What does this knowledge base cover? How far is the indexing? |
| `describe_attributes` | What can I filter on, and how? |
| `list_values` | Which values does an attribute have, and how many documents for each? |
| `list_concepts` | What is the hierarchy of subjects? |
| `count_documents` | How many documents match? |
| `list_documents` | Which documents match? All of them, paged |
| `describe_documents` | What is in these documents, before reading them? |
| `list_chunks` | What do they say? Every passage that matches, paged |
| `search` | Which passages answer this question best? |
| `read_document` | What is the exact text of this document? |
| `clusters` | Which documents are alike? |
| `cluster` | Regroup the documents by similarity, replacing the previous groups |
| `index` | Re-index the configured folder in the background; present only when a folder is configured |

At the `initialize` handshake, the server introduces the knowledge base with the
`title` and `description` of the [manifest](settings-reference#the-manifest), so
that an agent connected to several servers can choose. It then tells which tool
answers which question. Each tool declares whether it only reads: only `index` and
`cluster` write, and they write the index, never your documents. Every answer is a
JSON object, given as text and as structured content.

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
`index` is followed through `describe_database`, as over stdio.

## Index a folder when the server starts

With `--index FOLDER`, the server indexes that folder into its database when
it starts. Indexing runs in the background: the server answers the client at
once, then serves searches over what is already indexed while the rest is
chunked and embedded. Chunks are written in batches of whole files, so the
first index of a large folder becomes searchable step by step instead of all
at the end. Call `describe_database` to follow the job; while it runs, every tool
that reads the index says that its answer may be incomplete.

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

A failed indexing job does not stop the server: `describe_database` shows the
error, and searches keep working on what was indexed. A missing folder, or one with
nothing left to index, fails the job and keeps the index; with `--foreground`,
the command exits.

## Refresh the index from the agent

When documents are added to the folder or changed, the agent calls the `index`
tool to bring the index up to date, with no CLI and no restart of the server.
The tool takes no folder argument: it re-indexes only the folder the server was
configured with, so an agent cannot index an arbitrary path of the machine.
It returns at once with the state of the job, and the agent calls
`describe_database` until `indexing.state` is `idle` again. To see what was indexed
again, it lists the documents from the start of the job:

```json
{"filters": {"indexed_at": {"gte": "2026-12-08T09:14:02.120000+00:00"}}}
```

A call while a job is running starts nothing: it returns the running job. Pass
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
index. It refuses to run while an index job is running.

`clusters` reads the result back and tells the agent whether the groups it
holds are still current: the state, the parameters of the latest run, and the
groups with their document and chunk counts. A group set in front matter
survives an index and carries `pinned: true`.

## The shape of a `search` result

`search` takes a `query` string, an optional `top_k` (default 20, the `top_k` setting of the server), an optional `filters` object, optional names of `attributes` to return, and an optional `format` (`json` by default, or `context`). It returns the top-ranked chunks in `result`, best first, and their number in `returned`. It may return fewer than `top_k` under a selective filter: to get every match, use `list_chunks`. With `format="context"` it returns one numbered text block instead, ready to paste into a prompt: each passage carries its id, file, title and text, followed by an instruction to cite as `[(<seqNo>)](citation#<chunk_id> '<source>')`. Each JSON element is an object with these fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `chunk_id` | string | Stable identifier of the chunk, derived from its source and position at index time. |
| `fragment` | string | Readable alias, `document-slug#N`: N is the 1-based rank of the chunk in its document. A re-chunk or a rename changes it; `chunk_id` stays the durable key. |
| `text` | string | The passage itself, to read or quote as grounding. |
| `locator` | string | The scheme-prefixed locator of the document the chunk came from: `file://faq/billing.md`, or `memory://` for injected content. |
| `title` | string | The section heading for Markdown, or `Page N` for a PDF page. |
| `attributes` | object | The attributes named in the request, when the chunk carries them. Absent when none is named. |
| `score` | number | The fused Reciprocal Rank Fusion score, higher is better. It is not a probability: compare scores within one result set only. |

```json
{
  "result": [
    {
      "chunk_id": "faq/billing.md:0",
      "fragment": "faq-billing#1",
      "text": "Refunds are processed within 14 days of the request.",
      "locator": "file://faq/billing.md",
      "title": "Refund window",
      "attributes": {"kind": "faq"},
      "score": 0.0328
    }
  ],
  "returned": 1
}
```

With `format="context"`, the same hit becomes:

```text
# Context
1. id: faq/billing.md:0 | fragment: faq-billing#1 | file: faq/billing.md | title: Refund window
Refunds are processed within 14 days of the request.

# Objective
When you use a passage, cite it as [(<seqNo>)](citation#<chunk_id> '<source>'), for example [(1)](citation#faq/billing.md:0 'faq/billing.md').
```

## The shape of a `describe_database` result

`describe_database` takes no argument. It works before the first indexing, with zero documents.

| Field | Meaning |
| --- | --- |
| `title`, `description` | Of the manifest. Without a title, the name of the folder. |
| `documents`, `chunks` | How many there are. |
| `indexed_at` | The latest write, in UTC. |
| `folders`, `topics` | The ten largest, as `{value, documents}`. |
| `sample_titles` | Ten titles of documents. |
| `attributes`, `concepts` | How many there are: zero means that the matching tools have nothing to say. |
| `embedding` | The `model` that built the index, and its `dimensions`. |
| `prefix_fields`, `suffix_fields` | The attributes embedded before and after the text. |
| `clustering` | `current`, `invalidated`, or null without groups. |
| `indexing` | The indexing job, described below. |

The `indexing` object, which `index` also returns, has these fields:

| Field | Meaning |
| --- | --- |
| `state` | `running`, `failed` when it stopped on an error, `idle` otherwise, including before any job. |
| `folder` | The folder of the job, or null before any job. |
| `files_done`, `files_total` | Files read so far, and files to read. |
| `chunks`, `embedded`, `reused` | Chunks written or kept, embedded, and kept with their stored vector. |
| `started_at`, `ended_at` | In UTC, ISO 8601. `ended_at` is null while the job runs. |
| `error` | The error that stopped the job. |
| `last_job` | The saved record of the last run, which survives a restart, or null. Its `status` is `running`, `succeeded`, `failed`, `cancelled` or `interrupted`, when its process is gone. `index` does not return it. |

## The shared `filters` object

`search`, `count_documents`, `list_documents`, `list_chunks`, `list_values` and `describe_attributes` take the same `filters`, a mapping from an attribute to its conditions, which must all hold:

```json
{"audience": {"eq": "staff"}, "topics": {"in": ["sql", "duckdb"]}}
```

The [filters reference](filters-reference) gives the operators, the built-in fields, and the difference between a document and a passage that match. An error names what is wrong and the valid names.

## Lists and pages

`list_documents`, `list_chunks` and `list_values` return `returned`, `total` and `next_cursor`, null on the last page. Pass it as `cursor` with the same request to get the next page. `limit` is 50 by default and 200 at most, but 20 and 100 for `list_chunks`. Following the cursor returns every item once. A cursor is refused when the index, the filter or the order changed: start again from the first page.

`attributes` names up to 20 attributes to return with each item. Without it, no metadata is returned.

## The shape of a `describe_attributes` result

Without `names`, one entry per attribute, the most frequent first:

```json
{"name": "topics", "type": "string", "list": true, "documents": 180}
```

With 1 to 10 `names`, each entry also has `level` (`document`, or `section` when it differs inside a document), `missing` (documents without it), `distinct`, `shape` (the first and last values), `top_values` (ten, with their documents), the valid `operators`, and an `example` filter that works as given. With `filters`, the figures are about the matching documents.

## The shape of a `list_values` result

`list_values` takes an `attribute`, and an optional `prefix`. It returns `values`, each with its `documents` and `chunks`, the most frequent first. A document counts once for each of its values, so the sum can exceed the number of documents. A value longer than 200 characters is cut and marked `truncated`.

## The shape of a `list_concepts` result

`list_concepts` returns the [concept scheme](organize-concepts-with-skos-procedure) as a tree, from `root` or from the top concepts, over `depth` levels (default 2, the root included) and at most `limit` concepts (default 50, maximum 200):

```json
{"id": "kb:database", "label": "database", "level": 1, "broader": [], "documents": 1, "documents_under": 2}
```

`documents_under` counts the concept and everything narrower: it is the number of documents that `{"skos.subject": {"under": "kb:database"}}` selects. `findings` lists the first 20 problems of the scheme, out of `findings_total`. Without a scheme, `available` is false and `reason` says why.

## The shape of a `count_documents` result

`{"documents": 42, "chunks": 318}`: the matching documents, and all the chunks they hold.

## The shape of a `list_documents` result

`documents`, each with `locator`, `title`, `chunks`, `indexed_at` and the `attributes` asked. `order` is `locator` (default), `title`, or `indexed_at`, the latest first.

## The shape of a `describe_documents` result

`describe_documents` takes 1 to 20 `locators`. Each document has its `locator`, `title`, `chunks`, `characters`, `indexed_at`, `attributes` and `outline`: the `title`, `position` and `chunks` of its sections. Long answers are cut: `attributes_truncated` names the attributes cut to 200 characters, and `outline_truncated` is true when sections are missing, beyond 100 for one document or 400 in all.

## The shape of a `list_chunks` result

`chunks`, each with `chunk_id`, `fragment`, `locator`, `position`, `title`, `text` and the `attributes` asked. `order` is `reading` (default: by document, then position), or `indexed_at`, the latest first.

## The shape of a `read_document` result

`read_document` takes a `reference` (a locator, slug, fragment or chunk id), and optional `from_line`, `max_lines`, `max_bytes` and `line_numbers`. It returns `locator`, `slug`, `fragment`, `text` (with line numbers unless disabled), `lines_returned`, `total_lines`, `truncated`, `truncation_reason`, `next_from_line`, `reassembled` (the file was gone, so its chunks were joined) and `stale` (the file is newer than the index). The byte cap defaults to `get_max_bytes`, within `get_hard_max_bytes`; the text is cut at the end of a line.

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
`truncated`. An unknown id is an error. To select the documents of a group in
another tool, filter with `{"cluster": {"eq": "c-7f3a2b1e"}}`, or `noise` for
those left out.

## The shape of an `index` result

`index` takes optional `cancel` and `workers` (files read at the same time, default 16). It returns the `indexing` object of `describe_database`, without `last_job`: the job it started, or the job that was already running. With `cancel=true`, it asks the running job to stop; `indexing.last_job.status` then gives the outcome.

## See also

- [Connect to your agent or editor](connect-guide): when to pick MCP, and when to call the library.
- [CLI reference](cli-reference): the `mcp` verb and its options.
- [Python API reference](python-api-reference): the same store and indexer from code.
- [SQL reference](sql-reference): the `kb_*` views and the reference statements.
- [Upgrade notes](upgrade-reference#mcp-tools): what replaces the former tools.
