---
description: "The MCP tools of duckdb-vectors: describe a knowledge base, count and list its documents, search and read them, group them and refresh the index."
budget: 4100
---
# MCP

The MCP server gives a whole knowledge base to an agent over the
[Model Context Protocol](https://modelcontextprotocol.io): the agent explores it,
searches it, organizes it and keeps notes in it. `duckdb-vectors mcp` starts the
server over stdio: it reads JSON-RPC from stdin and writes to stdout, so any MCP
client spawns it as a local subprocess, with no network and no port. [Manage
knowledge with an agent](manage-knowledge-with-agent-procedure) shows them at
work.

```shell
$ duckdb-vectors mcp                       # serve over stdio (reads a baked index)
```

The server exposes eleven read-only tools, plus `cluster_chunks` to
group the passages. With a configured folder, `index` refreshes the index, and
two more can write approved labels when the manifest allows it. Its settings come
from the usual configuration (`--manifest`, `--database` / `--embeddings` or the
`DUCKDB_VECTORS_*` environment variables):

__Explore__ what the knowledge base holds:

| Tool | Answers |
| --- | --- |
| `describe_database` | What does this knowledge base cover? How far is the indexing? |
| `describe_attributes` | What can I filter on, and how? |
| `list_values` | Which values does an attribute have, and how many documents for each? |
| `list_concepts` | What is the hierarchy of subjects? |
| `count_documents` | How many documents match? |
| `list_documents` | Which documents match? All of them, paged |
| `describe_documents` | What is in these documents, before reading them? |

__Retrieve__ the passages and the texts:

| Tool | Answers |
| --- | --- |
| `search` | Which passages answer this question best? |
| `list_chunks` | Where is this exact name, code or phrase? What do the passages say? Every one that matches, paged |
| `read_document` | What is the exact text of this document? |

__Organize__ the documents:

| Tool | Answers |
| --- | --- |
| `index` | Re-index the configured folder in the background; present only when a folder is configured |
| `cluster_chunks` | Which subjects does it cover? Groups similar passages into a named draft |
| `describe_clusters` | What is each group of similar passages about? |
| `update_vocabulary` | Add approved topics, concepts and aliases; present only with a folder and [`mcp.write`](#write-approved-labels) |
| `assign_labels` | Give an approved label to documents or sections; same conditions |

__Remember__ what was learned:

| Tool | Answers |
| --- | --- |
| `recall` | What was [noted](#the-shape-of-a-recall-result) before? Present only with a folder and a [memory](settings-reference#memory-of-notes) |
| `remember` | Keep [notes](#the-shape-of-a-remember-result) for later sessions; present only with a memory and `memory.write` |
| `correct_notes` | Correct the attributes, status and links of notes; same conditions |
| `review_memory` | What to repair in the notes? Present with `recall` |

At the `initialize` handshake, the server introduces the knowledge base with the
`title` and `description` of the [manifest](settings-reference#the-manifest), so
that an agent connected to several servers can choose. It then tells which tool
answers which question. Each tool declares whether it only reads: `index` and
`cluster_chunks` write the index, `update_vocabulary` and `assign_labels` write
files next to your documents, and none changes a document. Every answer is a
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

## The shared `filters` object

`search`, `count_documents`, `list_documents`, `list_chunks`, `list_values` and `describe_attributes` take the same `filters`, a mapping from an attribute to its conditions, which must all hold:

```json
{"audience": {"eq": "staff"}, "topics": {"in": ["sql", "duckdb"]}}
```

The [filters reference](filters-reference) gives the operators, the built-in fields, and the difference between a document and a passage that match. An error names what is wrong and the valid names.

## Lists and pages

`list_documents`, `list_chunks` and `list_values` return `returned`, `total` and `next_cursor`, null on the last page. Pass it as `cursor` with the same request to get the next page. `limit` is 50 by default and 200 at most, but 20 and 100 for `list_chunks`. Following the cursor returns every item once. A cursor is refused when the index, the filter or the order changed: start again from the first page.

`attributes` names up to 20 attributes to return with each item. Without it, no metadata is returned.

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
| `cluster_drafts` | The names of the saved drafts of groups. |
| `profile` | The shape of the corpus: `formats`, each with its `documents`, `chunks` and `bytes`; `copies`, documents that have the same text or are the transcoded page of the other; `without_heading`, the Markdown pages with no heading. The lists hold the first 20, and `copies_total` and `without_heading_total` count them all. Null before the first indexing. |
| `memory` | `active_notes`, and whether agents may write notes (`writable`). Present with `recall`. |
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

## The shape of a `search` result

`search` takes a `query` string, an optional `top_k` (default 20, the `top_k` setting of the server), an optional `filters` object, optional names of `attributes` to return, and an optional `format` (`json` by default, or `context`). It returns the top-ranked chunks in `result`, best first, and their number in `returned`. It may return fewer than `top_k` under a selective filter: to get every match, use `list_chunks`. With `format="context"` it returns one numbered text block instead, ready to paste into a prompt: each passage carries its id, file, title and text, followed by an instruction to cite as `[(<seqNo>)](citation#<chunk_id> '<source>')`. Each JSON element is an object with these fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `chunk_id` | string | Stable identifier of the chunk, derived from its source and position at index time. |
| `fragment` | string | Readable alias, `document-slug#N`: N is the 1-based rank of the chunk in its document. A re-chunk or a rename changes it; `chunk_id` stays the durable key. |
| `text` | string | The passage itself, to read or quote as grounding. |
| `locator` | string | The scheme-prefixed locator of the document the chunk came from: `file://faq/billing.md`, or `memory://` for injected content. |
| `title` | string | The section heading for Markdown, the document title for text before the first heading, or `Page N` for a PDF page. |
| `attributes` | object | The attributes named in the request, when the chunk carries them. Absent when none is named. |
| `note` | object | The `id`, `status` and `created` of a note of the memory. Absent for a document. Superseded and retired notes come only when `filters` names `memory.status`. |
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

## The shape of a `list_chunks` result

`chunks`, each with `chunk_id`, `fragment`, `locator`, `position`, `title`, `text` and the `attributes` asked. `order` is `reading` (default: by document, then position), or `indexed_at`, the latest first.

To find every use of an identifier, [filter on `text`](filters-reference#exact-strings-and-expressions): `total` is exact, and zero means that no passage has it. With `excerpts=true`, each chunk has `excerpts` instead of `text`: up to five parts, with 80 characters on each side of a match. `…` marks a cut, and `excerpts_truncated` tells that some are left out.

## The shape of a `read_document` result

`read_document` takes a `reference` (a locator, slug, fragment or chunk id), and optional `from_line`, `max_lines`, `max_bytes` and `line_numbers`. It returns `locator`, `slug`, `fragment`, `text` (with line numbers unless disabled), `lines_returned`, `total_lines`, `truncated`, `truncation_reason`, `next_from_line`, `reassembled` (the file was gone, so its chunks were joined) and `stale` (the file is newer than the index). The byte cap defaults to `get_max_bytes`, within `get_hard_max_bytes`; the text is cut at the end of a line.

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

The drafts of groups survive an index. A draft whose text changed is `outdated`:
make it again with `cluster_chunks`.

## The shape of an `index` result

`index` takes optional `cancel` and `workers` (files read at the same time, default 16). It returns the `indexing` object of `describe_database`, without `last_job`: the job it started, or the job that was already running. With `cancel=true`, it asks the running job to stop; `indexing.last_job.status` then gives the outcome.

## Group passages from the agent

`cluster_chunks` groups similar passages and saves the groups as a draft, which has
a name. `describe_clusters` gives what is needed to name each group. A draft changes
neither the documents nor the search, and no language model is called.
[Explore a corpus](document-clustering-workbook) explains the groups.

Unlike `index`, both tools are always registered. `cluster_chunks` needs a
writable database, except with `dry_run`, and refuses to run while an index job is
running.

## The shape of a `cluster_chunks` result

| Argument | Meaning |
| --- | --- |
| `filters` | The chunks to group, all by default |
| `groups` | Maximum number of groups, from 2 to 100. By default, it [follows the number of chunks](document-clustering-workbook#how-many-clusters-are-there) |
| `name` | Name of the draft, `corpus` by default. A draft of the same name is replaced |
| `dry_run` | Return the groups without saving them |
| `delete` | Delete the draft `name` instead |

It returns `saved`, `replaced`, `name`, the numbers of `chunks` and `documents`, and `groups`, the largest first. Each group has its `id`, such as `corpus/1`, its numbers of `chunks` and `documents`, and its distinctive `terms`. A chunk is in one group, and a document can be in several.

Up to 100,000 chunks can be grouped at once. Beyond, select a part with `filters`.

## The shape of a `describe_clusters` result

Without `name`, it returns the `drafts`, the latest first, each with `name`, `created_at`, `state` and its number of `groups`. The `state` is `current`, or `outdated` when the grouped text has changed since, or when chunks came or left.

With a `name`, it returns the same fields, the `request`, and up to 20 `groups`: those you ask by id, or the ten largest. `more` is the number of groups left out.

| Field of a group | Meaning |
| --- | --- |
| `chunks`, `documents` | Its size |
| `terms` | Words that its chunks share, and that are rare elsewhere |
| `headings` | The most frequent headings |
| `passages` | The start of the two most typical passages, with their `chunk_id` |
| `topics`, `concepts` | The labels that its chunks have now, with the share of chunks |
| `main_documents` | The three documents with the most chunks in the group |

To select all the chunks, filter on [`cluster_group`](filters-reference#built-in-fields) in any tool.

## Write approved labels

With `mcp.write: true` in the [manifest](settings-reference#the-manifest) and a
configured folder, the server can keep what a person approved.
`update_vocabulary` adds entries to `.topics.yaml` and `.skos.ttl`, and
`assign_labels` writes the `assigned` key of the
[sidematter](tags-reference#which-keys-are-reserved). Your comments and
your own entries stay. A document that has the label already is counted in
`unchanged`, and nothing is written for it. Filters see new labels after the next
`index`.

The prompt `organise_knowledge_base`, with an optional `subject`, gives an agent
the whole recipe, in the order of the
[cycle](build-knowledge-base-procedure#go-through-the-loop). The agent asks for one
approval, for all its proposals together. When the request of the person delegates
the decision, it writes without waiting, and reports. The prompt is always there:
without the permission to write, it ends with proposals. The [clustering workbook](document-clustering-workbook#how-do-groups-become-labels)
tells the steps.

## The shape of an `update_vocabulary` result

`update_vocabulary` takes 1 to 50 `changes`, and `dry_run`. Each change has an `add`:

| `add` | Other fields |
| --- | --- |
| `topic` | `label`, and optional `id`, `aliases`, `description` |
| `concept` | `label`, and optional `id`, `broader` (its parent), `aliases`, `description` |
| `aliases` | `of`, a topic or a concept, and `aliases` |

It returns `written`, the `files` concerned and the ids of the `entries`. With `dry_run`, `text` has the lines to be added to each file. When one change breaks a rule of the vocabulary, nothing is written and the error says why. The first concept creates the scheme.

## The shape of an `assign_labels` result

| Argument | Meaning |
| --- | --- |
| `label` | A topic, or a concept id, of the vocabulary. Another label is refused, with the closest ones |
| `group` | A group of a draft, such as `corpus/1` |
| `targets` | Instead of `group`: up to 200 locators, or `locator#section_path`, or `locator#page` for a PDF |
| `exclude` | Members to leave out, written as `targets` |
| `share` | With `group`: the part of its sections that gets the label, the best first. 0.25 by default, 1 for all |
| `remove` | Take away a label given by this tool |
| `dry_run` | Return what would change, and write nothing |

It returns the `label`, its `kind`, `written`, the numbers of documents `changed` and `unchanged`, and the first 50 `documents` that change. `skipped` has a `target` and a `reason` for each one that could not change, such as a sidematter file that does not parse: that file stays as it is, and the others go on.

With a `group`, `left_out` is the number of sections that did not get the label. With `dry_run`, `examples` shows up to six sections that would get it, from the best to the weakest, each with its `target` and the start of its `text`. With `remove`, the whole group loses the label.

## The shape of a `recall` result

`recall` takes a `query`, or up to 20 `ids`, or neither: it then gives the latest notes. `filters` works with a question or without. `notes` holds the current notes, 8 by default, and `more` tells that others match.

Each note has its text and attributes, its `links`, and `linked_from`, the notes that link to it. To correct a note, give the `version` you received. An id that no note has is in `unknown`, with the closest ones.

## The shape of a `remember` result

`remember` takes 1 to 20 `notes` and writes all of them or none, without approval. A refusal lists every problem. With `dry_run`, nothing is written. For each note, `notes` gives its `id`, `version`, `outcome` and `searchable`, as [in Python](python-api-reference#keep-notes), then two hints:

- `close` has at most 5 notes that resemble it. `probable_duplicate` marks those that probably say the same thing. It misses some and is wrong on others, so read both notes before you retire one.
- `close_tags` has the tags in use that differ from a new one by a plural or a sign, such as `invoice` and `invoices`. It does not know synonyms.

## The shape of a `correct_notes` result

`correct_notes` takes 1 to 20 `changes`, each with the `id` and the `version` of a note. What is not given stays. `link` adds links, and `unlink` removes ids. The text never changes: write a note that supersedes the old one.

`notes` gives the new `version` and the `outcome`: `corrected`, `unchanged` or `planned`. A note that changed since your version is not touched: it comes back whole in `conflicts`, and the other corrections are made. An invalid correction refuses them all.

## The shape of a `review_memory` result

`review_memory` changes nothing. `counts` has the number of problems of each check, and `items` the first ones, 20 by default, with a share for each check. An item has a `reason`, the `notes` to read, and `values`. Choose the `checks`, or run them all:

| Check | Finds | Usual repair |
| --- | --- | --- |
| `duplicates` | Active notes that probably say the same thing. In a memory of a few notes, expect wrong ones | Retire one |
| `tags` | Tags that differ by a plural or a sign | Correct the less used one |
| `links` | Links to an id that no note has | `unlink` |
| `contradictions` | Active notes that contradict or supersede each other | Retire one |
| `sources` | Notes with a document in `origin` that changed or is missing | Give the id and version alone to confirm, or supersede |
| `files` | Files that are not notes, and ids in two files | A person corrects the file |

Two prompts guide an agent: `remember_session` keeps what a session taught, and `tidy_memory`, with an optional `subject`, repairs what the review finds. Both end with a report. Without `memory.write`, they stop at proposals.

## See also

- [Connect to your agent or editor](connect-guide): when to pick MCP, and when to call the library.
- [CLI reference](cli-reference): the `mcp` verb and its options.
- [Python API reference](python-api-reference): the same store and indexer from code.
- [SQL reference](sql-reference): the `kb_*` views and the reference statements.
- [Upgrade notes](upgrade-reference#mcp-tools): what replaces the former tools.
