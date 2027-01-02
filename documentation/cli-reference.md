---
description: "The duckdb-vectors command: its global options, its 35 commands in workflow order, their options and exit codes."
budget: 7200
pageClass: option-tables
---
# CLI
The `duckdb-vectors` command covers the whole life of a knowledge base with one flat list of 35 commands, each doing one thing. `report` and `init-skos` are deprecated aliases of `status` and `assess-skos --template`. Run `duckdb-vectors --help` to list them, `duckdb-vectors <command> --help` for the options of one command, and `duckdb-vectors --version` for the tag-derived package version.

The package also installs `dv`, a short alias for the same command: `dv search "how do retries work?"` behaves exactly like the long form. Keep `duckdb-vectors` in scripts, MCP configs and the Dockerfile.
## Overview
The commands read the optional [manifest](settings-reference#the-manifest) `.duckdb-vectors.yaml` of the knowledge base, and honor the precedence flag > `DUCKDB_VECTORS_*` variable > manifest > default. Without a manifest, they behave as if every key had its default:

```shell
$ cd my-kb && duckdb-vectors init           # writes .duckdb-vectors.yaml
$ duckdb-vectors annotate                   # contexts of every section and PDF page
$ duckdb-vectors index                      # pages, database, embeddings and tags come from the manifest
$ duckdb-vectors search "how do retries work?"
$ duckdb-vectors status                     # the six stages, and the next command
```

Steps are never chained, so the cost of model calls stays explicit. A command that lacks an input, such as questions or a split, fails with the command that produces it.
## Global options

These go before the name of the command:

<!-- options: global -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--manifest` | text | none | A manifest file, or a folder that holds .duckdb-vectors.yaml. Default: DUCKDB_VECTORS_MANIFEST, then a walk up from this folder. |
| `--version` | flag | none | Show the version and exit. |

<!-- end -->

## Option tables

The tables come from the code, so they match the release that this page describes.

- `setting` in the column of defaults means that the option replaces a [setting](settings-reference). Without the option, the value comes from the environment, the manifest or the default.
- Options go after the name of the command. A name in capitals is an argument, given without a dash.
- Every command writes its report on stdout, and its progress and hints on stderr.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Done. |
| 1 | `annotate --check` found stale pages, `sql --check` found a finding, `move-tags-to-*` found a collision, `doctor` found a failing check, or an offline model is missing. |
| 2 | Invalid usage, manifest or settings, or a missing SDK; the message names the key, the file or the extra to install. |
| 3 | Batch jobs are pending: run the same command again later. |

## Commands

### init

`duckdb-vectors init [FOLDER]` writes a commented manifest in `FOLDER` (default: the current folder). It refuses to overwrite one without `--force`. The file has the schema modeline, `pages: .` or the folder given with `--pages`, `recursive: true`, `database: vectors.duckdb`, `work: .duckdb-vectors`, the default `local:` model, `prefix.fields` and `suffix.fields` filled with the reserved keys found in existing sidematter files (`breadcrumbs` and `context` before the text, `notes` after it) and `bm25: true` when any is found, a commented `annotation` block with the attributes of each provider, a commented `prompts` section that names the reference file of each prompt, and a commented `batch` block. It runs no model, downloads nothing and prints a hint to add `.duckdb-vectors/` to `.gitignore`.

<!-- options: init -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `FOLDER` | text | `.` | Folder of the knowledge base. |
| `--pages` | text | none | Folder of the documents, when it is not the folder of the manifest. |
| `--force` | flag | off | Overwrite an existing file. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### assess-skos

Proposes a [concept scheme](organize-concepts-with-skos-procedure) for your pages: at most 20 concepts, on three levels, with no model. It writes `.skos.ttl` and its policy `.skos.yaml` at the root of the pages, and adds `skos.scheme` to the manifest. If one of the files exists, it prints the proposal, writes nothing and exits with 1. A [list of topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics) that you have reviewed is used as a start.

<!-- options: assess-skos -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `FOLDER` | text | none | Folder of pages to assess (default: the pages of the manifest, else this folder). |
| `--name` | text | none | Name in the namespace urn:local:&lt;name&gt;: (default: the folder name). |
| `--check` | flag | off | Check the scheme in use against its policy instead. Exit 1 on a finding. |
| `--force` | flag | off | Replace a curated .skos.ttl and .skos.yaml. |
| `--dry-run` | flag | off | Print the proposal, write nothing. |
| `--language` | text | none | Language tag of the labels, such as fr (default: the language of the pages). |
| `--skos-scheme` | text | setting | SKOS concept scheme, a Turtle file (default: DUCKDB_VECTORS_SKOS_SCHEME, then skos.scheme of the manifest). |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### assess-topics

Proposes a flat [list of topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics) in `.topics.yaml`, in the same way, and adds `topics.scheme` to the manifest. With `--check`, it verifies the identifiers, the labels, the other names, the descriptions, the limit of 50 topics, and the `topics` of the pages. After [`explore`](#explore), the report of both commands shows the clusters that each name covers, when it is in a quarter of their passages, and lists in `uncovered_clusters` those that no name covers.

<!-- options: assess-topics -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `FOLDER` | text | none | Folder of pages to assess (default: the pages of the manifest, else this folder). |
| `--max-topics` | integer | `20` | The bound of the proposed list: a vocabulary that covers every page with everything retrieves nothing. |
| `--check` | flag | off | Check the vocabulary in use instead: its shape, and the page topics it does not define. Exit 1 on a finding. |
| `--force` | flag | off | Replace a curated .topics.yaml. |
| `--dry-run` | flag | off | Print the proposal, write nothing. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### init-skos

[Deprecated](upgrade-reference): `duckdb-vectors init-skos [FOLDER]` runs `assess-skos --template` and warns on stderr; use `assess-skos`, which reads the pages.

<!-- options: init-skos -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `FOLDER` | text | none | Root of the knowledge base (default: the folder of the manifest, else this folder). |
| `--name` | text | none | Name in the namespace urn:local:&lt;name&gt;: (default: the folder name). |
| `--check` | flag | off | Check the scheme in use against its policy instead. Exit 1 on a finding. |
| `--skos-scheme` | text | setting | SKOS concept scheme, a Turtle file (default: DUCKDB_VECTORS_SKOS_SCHEME, then skos.scheme of the manifest). |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### config

`duckdb-vectors config` prints the resolved settings, the origin of each value (flag, environment, manifest or default) and the provider attributes that are active. `--schema` prints the JSON Schema of the manifest.

<!-- options: config -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--schema` | flag | off | Print the JSON Schema of the manifest. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### fetch-models

`duckdb-vectors fetch-models MODEL... --to DIR` fills a [model folder](embedders-reference#offline-use) for offline use.

<!-- options: fetch-models -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `MODELS` | text | required | Embeddings models, as a manifest names them. |
| `--to` | text | required | The model folder to fill. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### status

`duckdb-vectors status` is to a knowledge base what `git status` is to a repository. It writes nothing and calls no model. It reports:

- `stages`: the six stages of the [cycle](build-knowledge-base-procedure#go-through-the-loop), each with its `state` (`done`, `to do`, `to do again` or `not checked`), the `reason` and a `command`. `paid` marks a command that can call a paid model, and `alternative` gives another one, such as a free one;
- `ready`: whether search can answer now. The stages after `index` are `optional`;
- `next`: the command of the first stage to do. Unfinished batch jobs come before;
- `pages`: the files that changed since the last indexing, in all the formats that `index` reads: `not_indexed`, `modified`, `deleted`, `relabelled` when only the sidematter changed, and `unreadable`. A renamed file is one deleted and one not indexed;
- the manifest in use, the SKOS scheme and its findings, and the database, with the state of its [clusters](#explore): `current`, or `outdated` when the text has changed since;
- the questions that `evaluate-retrieval` would read and their split, the batch jobs, and the latest retrieval results.

`--documents` also lists the indexed sources. An index made by an earlier release has no record of its files, so `status` asks to run `index` once.

<!-- options: status -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--documents`, `--sources` | flag | off | List the indexed documents. |
| `--skos-scheme` | text | setting | SKOS concept scheme, a Turtle file (default: DUCKDB_VECTORS_SKOS_SCHEME, then skos.scheme of the manifest). |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### report

[Deprecated](upgrade-reference): `duckdb-vectors report` prints the database path, backend, dimensions, chunk count, prefix and suffix fields and indexed sources. Use `status`, which adds the pages, the questions and the next command; `report` is hidden from `--help` and is removed in a later release.

<!-- options: report -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### doctor

`duckdb-vectors doctor` checks the installation and the knowledge base, and prints a `check`, `status` (`ok`, `warn` or `fail`), `detail` and `fix` table. It probes the Python (3.12+) and DuckDB versions, the `fts` and `markdown` extensions, the embedder and its offline model files, the database file, schema, embedding model, dimensions and lock, the manifest and its paths, the work folder, the last index job, the missing or stale annotations, and the `duckdb-vectors` command on `PATH` used by `duckdb-vectors mcp`. `check` is a stable identifier for agents; `--output json` or `yaml` returns `{check, status, detail, fix}` objects, with the exact next command or `null` as `fix`. It exits 1 on a failing check, and it is read-only: it never creates the database, loads a model or changes the knowledge base.

<!-- options: doctor -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--output` | `table`, `json`, `yaml` | `table` | Output format: table, json or yaml. |

<!-- end -->

### index

`duckdb-vectors index [FOLDER]` chunks every file of the pages that a [chunker](chunkers-reference) reads, embeds the chunks and writes them to the database. `FOLDER` is optional when the manifest names `pages`. It embeds only what changed since the last run, or everything when the embedding model changed, and never indexes the manifest, the work folder or the database file. With `skos.scheme`, it resolves the concepts of each chunk into the reserved `skos` key, and writes the graph tables; a scheme that does not parse stops it. When `prefix.fields` or `suffix.fields` projects `$.breadcrumbs` or `$.notes`, run `annotate` first: it writes them to the sidematter, and `index` only reads them. A successful index invalidates the derived clusters (a value set by hand in front matter survives): regroup with `cluster`.

With a `batch` section and a `bedrock:` embeddings model, `index` exits with status 3 while batch jobs run.

The index is protected when documents are out of reach:

- a folder that is missing or cannot be read stops the command with status 2, and the index is unchanged;
- a folder with nothing left to index stops it with status 1, unless you give `--allow-empty`;
- a missing DuckDB extension that cannot be installed stops it with status 1, and no passage is removed: [prepare the machine](setup-air-gapped-procedure);
- a file or a sub-folder that cannot be read keeps its passages, and `skipped.unreadable` counts it. The exit status stays 0.

<!-- options: index -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `FOLDER` | text | none | Folder of pages. Optional when the manifest names `pages`. |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--recursive`, `--no-recursive` | flag | setting | Recurse into sub-folders (default: the manifest, else on). |
| `--prefix-field` | text | none | Field to embed before each chunk, as 'label: $.path' read from the front matter or sidematter file. Repeat for several fields. |
| `--suffix-field` | text | none | Field to embed after each chunk, as 'label: $.path', such as 'notes: $.notes'. Repeat for several fields. |
| `--bm25`, `--no-bm25` | flag | setting | Also match the projected fields in keyword search (default: DUCKDB_VECTORS_BM25, then the manifest). |
| `--skos-scheme` | text | setting | SKOS concept scheme, a Turtle file (default: DUCKDB_VECTORS_SKOS_SCHEME, then skos.scheme of the manifest). |
| `--drop-repeated-lines`, `--keep-repeated-lines` | flag | setting | Drop the running headers and footers of PDF pages (default: DUCKDB_VECTORS_DROP_REPEATED_LINES, then the manifest, then drop). |
| `--no-batch` | flag | off | Send the requests online for this run. |
| `--workers` | integer | `16` | Files read ahead of chunking, for network shares (default: 16). |
| `--allow-empty` | flag | off | Accept a folder with nothing to index, and empty the index. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### search

`duckdb-vectors search QUERY` runs the hybrid search and prints the ranked hits, each with its `fragment` alias next to the nested `chunk_id`. On a terminal it prints one block per hit by default: a snippet around the first match, in color unless `NO_COLOR` is set; `--full` prints the whole text. Off a terminal, the default is JSON.

`--filter` keeps the passages that match a [filter](filters-reference), written as the JSON object of the MCP tools. On macOS and Linux, and in PowerShell 7.3 or later, put it between single quotes:

```shell
$ duckdb-vectors search "how do I restart it?" --filter '{"topics": "Runbooks"}'
```

Windows PowerShell 5.1 removes the double quotes inside, so write a backslash before each one:

```powershell
duckdb-vectors search "how do I restart it?" --filter '{\"topics\": \"Runbooks\"}'
```

A filter that is not valid exits with status 2 and the reason. Unlike the MCP tool, the command also returns the superseded and retired notes of the [memory](setup-agent-memory-procedure).

<!-- options: search -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `QUERY` | text | required | Query text. |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--top-k` | integer | setting | Number of results (default 20). |
| `--filter` | text | none | Keep the passages that match this JSON object, such as {"topics": "Runbooks"}. Same filters as the MCP tools. |
| `--output` | `snippet`, `json`, `yaml` | none | Output format: snippet, json or yaml (default: snippet on a terminal, json otherwise). |
| `--full` | flag | off | Print the whole chunk text instead of a snippet. |

<!-- end -->

### get

`duckdb-vectors get REFERENCE` reads one document, with line numbers and a cap. A reference is a source path (`faq/billing.md`), a slug (`faq-billing`), a fragment (`faq-billing#3`) or a chunk id (`faq/billing.md:2`, and the PDF form `manual.pdf#p2:4`); a fragment or a chunk id starts the text at that chunk, and `--from N` overrides it. The text is read from the source file under the pages folder while it exists, and reassembled from the stored chunks otherwise, which the structured form marks `reassembled: true`. The default output is numbered text; the structured form carries `locator`, `slug`, `fragment`, `text`, `lines_returned`, `total_lines`, `truncated`, `truncation_reason`, `next_from_line`, `reassembled` and `stale`. Truncation always cuts at a line boundary. It exits 2 when the reference is malformed, unknown or ambiguous, or when a line bound is below 1; an unknown reference lists the nearest slugs.

<!-- options: get -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `REFERENCE` | text | required | Document reference: a source path, a slug, a fragment (getting-started#23) or a chunk id (getting-started.md:22). |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--max-bytes` | integer | none | Byte cap of the returned text (default: the get_max_bytes setting). |
| `--max-lines` | integer | none | Line cap of the returned text. |
| `--from` | integer | none | First line to return, 1-based. |
| `--line-numbers`, `--no-line-numbers` | flag | on | Prefix each line with its number. |
| `--format` | `text`, `json`, `yaml` | `text` | Output: text (default), json or yaml. |

<!-- end -->

### tags

`duckdb-vectors tags` measures which front matter tags help search and which only add noise. For each tag it reports the coverage, the cardinality, the entropy, the documents per value and the embedding separation, with an effective or decorative verdict. With `--queries FILE`, the verdict also checks that queries use the values of the tag. Tags come from `--prefix-field` and `--suffix-field`, or from `prefix.fields` and `suffix.fields`.

<!-- options: tags -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--prefix-field` | text | none | Field to embed before each chunk, as 'label: $.path' read from the front matter or sidematter file. Repeat for several fields. |
| `--suffix-field` | text | none | Field to embed after each chunk, as 'label: $.path', such as 'notes: $.notes'. Repeat for several fields. |
| `--queries` | text | none | File of sample queries, one per line, to check against tag values. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### explore

`duckdb-vectors explore` shows what the corpus contains: one line per cluster of similar passages. `explore corpus/3` shows the evidence of one cluster. The database keeps them. `explore --profile` shows instead the formats and their sizes, the copies, and the Markdown pages with no heading. No model is called. See [Explore a corpus](document-clustering-workbook).

<!-- options: explore -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `CLUSTER` | text | none | A cluster to look into, such as corpus/3; all of them by default. |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--groups` | integer | none | Maximum number of clusters, from 2 to 100; it follows the size of the corpus by default. |
| `--filter` | text | none | Explore the passages that match this JSON object only. Same filters as the MCP tools. |
| `--name` | text | none | Name of the saved clusters (default corpus). |
| `--dry-run` | flag | off | Print the clusters and save nothing. |
| `--profile` | flag | off | Print the formats, the copies and the pages with no heading instead. |
| `--output` | `text`, `json`, `yaml` | `text` | Output: text (default), json or yaml. |

<!-- end -->

### graph

`duckdb-vectors graph` prints the concept tree and the pages linked to each concept, from the graph tables that `index` writes with a SKOS scheme. `--format mermaid` (default) draws a flowchart; `--format turtle` exports the concepts, their relations and one `dct:subject` per page and concept.

<!-- options: graph -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--format` | `mermaid`, `turtle` | `mermaid` | Output format: mermaid or turtle. |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |

<!-- end -->

### mcp

Serves the knowledge base to an agent, over stdio or over HTTP. The [MCP reference](mcp-reference) describes the tools, the indexing in the background and the HTTP mode, where `/health` answers a liveness probe. `DUCKDB_VECTORS_ALLOWED_HOSTS` and `DUCKDB_VECTORS_ALLOWED_ORIGINS` tune what the HTTP mode accepts.

<!-- options: mcp -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--index` | text | none | Folder to index into the database, in the background by default. |
| `--recursive`, `--no-recursive` | flag | setting | Recurse into sub-folders when indexing (default: the manifest, else on). |
| `--foreground` | flag | off | Index the --index folder completely before serving. |
| `--http` | flag | off | Serve over Streamable HTTP instead of stdio. |
| `--host` | text | `127.0.0.1` | HTTP bind address; loopback only (127.0.0.1, localhost or ::1). |
| `--port` | integer | `8000` | HTTP port; 0 picks a free port. |

<!-- end -->

### sql

`duckdb-vectors sql [STATEMENT]` runs SQL text, or a statement named after a file of `.sql` or of the reference set, over the database, read-only. `--check` runs the checks and exits 1 on a finding. See the [SQL reference](sql-reference).

<!-- options: sql -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `STATEMENT` | text | none | SQL text, or the name of a statement of the .sql folder or of the reference statements, such as documents or check-empty-chunks. |
| `--check` | flag | off | Run as quality gates: the named statement, else every check-* statement. A row is a finding; any finding exits 1. |
| `--list` | flag | off | List the statements, local and reference. |
| `--init` | flag | off | Copy the reference statements into the .sql folder. |
| `--force` | flag | off | With --init, overwrite the files already there. |
| `--folder` | text | none | The folder of local statements (default: .sql at the root of the pages, else in this folder). |
| `--database` | text | setting | DuckDB file path. |
| `--format` | `table`, `csv`, `json`, `yaml` | `table` | table (Markdown), csv, json or yaml. |

<!-- end -->

### annotate

Writes metadata next to your pages, for `index` to use. Without a model, and on every run:

- the `breadcrumbs` and the `notes` [of each section](tags-reference#how-are-breadcrumbs-and-notes-derived);
- its concepts, with a concept scheme;
- its topics, with a list of topics.

With `annotation.model`, it also writes a [context](generate-contextual-tags-procedure) for each section of the Markdown pages and each page of the PDF files. Without a model, it says so and sends nothing. A context left under `retrieval.context` by an earlier version moves to `context`, with no model call. `--no-context` cannot be used with `--model` or `--from-pack`.

<!-- options: annotate -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--check` | flag | off | List the pages whose crc is missing or stale, or whose breadcrumbs, notes, concept subjects or topics are out of date, with no model call. Exit 1 if there are any. |
| `--from-pack` | path | none | Apply the contexts of an earlier run (a contexts.json, maybe gzipped) instead of calling the model. |
| `--dry-run` | flag | off | Write the contexts to the work folder only. |
| `--force` | flag | off | Ignore the page crc and write every page again. |
| `--no-batch` | flag | off | Send the requests online for this run. |
| `--write-to` | text | setting | Where the contexts go: sidematter (default) or frontmatter. |
| `--model` | text | setting | Generation model, as provider:model. |
| `--workers` | integer | setting | Parallel requests. |
| `--max-document-chars` | integer | setting | For longer pages, send the opening and the section's neighbours. |
| `--no-context` | flag | off | Skip the section contexts and the model: refresh only the breadcrumbs, notes, concept subjects and topics. |
| `--skos-scheme` | text | setting | SKOS concept scheme, a Turtle file (default: DUCKDB_VECTORS_SKOS_SCHEME, then skos.scheme of the manifest). |
| `--drop-repeated-lines`, `--keep-repeated-lines` | flag | setting | Drop the running headers and footers of PDF pages (default: DUCKDB_VECTORS_DROP_REPEATED_LINES, then the manifest, then drop). |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### assign-labels

`duckdb-vectors assign-labels LABEL --group corpus/3` gives a topic or a concept of the vocabulary to the sections of a cluster that fit it best. With `--target`, it gives it to documents or sections that you name. It does what [`assign_labels`](mcp-reference#write-approved-labels) does on MCP and in Python, with the same defaults, answers and refusals. Labels go to the sidematter, and filters see them after the next `index`.

<!-- options: assign-labels -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `LABEL` | text | required | A topic, or the id of a concept, of the vocabulary. |
| `--group` | text | none | A cluster of explore, such as corpus/3. |
| `--target` | text | none | A document, such as file://leave.md, or a section of it, locator#section_path. Repeat it; give this or --group. |
| `--exclude` | text | none | A member to leave out, written as --target. Repeat it. |
| `--share` | number | none | Part of the group to label, the sections that fit best (default 0.25). |
| `--remove` | flag | off | Take the label away; only one given by this command. |
| `--dry-run` | flag | off | Show what would change, and write nothing. |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### move-tags-to-sidematter

`duckdb-vectors move-tags-to-sidematter` moves the generated keys (`retrieval`, `sections`, `crc`) from the front matter of each page into its sidematter file. `--dry-run` writes nothing. A collision leaves that page unchanged and exits with status 1.

<!-- options: move-tags-to-sidematter -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--dry-run` | flag | off | Report what would move, write nothing. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### move-tags-to-frontmatter

`duckdb-vectors move-tags-to-frontmatter` moves the same keys back from the sidematter file of each page into its front matter, with the same options and exit codes.

<!-- options: move-tags-to-frontmatter -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--dry-run` | flag | off | Report what would move, write nothing. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### generate-questions

`duckdb-vectors generate-questions` writes test questions with reference answers, from single passages (`--local N`) from near-identical passages of different pages (`--contextual N`), and from a passage and the footnote that it calls (`--footnote N`). It needs `annotation.model`.

<!-- options: generate-questions -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--local` | integer | `0` | Questions from single passages (a control stratum). |
| `--contextual` | integer | `0` | Questions from near-identical passages of different pages. |
| `--footnote` | integer | `0` | Questions from a passage and the footnote that it calls. |
| `--min-words` | integer | `60` | Shortest passage to write a question from. |
| `--per-chunk` | integer | `2` | Questions per passage. |
| `--seed` | integer | `0` | Seed of the sampling. |
| `--embeddings` | text | setting | Embeddings model that mines contextual pairs. |
| `--model` | text | setting | Generation model: provider:model. |
| `--file` | path | none | Also append the new questions to this questions file. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### import-questions

`duckdb-vectors import-questions FILE` adds real questions, one per line. With `--from WORK` instead of a file, it copies into an empty work folder the questions, the frozen split and the cached judge answers of another work folder, to judge them again for another chunking.

<!-- options: import-questions -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `FILE` | path | none | Text file with one question per line. |
| `--from` | path | none | Work folder whose questions and split are copied, for another chunking. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### split-questions

`duckdb-vectors split-questions` freezes a dev/test split by page, with a digest.

<!-- options: split-questions -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--dev-share` | number | `0.3` | Share of pages in dev. |
| `--seed` | integer | `0` | Seed of the assignment. |
| `--force` | flag | off | Change a frozen split; voids earlier test results. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### pool-passages

`duckdb-vectors pool-passages` collects the top passages of several search systems for every question. Without `--system`, it uses the model of the manifest, else two local models.

<!-- options: pool-passages -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--system` | text | none | Embeddings model of a search system. Repeat for several. |
| `--prefix-field` | text | none | Field to embed before each chunk, as 'label: $.path' read from the front matter or sidematter file. Repeat for several fields. |
| `--suffix-field` | text | none | Field to embed after each chunk, as 'label: $.path', such as 'notes: $.notes'. Repeat for several fields. |
| `--depth` | integer | `20` | Passages collected per system. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### judge-passages

`duckdb-vectors judge-passages` has the generation model grade every pooled passage 0, 1 or 2. It exits with status 3 while batch jobs run.

<!-- options: judge-passages -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--workers` | integer | `8` | Parallel requests. |
| `--no-batch` | flag | off | Send the requests online for this run. |
| `--model` | text | setting | Generation model: provider:model. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### audit-judge

`duckdb-vectors audit-judge` writes a blind sheet of graded passages for a person to grade, and a key file with the grades of the judge.

<!-- options: audit-judge -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--size` | integer | `200` | Questions on the sheet. |
| `--seed` | integer | `0` | Seed of the sample. |
| `--sheet` | path | none | Where to write it. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### score-audit

`duckdb-vectors score-audit` measures the agreement of the person with the judge, as Cohen's kappa.

<!-- options: score-audit -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--sheet` | path | none | The graded sheet. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### evaluate-retrieval

`duckdb-vectors evaluate-retrieval` scores one scenario against a baseline, on the judged questions, and writes the results to `results/` in the work folder. A scenario is the projection `index` would use: `prefix.fields`, `suffix.fields` and `bm25`, from `--manifest` or the same flags. The baseline projects nothing. The result file is named after the manifest stem, with `+flags` when a flag changed it, so two scenarios give two files that `compare-results` pairs. It leaves out stale and unreachable questions, and records the git state of the folder.

<!-- options: evaluate-retrieval -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--prefix-field` | text | none | Field to embed before each chunk, as 'label: $.path' read from the front matter or sidematter file. Repeat for several fields. |
| `--suffix-field` | text | none | Field to embed after each chunk, as 'label: $.path', such as 'notes: $.notes'. Repeat for several fields. |
| `--bm25`, `--no-bm25` | flag | setting | Also match the projected fields in keyword search (default: DUCKDB_VECTORS_BM25, then the manifest). |
| `--index-dir` | path | none | Keep one index per model and condition here. |
| `--time-embedding` | flag | off | Record the uncached time to embed. |
| `--split` | text | `test` | dev, test or all. |
| `--strata` | text | none | Strata to score. Repeat for several. |
| `--top-k` | integer | none | Values of k. Repeat for several. |
| `--results` | path | none | Result file. |
| `--reference-set`, `--file` | path | none | The questions to score (default: .questions-and-answers.yaml at the root of the pages, else validation.json of the work folder). |
| `--grades` | text | `effective` | Grading channel: effective, human or agent. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### gaps

`duckdb-vectors gaps` lists what the knowledge base lacks, and the stage that repairs it: questions without an answer in the first 20 results, clusters without a label, labels that no document has, pages without a label, pages that are not indexed, and stale annotations. It reads the last evaluation, and calls no model. A kind that cannot be checked is named, with the command to run first. Only the development questions are named; those of the test are counted. The JSON has `gaps`, `not_checked` and `test_questions`.

<!-- options: gaps -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--database` | text | setting | DuckDB file path. |
| `--embeddings` | text | setting | Embeddings model, such as local:BAAI/bge-small-en-v1.5. |
| `--output` | `text`, `json`, `yaml` | `text` | Output: text (default), json or yaml. |

<!-- end -->

### compare-results

`duckdb-vectors compare-results BASE OTHER` compares two result files of `evaluate-retrieval`, such as two scenarios or two chunkings, on the questions they share, per mode, k and stratum, with a paired bootstrap interval.

<!-- options: compare-results -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `BASE` | path | required | Result file of the reference run. |
| `OTHER` | path | required | Result file of the other run. |
| `--k` | text | `10` | The k of the summary. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### evaluate-campaign

`duckdb-vectors evaluate-campaign --scenarios DIR` scores every scenario manifest of `DIR` against one baseline, on `--reference-set FILE` (also `--file`) or `.questions-and-answers.yaml` of the pages. The baseline, `--baseline FILE` or the manifest in use, sets `pages`, `work`, `embeddings`, `chunking` and `annotation`; a scenario that changes one of them is refused before anything runs. The baseline is indexed once, each scenario is judged on hybrid search when it sets `bm25` and on vector search otherwise, at `--k` (10 by default), with one Holm correction across the scenarios. It writes one result file per scenario and `campaign.json`, with digests, git state, p-values and gains.

<!-- options: evaluate-campaign -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--reference-set`, `--file` | path | none | The questions every scenario is scored on (default: .questions-and-answers.yaml at the root of the pages). |
| `--scenarios` | path | required | Folder of scenario manifests (*.yaml). |
| `--baseline` | path | none | Manifest of the baseline (default: the manifest in use). It sets pages, work, embeddings, chunking, indexing, recursive and annotation for every scenario. |
| `--index-dir` | path | none | Keep one index per model and condition here. |
| `--split` | text | `test` | dev, test or all. |
| `--k` | integer | `10` | The k of the primary test. |
| `--grades` | text | `effective` | Grading channel: effective, human or agent. |
| `--results` | path | none | Folder of the result files and campaign.json. |
| `--time-embedding` | flag | off | Record the uncached time to embed. |
| `--work` | text | setting | Work folder for caches, questions and results. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### review-questions

`duckdb-vectors review-questions --file FILE` fills what is missing in the questions file: a stale hash (matched on the question and quotes) recreates the evidence, a missing hash is computed without touching it, and missing quotes, agent grades, ids and splits are added. Existing values are never changed.

<!-- options: review-questions -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--file` | path | none | The questions file (default: .questions-and-answers.yaml of the pages). |
| `--dev-share` | number | `0.3` | Share of pages in dev. |
| `--seed` | integer | `0` | Seed of the split. |
| `--stale` | flag | off | Drop the stale quotes, and recreate the evidence when no golden quote is left. |
| `--model` | text | setting | Generation model: provider:model. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### hash-questions

`duckdb-vectors hash-questions --file FILE` recomputes only the hash of each question, after a cosmetic edit such as a typo fix, and prints the question it re-blessed. `--check` writes nothing and exits 1 on a stale hash.

<!-- options: hash-questions -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--file` | path | none | The questions file (default: .questions-and-answers.yaml of the pages). |
| `--check` | flag | off | Write nothing; exit 1 when a hash is stale. |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

### lint-questions

`duckdb-vectors lint-questions --file FILE` checks the questions file without indexing or scoring: structure, unique ids, split, hash alignment, quotes still present in the knowledge base, grades and golden evidence. It exits 1 on any problem, so CI catches an edit that breaks it.

<!-- options: lint-questions -->

| Option | Value | Default | Meaning |
| --- | --- | --- | --- |
| `--file` | path | none | The questions to check (default: .questions-and-answers.yaml at the root of the pages). |
| `--output` | `json`, `yaml` | `json` | Structured output format: json or yaml. |

<!-- end -->

## See also
- [Settings](settings-reference): the keys, the environment variables and the defaults.
- [Upgrade notes](upgrade-reference): the former names of commands and options.
- [MCP reference](mcp-reference): the same operations as agent tools.
- [Python API reference](python-api-reference): the same operations from code.
