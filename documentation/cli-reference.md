---
description: "The duckdb-vectors command: its global options, its 33 commands in workflow order, their options and exit codes."
budget: 3200
---
# CLI
The `duckdb-vectors` command covers the whole life of a knowledge base with one flat list of 33 commands, each doing one thing. `report` and `init-skos` are deprecated aliases of `status` and `assess-skos --template`. Run `duckdb-vectors --help` to list them, `duckdb-vectors <command> --help` for the options of one command, and `duckdb-vectors --version` for the tag-derived package version.

The package also installs `dv`, a short alias for the same command: `dv search "how do retries work?"` behaves exactly like the long form, with the same commands, exit codes and error messages. The name was surveyed on macOS, Debian and Fedora (no `dv` package) and Windows package indexes (no `dv` package), with no exact-name collision; `dv --version` prints the same version, and `dv --help` differs only in the usage line's program name. Keep `duckdb-vectors` in scripts, MCP configs and the Dockerfile.
## Overview
The commands read the optional [manifest](manifest-reference) `.duckdb-vectors.yaml` of the knowledge base, and honor the precedence flag > `DUCKDB_VECTORS_*` variable > manifest > default. Without a manifest, they behave as if every key had its default:

```shell
$ cd my-kb && duckdb-vectors init           # writes .duckdb-vectors.yaml
$ duckdb-vectors annotate                   # contexts of every section and PDF page
$ duckdb-vectors index                      # pages, database, embeddings and tags come from the manifest
$ duckdb-vectors search "how do retries work?"
$ duckdb-vectors status                     # where the knowledge base stands, and the next command
```

Steps are never chained, so the cost of model calls stays explicit. A command that lacks an input, such as questions or a split, fails with the command that produces it.
## Global options

| Option | Meaning |
| --- | --- |
| `--manifest PATH` | A manifest file, or a folder that holds `.duckdb-vectors.yaml`. Default: `DUCKDB_VECTORS_MANIFEST`, then a walk up from the current folder. |
| `--version` | Print the version and exit. |

Most commands also take `--database` (the DuckDB file), `--embeddings` (the model, such as `local:minishlab/potion-multilingual-128M`) and `--output` (`json` by default, or `yaml`). Every command writes its report on stdout and its progress and hints on stderr. `--db` and `--backend` are [deprecated aliases](configuration-reference#deprecated-aliases).

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Done. |
| 1 | `annotate --check` found stale pages, `sql --check` found a finding, `move-tags-to-*` found a collision, `doctor` found a failing check, or an offline model is missing. |
| 2 | Invalid usage, manifest or settings, or a missing SDK; the message names the key, the file or the extra to install. |
| 3 | Batch jobs are pending: run the same command again later. |

## Commands
### init
`duckdb-vectors init [FOLDER]` writes a commented manifest in `FOLDER` (default: the current folder). It refuses to overwrite one without `--force`. The file has the schema modeline, `pages: .`, `recursive: true`, `database: vectors.duckdb`, `work: .duckdb-vectors`, the default `local:` model, `prefix.fields` and `suffix.fields` filled with the reserved keys found in existing sidematter files (`breadcrumbs` and `context` before the text, `notes` after it) and `bm25: true` when any is found, a commented `annotation` block with the attributes of each provider, a commented `prompts` section that names the reference file of each prompt, and a commented `batch` block. It runs no model, downloads nothing and prints a hint to add `.duckdb-vectors/` to `.gitignore`.
### assess-skos
`duckdb-vectors assess-skos [FOLDER]` proposes the SKOS concept scheme of a collection from its pages: `FOLDER`, else the pages of the manifest, else the current folder. Candidates come from the front matter, titles, headings, bold terms and link texts; case variants fold into the label and plural variants into aliases, and `broader` comes from the heading hierarchy. The proposal is deterministic, calls no model, and is bounded to 20 concepts of depth three. It writes `.skos.ttl` and its policy `.skos.yaml` at the root of the pages and adds `skos.scheme` to the manifest. If either file exists, it prints, writes nothing and exits 1; `--force` replaces them, `--dry-run` only prints. `--check` checks the scheme in use against its policy instead, and exits 1 on a finding. `--name` sets the namespace `urn:local:<name>:`. `--language` sets the label language, else detected. Curated topics seed the concepts. It needs the `skos` extra; the [SKOS procedure](organize-concepts-with-skos-procedure) shows the whole path.
### assess-topics
`duckdb-vectors assess-topics [FOLDER]` proposes the topic vocabulary of a collection, `.topics.yaml`, the same way, as a flat list bounded by `--max-topics` (20 by default), and adds `topics.scheme` to the manifest. A curated file is never replaced without `--force`; `--dry-run` only prints. `--check` validates the vocabulary in use: identifiers, unique labels, aliases that do not repeat a label, non-empty descriptions, at most 50 topics, and page `topics` that the vocabulary does not define. It exits 1 on a finding.
### init-skos
Deprecated: `duckdb-vectors init-skos [FOLDER]` runs `assess-skos --template` and warns on stderr; use `assess-skos`, which reads the pages.
### config
`duckdb-vectors config` prints the resolved settings, the origin of each value (flag, environment, manifest or default) and the provider attributes that are active. `--schema` prints the JSON Schema of the manifest.
### fetch-models
`duckdb-vectors fetch-models MODEL... --to DIR` fills a [model folder](embedders-reference#offline-use) for offline use.
### status
`duckdb-vectors status` is to a knowledge base what `git status` is to a repository. It reports:
- the manifest in use;
- the pages, with those whose annotation is missing or stale;
- the SKOS scheme, its count of concepts and its findings, when `skos.scheme` is set;
- the database: path, embeddings model, dimensions, chunks, tag fields and the pages not yet indexed;
- the clusters: their state (`current`, `invalidated` or `unknown`), the parameters of the latest run, the invalidation time, the groups with their pinned flag;
- the questions and their split, the batch jobs and the latest retrieval results;
- the next command to run.
`--documents` also lists the indexed sources.
### report
Deprecated: `duckdb-vectors report` prints the database path, backend, dimensions, chunk count, prefix and suffix fields and indexed sources. Use `status`, which adds the pages, the questions and the next command; `report` is hidden from `--help` and is removed in a later release.
### doctor
`duckdb-vectors doctor` checks the installation and the knowledge base, and prints a `check`, `status` (`ok`, `warn` or `fail`), `detail` and `fix` table. It probes the Python (3.12+) and DuckDB versions, the `fts` and `markdown` extensions, the embedder and its offline model files, the database file, schema, embedding model, dimensions and lock, the manifest and its paths, the work folder, the last index job, the missing or stale annotations, and the `duckdb-vectors` command on `PATH` used by `duckdb-vectors mcp`. `check` is a stable identifier for agents; `--output json` or `yaml` returns `{check, status, detail, fix}` objects, with the exact next command or `null` as `fix`. It exits 1 on a failing check, and it is read-only: it never creates the database, loads a model or changes the knowledge base.
### index
`duckdb-vectors index [FOLDER]` chunks every file of the pages that a [chunker](chunkers-reference) reads, embeds the chunks and writes them to the database. `FOLDER` is optional when the manifest names `pages`. It embeds only what changed since the last run, or everything when the embedding model changed, and never indexes the manifest, the work folder or the database file. With `skos.scheme`, it resolves the concepts of each chunk into the reserved `skos` key, and writes the graph tables; a scheme that does not parse stops it. When `prefix.fields` or `suffix.fields` projects `$.breadcrumbs` or `$.notes`, run `annotate` first to write them. A successful index invalidates the derived clusters (a value set by hand in front matter survives): regroup with `cluster`.

| Option | Meaning |
| --- | --- |
| `--database`, `--embeddings` | The database file and the embeddings model. |
| `--recursive` / `--no-recursive` | Recurse into sub-folders (default: `recursive` of the manifest, else on). |
| `--workers` | Files read ahead on a network share (default 16). |
| `--allow-empty` | Empty the index when nothing is left; else exit 1. |
| `--prefix-field` | Field to embed before each chunk, as `label: $.path`, read from the front matter or the sidematter file. Repeat for several fields. |
| `--suffix-field` | Field to embed after each chunk, in the same form. |
| `--bm25` / `--no-bm25` | Also match the projected fields in keyword search. |
| `--skos-scheme` | The SKOS concept scheme, a Turtle file. |
| `--keep-repeated-lines` | Keep the running headers and footers of PDF pages. |
| `--no-batch` | Embed online for one run, even with a `batch` section. |

With a `batch` section and a `bedrock:` embeddings model, `index` exits with status 3 while batch jobs run. A missing or unreadable folder exits 2. An unreadable file or sub-folder keeps its chunks and exits 0; `skipped.unreadable` counts it.

### search
`duckdb-vectors search QUERY` runs the hybrid search and prints the ranked hits, each with its `fragment` alias next to the nested `chunk_id`. On a terminal it prints one block per hit by default: a snippet around the first match, in color unless `NO_COLOR` is set; `--full` prints the whole text. `--output snippet|json|yaml` selects the format, JSON by default off a terminal. Options: `--database`, `--embeddings`, `--top-k` (default 20), `--output`, `--full`.
### get
`duckdb-vectors get REFERENCE` reads one document, with line numbers and a cap. A reference is a source path (`faq/billing.md`), a slug (`faq-billing`), a fragment (`faq-billing#3`) or a chunk id (`faq/billing.md:2`, and the PDF form `manual.pdf#p2:4`); a fragment or a chunk id starts the text at that chunk, and `--from N` overrides it. The text is read from the source file under the pages folder while it exists, and reassembled from the stored chunks otherwise, which the structured form marks `reassembled: true`. Options: `--database`, `--embeddings`, `--max-bytes`, `--max-lines`, `--from`, `--line-numbers/--no-line-numbers` and `--format text|json|yaml`. The default output is numbered text; the structured form carries `locator`, `slug`, `fragment`, `text`, `lines_returned`, `total_lines`, `truncated`, `truncation_reason`, `next_from_line`, `reassembled` and `stale`. Truncation always cuts at a line boundary. It exits 2 when the reference is malformed, unknown or ambiguous, or when a line bound is below 1; an unknown reference lists the nearest slugs.
### tags
`duckdb-vectors tags` measures which front matter tags help search and which only add noise. For each tag it reports the coverage, the cardinality, the entropy, the documents per value and the embedding separation, with an effective or decorative verdict. With `--queries FILE`, the verdict also checks that queries use the values of the tag. Tags come from `--prefix-field` and `--suffix-field`, or from `prefix.fields` and `suffix.fields`.
### cluster
`duckdb-vectors cluster` groups documents by embedding similarity; the [clustering workbook](document-clustering-workbook) covers the options.
### graph
`duckdb-vectors graph` prints the concept tree and the pages linked to each concept, from the graph tables that `index` writes with a SKOS scheme. `--format mermaid` (default) draws a flowchart; `--format turtle` exports the concepts, their relations and one `dct:subject` per page and concept. Options: `--database`, `--embeddings`.
### mcp
`duckdb-vectors mcp` serves retrieval as an MCP server over stdio by default, or over Streamable HTTP with `--http`; see the [MCP reference](mcp-reference). With `--manifest`, the server takes its database, embeddings model and tags from the manifest. With `--index FOLDER`, it indexes that folder into the database in the background, so a client can launch a self-contained server that answers at once; `report` shows the progress of the job. With `--foreground`, it indexes the folder first and serves after. Indexing is incremental, and the database file is locked only for the brief lookups and writes. With `--http`, it serves `/mcp` on `--host` (loopback only, default `127.0.0.1`) and `--port` (default 8000, 0 for a free port), and `/health` answers `{"status": "ok"}`; `DUCKDB_VECTORS_ALLOWED_HOSTS` and `DUCKDB_VECTORS_ALLOWED_ORIGINS` tune the Origin/Host allowlist. Options: `--database`, `--embeddings`, `--index`, `--recursive`, `--foreground`, `--http`, `--host`, `--port`.
### sql
`duckdb-vectors sql [STATEMENT]` runs SQL text, or a statement named after a file of `.sql` or of the reference set, over the database, read-only. `--check` runs the checks and exits 1 on a finding. See the [SQL reference](sql-reference).
### annotate
`duckdb-vectors annotate` writes, without a model and on every run, the `breadcrumbs` and the `notes` of every section, which the [tags reference](tags-reference#how-are-breadcrumbs-and-notes-derived) explains; with `skos.scheme`, the concepts of every section and PDF page under `skos.subject`; and with `.topics.yaml`, their `topics`. With `annotation.model`, it also writes the context of every section of each Markdown page and of every page of each PDF file, in the same run, under the key `context`, with the prompt of `prompts.generate-section-context` when the manifest sets one; see the [generation procedure](generate-contextual-tags-procedure). Every run that writes moves a context left under `retrieval.context` by an earlier version to `context`, with no model call. Without a model, or with `--no-context`, it skips the contexts, says so, and sends nothing.

| Option | Meaning |
| --- | --- |
| `--check` | List the pages whose breadcrumbs, notes, concept subjects or topics are missing or stale, or whose context sits under the legacy `retrieval.context`, and, when contexts are in use, whose `crc` is, with no model call. Exit 1 if there are any. |
| `--no-context` | Skip the section contexts and the model, even when `annotation.model` is set. Not with `--model` or `--from-pack`. |
| `--skos-scheme` | The SKOS concept scheme, a Turtle file. |
| `--keep-repeated-lines` | As for `index`. |
| `--from-pack PACK` | Apply the contexts of an earlier run, a `contexts.json` that may be gzipped, instead of calling the model. |
| `--dry-run` | Write the contexts to `contexts.json` in the work folder only; without contexts, list the pages a run would change. |
| `--force` | Ignore the page `crc` and write every page again. |
| `--no-batch` | Send the requests online for one run. |
| `--write-to` | `sidematter` (default) or `frontmatter`. |
| `--model`, `--workers`, `--max-document-chars` | Override the `annotation` keys. |

### move-tags-to-sidematter
`duckdb-vectors move-tags-to-sidematter` moves the generated keys (`retrieval`, `sections`, `crc`) from the front matter of each page into its sidematter file. `--dry-run` writes nothing. A collision leaves that page unchanged and exits with status 1.
### move-tags-to-frontmatter
`duckdb-vectors move-tags-to-frontmatter` moves the same keys back from the sidematter file of each page into its front matter, with the same options and exit codes.
### generate-questions
`duckdb-vectors generate-questions` writes test questions with reference answers, from single passages (`--local N`) from near-identical passages of different pages (`--contextual N`), and from a passage and the footnote that it calls (`--footnote N`). Other options: `--min-words` (shortest passage, default 60), `--per-chunk`, `--seed`, `--embeddings` (the model that mines near-identical passages), `--file FILE` (append them to the questions file, skipping a question already there). It needs `annotation.model`.
### import-questions
`duckdb-vectors import-questions FILE` adds real questions, one per line. With `--from WORK` instead of a file, it copies into an empty work folder the questions, the frozen split and the cached judge answers of another work folder, to judge them again for another chunking.
### split-questions
`duckdb-vectors split-questions` freezes a dev/test split by page, with a digest. Options: `--dev-share` (default 0.3), `--seed`, and `--force`, which voids earlier test results.
### pool-passages
`duckdb-vectors pool-passages` collects the top passages of several search systems for every question. Options: `--system` (an embeddings model, repeat for several; default: the manifest's, else two local models), `--prefix-field`, `--suffix-field`, `--depth` (default 20).
### judge-passages
`duckdb-vectors judge-passages` has the generation model grade every pooled passage 0, 1 or 2. Options: `--workers`, `--no-batch`. It exits with status 3 while batch jobs run.
### audit-judge
`duckdb-vectors audit-judge` writes a blind sheet of graded passages for a person to grade, and a key file with the grades of the judge. Options: `--size` (default 200), `--seed`, `--sheet`.
### score-audit
`duckdb-vectors score-audit` measures the agreement of the person with the judge, as Cohen's kappa. Option: `--sheet`.
### evaluate-retrieval
`duckdb-vectors evaluate-retrieval` scores one scenario against a baseline, on the judged questions, and writes the results to `results/` in the work folder. A scenario is the projection `index` would use: `prefix.fields`, `suffix.fields` and `bm25`, from `--manifest` or the same flags. The baseline projects nothing. The result file is named after the manifest stem, with `+flags` when a flag changed it, so two scenarios give two files that `compare-results` pairs. When the knowledge base is in a git work tree, it records the git state.

| Option | Meaning |
| --- | --- |
| `--split` | `dev`, `test` (default) or `all`. |
| `--prefix-field`, `--suffix-field`, `--bm25` | Override the projection of the scenario, as for `index`. |
| `--index-dir` | Keep one index per model and condition here, and reuse it by etag. |
| `--time-embedding` | Record the uncached time to embed the texts of each condition. |
| `--strata`, `--top-k` | Strata to score, and the values of k. |
| `--results PATH` | Write the result file here. |
| `--reference-set FILE`, `--file FILE` | The questions; default `.questions-and-answers.yaml` of the pages, else `validation.json`. Stale and unreachable ones are left out. |
| `--grades` | `effective` (default), `human` or `agent`. |

### compare-results
`duckdb-vectors compare-results BASE OTHER` compares two result files of `evaluate-retrieval`, such as two scenarios or two chunkings, on the questions they share, per mode, k and stratum, with a paired bootstrap interval. Option: `--k`.
### evaluate-campaign
`duckdb-vectors evaluate-campaign --scenarios DIR` scores every scenario manifest of `DIR` against one baseline, on `--reference-set FILE` (also `--file`) or `.questions-and-answers.yaml` of the pages. The baseline, `--baseline FILE` or the manifest in use, sets `pages`, `work`, `embeddings`, `chunking` and `annotation`; a scenario that changes one of them is refused before anything runs. The baseline is indexed once, each scenario is judged on hybrid search when it sets `bm25` and on vector search otherwise, at `--k` (10 by default), with one Holm correction across the scenarios. It writes one result file per scenario and `campaign.json`, with digests, git state, p-values and gains. Options: `--split`, `--grades`, `--index-dir`, `--results DIR`, `--time-embedding`.
### review-questions
`duckdb-vectors review-questions --file FILE` fills what is missing in the questions file: a stale hash (matched on the question and quotes) recreates the evidence, a missing hash is computed without touching it, and missing quotes, agent grades, ids and splits are added. Existing values are never changed. Options: `--dev-share`, `--seed`, `--stale`, `--model`.
### hash-questions
`duckdb-vectors hash-questions --file FILE` recomputes only the hash of each question, after a cosmetic edit such as a typo fix, and prints the question it re-blessed. `--check` writes nothing and exits 1 on a stale hash.
### lint-questions
`duckdb-vectors lint-questions --file FILE` checks the questions file without indexing or scoring: structure, unique ids, split, hash alignment, quotes still present in the knowledge base, grades and golden evidence. It exits 1 on any problem, so CI catches an edit that breaks it. Option: `--output text|json`.

## Which command replaces which?

| Former invocation | Command |
| --- | --- |
| `duckdb-vectors report`, deprecated | `status` |
| `make kb-context` | `annotate` |
| `make kb-context KB_ARGS=--check` | `annotate --check` |
| `make kb-sidematter` | `move-tags-to-sidematter` |
| `make kb-sidematter KB_ARGS=--reverse` | `move-tags-to-frontmatter` |
| `make kb-validation STEP=local` | `generate-questions --local N` |
| `make kb-validation STEP=contextual` | `generate-questions --contextual N` |
| `make kb-validation STEP=import` | `import-questions FILE` |
| `make kb-validation STEP=split` | `split-questions` |
| `make kb-validation STEP=pool` | `pool-passages` |
| `make kb-validation STEP=judge` | `judge-passages` |
| `make kb-validation STEP=audit` | `audit-judge` |
| `make kb-validation STEP=kappa` | `score-audit` |
| `make kb-evaluate` | `evaluate-retrieval` |
| `duckdb-vectors init-skos`, deprecated | `assess-skos --template` |

## See also
- [Manifest reference](manifest-reference): the keys that the commands read.
- [Configuration reference](configuration-reference): the `DUCKDB_VECTORS_*` variables and the precedence.
- [MCP reference](mcp-reference): the same operations as agent tools.
- [Python API reference](python-api-reference): the same operations from code.
