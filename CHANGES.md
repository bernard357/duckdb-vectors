# Changes

## Pending

### Added

### Changed

### Fixed

### Removed

## v261230

Agents can keep a memory: notes that they write, search and correct, as
Markdown files in a folder of your knowledge base, when you allow it, and a
Python program can group and label documents as they do. `pip`
installs the current release on Python 3.13 and 3.14, where it went back to an
old one; the [upgrade notes](https://bernard357.github.io/duckdb-vectors/upgrade-reference#python)
say what to check.

### Added

- [memory of notes](https://bernard357.github.io/duckdb-vectors/setup-agent-memory-procedure):
  a section `memory` in the manifest names its folder, and agents write there
  only with `memory.write: true`; no generation model is called (#176)
- MCP tools `recall`, `review_memory`, `remember` and `correct_notes`, and the
  prompts `remember_session` and `tidy_memory`, for a knowledge base with a
  memory (#176)
- `remember` returns the close notes and marks the probable duplicates, so that
  the agent corrects or supersedes a note; a correction made from an outdated
  copy is refused (#176)
- `review_memory` lists what to repair: duplicates, contradictions, close tags,
  missing links, and notes whose source document changed (#176)
- the class `Memory` writes, corrects and supersedes notes from Python (#176)
- the skill `memory-duckdb-vectors` keeps notes during the work, without being
  asked, and tidies them on request (#176, #184)
- `doctor` checks the notes, and warns when their folder is not under version
  control (#176)
- on seven public conversations, notes with keywords, tags and a context
  returned 70% of the evidence that the questions need, against 56% for their
  text alone; links between notes are stored, but `recall` does not follow them,
  since they brought no gain in our test (#176)
- `cluster_documents` and `describe_clusters`
  [group similar documents from Python](https://bernard357.github.io/duckdb-vectors/python-api-reference#group-similar-documents),
  with the names, arguments and answers of the MCP tools (#181)
- `update_vocabulary` and `assign_labels`
  [label documents from Python](https://bernard357.github.io/duckdb-vectors/python-api-reference#label-documents), as
  the MCP tools do; the store must be opened with a manifest (#182)
- `query` and `query_vectors` accept `cluster_group` in their filter, and an
  unknown group is an error (#181)
- `duckdb-vectors search --filter`
  [keeps the passages that match a filter](https://bernard357.github.io/duckdb-vectors/cli-reference#search),
  written as the JSON object of the MCP tools; an unknown attribute is an error
  with the valid names, and exit status 2 (#183)
- `CatalogError`, `FilterError` and `LabelError` are public, to catch the errors
  of these functions (#181, #182)
- the TypeScript SDK is checked in a packaged desktop application, on macOS and
  Windows, with its network cut; its code does not change in this release (#175)
- pages to [package a folder for RAG](https://bernard357.github.io/duckdb-vectors/package-folder-for-rag-procedure),
  [manage knowledge with an agent](https://bernard357.github.io/duckdb-vectors/manage-knowledge-with-agent-procedure),
  [index a code base](https://bernard357.github.io/duckdb-vectors/index-code-base-procedure)
  and [prepare an air-gapped machine](https://bernard357.github.io/duckdb-vectors/setup-air-gapped-procedure)
  (#180)
- a [TypeScript reference](https://bernard357.github.io/duckdb-vectors/typescript-api-reference),
  and one table of what MCP, the command line, Python and TypeScript can do
  (#180)

### Changed

- the skill `search-duckdb-vectors` becomes `duckdb-vectors`, and covers every
  MCP tool on documents: search, read, count, index, group and label; an
  installed copy does not follow a new name, so
  [delete the old folder](https://bernard357.github.io/duckdb-vectors/upgrade-reference#agent-skills)
  and copy the new one (#184)
- `rapidocr` replaces `rapidocr-onnxruntime` to read scanned pages; their text
  can change, and is then embedded again at the next `index`; it brings
  `opencv-python-headless` in place of `opencv-python` (#178)
- the package declares Python 3.12 to 3.14, since `onnxruntime` has no release
  for 3.15 (#178)
- the first opening for writing adds the column `note_tags` to the table
  `chunks`; without a memory it stays empty, and results do not change (#176)
- the key `memory` is reserved in a front matter (#176)
- with a memory, the MCP tool `search` leaves out the notes that are superseded
  or retired, unless a filter names `memory.status`; the command line and Python
  still return them (#176)
- with a memory, a Markdown file of its folder that is not a valid note is not
  indexed, and is reported as `invalid_note`; `annotate` leaves the notes alone
  (#176)
- in a Python filter, `cluster_group` is always a group of a draft; for an
  attribute of your documents with this name, write `$.cluster_group` (#181)
- the MCP tools that write labels take turns with the other writers, and refuse
  a call when one of them keeps the lock for too long (#182)
- the documentation is ordered by use: RAG over a folder, air-gapped knowledge
  and code, agent memory; the detailed records of measurements moved to
  `specs/` in the repository, and their old addresses lead to a
  [summary](https://bernard357.github.io/duckdb-vectors/evidence-workbook)
  (#180)

### Fixed

- `pip install duckdb-vectors` on Python 3.13 and 3.14 no longer goes back to
  v261019 in silence (#178)
- the connection pages and the search skill give the right command for a
  manifest, `duckdb-vectors --manifest FILE mcp`; copy the skill again if you
  installed it (#176)
- the documentation says what indexing needs with no network: the DuckDB
  extensions `fts` and `markdown`, and no OCR model, since these ship in the
  package (#180)
- the [TypeScript guide](https://bernard357.github.io/duckdb-vectors/typescript-sdk-guide)
  can be followed from an empty folder, and says that `topK` changes the order
  of the results (#175)

### Metrics

- test coverage: 94% (2798 tests)
- python: 51107 lines (283 files)
- typescript: 4326 lines (52 files)
- markdown: 13949 lines (342 files)

## v261227

A web page or a desktop application can search a knowledge base without Python
or a server, with the new TypeScript SDK on npm. Over MCP, agents group
documents and, with your permission, write the labels that you approve; the
tools `cluster` and `clusters` are replaced, so read the
[upgrade notes](https://bernard357.github.io/duckdb-vectors/upgrade-reference#mcp-tools)
before you install.

### Added

- [TypeScript SDK](https://bernard357.github.io/duckdb-vectors/typescript-sdk-guide),
  `npm install duckdb-vectors`: search, filter and read a database built by
  Python, in the browser; it is read-only (#175)
- the command `duckdb-vectors-site`, in the npm package, prepares the files
  that a web page needs (#175)
- MCP tools `cluster_documents` and `describe_clusters` save named groups of
  documents or of sections, and tell what each one is about (#170)
- MCP tools `assign_labels` and `update_vocabulary` write approved labels, only
  with `mcp.write: true` in the manifest; the prompt `organise_knowledge_base`
  guides the agent (#170)
- labels under the `assigned` key of a sidematter file are read for every
  format (#170)

### Changed

- a database records its `schema_version`, and one of a newer release is
  refused with `NewerSchemaError`; new files use the storage version v2.0.0
  (#175)
- numpy is a declared dependency; fastembed already installed it (#170)

### Fixed

- the keyword search keeps digits, so `404` and `E404` are found; run `index`
  again, which embeds nothing again; the order of some results changes (#177)
- text before the first heading of a Markdown page, or a page without heading,
  is indexed; run `index` again to add it (#171)
- an impossible date in a front matter or a sidematter file no longer makes the
  document unreadable, nor stops `init` (#171)
- `annotate` stops rather than replace a sidematter file that it cannot parse
  (#171)
- PDF files with pages to read by OCR are no longer skipped when several are
  read at once; run `index` again to add them (#151)
- agents can call the MCP tools in parallel (#172)
- the indexing job of the MCP server no longer fails when clients poll it

### Removed

- the MCP tools `cluster` and `clusters`; the command `dv cluster` does not
  change (#170)

### Metrics

- test coverage: 94% (2391 tests)
- python: 45302 lines (266 files)

## v261223

Agents use the knowledge base as data over MCP: they describe, count, list and
read whole documents, with one set of filters. Eight MCP tools are replaced
without an alias, so read the
[upgrade notes](https://bernard357.github.io/duckdb-vectors/upgrade-reference#mcp-tools)
before you install.

### Added

- MCP tools `describe_database`, `describe_attributes`, `list_values`,
  `list_concepts`, `count_documents`, `list_documents`, `describe_documents`,
  `list_chunks` and `read_document` (#170)
- MCP filters match whole documents, built-in fields such as `locator` and
  `indexed_at`, and with `under` a concept and everything narrower; run `index`
  again before using concepts (#170)
- `title` and `description` in the manifest, so that an agent can tell two
  knowledge bases apart (#170)

### Changed

- the MCP `search` returns only the attributes that the caller names, and
  `locator` in place of `source`; in its filters, `title` is the heading of the
  section, and `$.title` the front matter attribute (#170)
- in our comparison with an agent, the new tools gave as many correct answers
  as those of v261222, with 34% fewer tokens (#170)
- `stamped_at` is stored in UTC; the time of a document is corrected when it is
  indexed again (#170)

### Fixed

- `get`, `get_document` and `read_document` start at the passage asked, where
  most readings started at another line (#170)
- a search returns the same scores and the same order at every run; a custom
  `vector_sql` or `text_sql` needs `chunk_id` at the end of its `ORDER BY`
  (#170)
- the notes of a GitHub release are the message of its tag

### Removed

- the MCP tools `report`, `schema`, `stat`, `find`, `get`, `count`, `documents`
  and `vocabulary`; the commands and the SQL views do not change (#170)

### Metrics

- test coverage: 93% (2265 tests)
- python: 44356 lines (264 files)

## v261222

Office documents, web pages, mail and legacy code are indexed with the core
install, and documents get a `locator` in place of `source`. Filters return
the right results, and `index` no longer drops content that it cannot read;
read the [upgrade notes](https://bernard357.github.io/duckdb-vectors/upgrade-reference)
before you install.

### Added

- read Word, Excel, PowerPoint and OpenDocument files (#153), HTML and XHTML
  pages (#156), XML by section (#155), and mail: `.eml`, Maildir, mbox and
  Outlook `.msg`, one document per message, with attachments (#154)
- cut C, C++, Fortran and Ada on their symbols (#150); index Assembly, JOVIAL
  and PL/M as text (#158)
- `cluster` groups documents by similarity, on the CLI (#149) and as the MCP
  tools `cluster` and `clusters` (#159)
- `index` names each skipped file, with its size and reason (#152)
- `index --workers` reads files in parallel, 16 at a time by default (#151)
- `index --allow-empty`, or `allow_empty=True`, empties an index on purpose

### Changed

- `source` becomes `locator`, such as `file://faq/billing.md`. Some old names
  work for one more release; `chunk.source` does not (#160)
- `index` and `index_folder` read sub-folders by default; `--no-recursive`
  keeps the former behaviour (#161)
- a search with another model than the one of the index raises
  `EmbeddingMismatchError`; `index` with another model embeds everything again
  (#161)
- a database file that cannot be written opens read-only (#161)
- the default file size cap is 5 MiB instead of 512 KiB, and `0` disables it
  (#152)
- the code chunker and the new readers are in the core install; chunk ids of
  code files change at the next `index` (#150, #153, #154, #156)
- the MCP `search` answers an unknown attribute with the valid names
- ONNX Runtime telemetry is off by default (#164)
- documentation: a Windows offline start, coding agents, a comparison,
  production, filters and upgrade pages, one page for the agent frameworks; its
  examples run in `make lint` (#162 to #167)

### Fixed

- filters: `ne` and `nin` returned the chunks that they should leave out; lists
  of mixed types failed or missed results; empty lists crashed (#129)
- filters: a list attribute matches without `[*]` in Python and in the MCP
  `search`
- `index` keeps the content of a missing folder, of a folder with nothing left
  to index, and of files or messages that it cannot read (#141)
- searches from several threads that share a store no longer fail or mix their
  results; errors of the keyword ranking are raised (#169)
- an interrupted `index` is recorded as cancelled, not failed
- the chunking benchmark follows the `max_depth` of the manifest (#104)

### Removed

- the `code` extra, now part of the core install (#150)
- the MCP tool `files`, renamed `documents` (#160)

### Metrics

- test coverage: 92% (2080 tests)
- python: 42567 lines (262 files)
- markdown: 9989 lines (273 files)

## v261216

Agents get typed MCP tools over a described knowledge base, quotable fragments
and a `get` command, and a repository can be indexed as a corpus. The Windows
MSI survives an endpoint agent that injects an old `msvcp140.dll`.

### Added

- MCP tools `find`, `count`, `schema`, `stat` and `vocabulary`, with one typed
  filter grammar shared with `search`; `find` takes an `order`, and grouped
  `count` pages with a cursor (#129, #130, #132)
- fragments: each chunk is addressable as `document-slug#N` in search hits,
  `find` and the context block (#135)
- `get` on the CLI and MCP reads a document by path, slug, fragment or chunk id,
  from a chunk or a line, under a byte cap (#136)
- search results print as readable snippets on a terminal; JSON stays the
  default when piped (#137)
- `doctor` diagnoses an installation, read-only, with a fix per check (#138)
- an AST code chunker, `code`, behind the `code` extra (#139)
- an HTTP transport for the MCP server, `mcp --http`, so several clients share
  one process and one loaded model (#140)
- index a repository as a corpus: `.gitignore`, secrets, include and ignore
  patterns, a size cap and a binary sniff, a `files` MCP tool (#141)
- `dv`, a short alias of the `duckdb-vectors` command (#133)
- an introduction page, and fit and alternatives merged into one page (#146,
  #147)

### Changed

- chunk windows no longer overlap by default; `chunking.overlap_words` opts in
  (#134)
- SDK: `add_texts` takes a `source`, and a chunk without a source is rejected
  (#135)
- the Windows MSI gives onnxruntime and pyclipper their own renamed C++
  runtime, ships one Visual C++ version, and warns when `msvcp140.dll` comes
  from another folder (#148)
- the OCR engine is built on the first scanned page, so indexing Markdown or
  text no longer loads onnxruntime (#148)

### Fixed

- the Windows MSI no longer crashes on `index` when an endpoint agent such as
  McAfee injects an old `msvcp140.dll` (#148)
- `get --from` finds the right chunk in a file with CRLF line endings (#136)
- an unreadable file is skipped instead of aborting the index run (#141)
- the release workflow accepts a same-day tag when publishing to the MCP
  registry (#128)

### Removed

- the `sql` MCP tool; the CLI `sql` command stays (#129)

### Metrics

- test coverage: 92% (1654 tests)
- python: 36166 lines (239 files)
- markdown: 8552 lines (243 files)

## v261212.171028

The server becomes a LangChain vector store and a containerized MCP server, and
its registry listing is stamped from the release tag. Knowledge-base jobs and
the questions file lifecycle gain the pieces they needed in production.

### Added

- `DuckDBVectorsStore`, a LangChain `VectorStore` over the local index with
  filtering, vector search and ID lookups, behind the `langchain` extra (#128)
- a `Dockerfile` for the read-only MCP server, listed on Glama and submitted
  to the Docker MCP Catalog (#128)
- citation contexts, a plain-text chunker and persisted indexing jobs for a
  knowledge base (#126)
- a multi-document `.questions-and-answers.yaml` lifecycle with importers and
  staged questions (#125)

### Changed

- `server.json` takes its version from the release tag, and the release
  workflow publishes the server to the MCP registry after PyPI (#128)
- the server is listed in the LangChain vector-store directory and in the
  communication kit's live listings (#128)
- discovery: GitHub and PyPI keywords, an embedded-alternatives workbook, and
  disambiguation from DuckDB's VSS extension (#128)
- knowledge-base job records are hardened, with BDD scenarios for their edges
  (#126)

### Fixed

- stale quotes in review questions are repaired before scoring (#125)

### Removed

## v261212

The Windows MSI installs to a folder without the name of the author, and the
check on an offline EC2 instance now ends with an agent that answers from the
documents.

### Added

- the EC2 check runs the Pi coding agent on Bedrock against the installed MCP
  server; `PI_ONLY=1` checks Pi without an MSI (#118)

### Changed

- the Windows MSI installs to `%LOCALAPPDATA%\Programs\duckdb-vectors`; after an
  upgrade, correct the old path, `Programs\Bernard Paques\duckdb-vectors`, in
  the configuration of MCP clients (#118)

### Fixed

- the EC2 check restarts the instance once, judges search on its top 3, and
  shows the health of an instance that misses Systems Manager (#118)

### Metrics

- test coverage: 93% (1350 tests)
- python: 28297 lines (189 files)
- markdown: 7288 lines (199 files)

## v261211.210249

The offline Windows MSI indexes with no internet access, and a check on an EC2
instance with no egress now says why a step fails.

### Changed

- the EC2 check prints the console state, asks for a second restart only when
  the instance has not restarted, retries icacls, and shows the output of a
  failing command (#118)

### Fixed

- the Windows MSI ships the DuckDB extensions fts and markdown, so index works
  offline; the MSI of v261209 and v261211 could not index (#118)

### Metrics

- test coverage: 93% (1325 tests)
- python: 28049 lines (189 files)
- markdown: 7272 lines (199 files)

## v261211

A knowledge base becomes queryable and checkable in SQL, from the CLI and from
the agent, and every generating prompt can be tuned in the manifest. SKOS
concepts are measured on one book and bring no gain.

### Added

- `sql` command over six read-only `kb_*` views, with 13 reference statements;
  `sql --check` exits 1 on a finding, for CI (#121)
- MCP tools `schema` and `sql`, read-only and locked down (#122)
- tune every generating prompt in the manifest `prompts` section; answers stay
  cached by prompt text (#120, #124)
- `benchmark_annotations.py --prompt` compares context prompts; shorter prompts
  keep the gain on code at a third of the length, the default stays (#123)
- `projection.exclude` keeps too-frequent SKOS concepts out of embeddings;
  `assess-skos` seeds from curated topics (#119)
- check of the Windows MSI on an offline EC2 instance, as a standard user
  (#118)

### Changed

- section contexts move from `retrieval.context` to `context`; run `annotate`,
  then use `$.context` in projections and re-index (#120)
- the `metadata` column has the JSON type, converted on first open (#121)
- reference prompts move to `fixtures/prompts/`; `init` lists them commented
  out (#124)
- `assess-skos` labels concepts in the language of the pages (#119)
- campaigns measure SKOS concepts, notes and topics on one book: no gain
  (#110, #119)

### Fixed

- a standard user can install the Windows MSI quietly; the MSI of v261209
  could not (#118)
- SKOS scenarios are scored with the scheme of the baseline (#119)
- context packs apply to section ids that keep their dots (#119)

### Metrics

- test coverage: 93% (1310 tests)
- python: 27829 lines (187 files)
- markdown: 7389 lines (199 files)

## v261209

Windows becomes a first-class platform with an offline MSI and a Claude Desktop
extension, and the MCP server indexes in the background. Retrieval gains
annotations (breadcrumbs, notes, SKOS concepts, topics) and campaigns to
measure them.

### Added

- offline Windows MSI and Claude Desktop extension attached to each release,
  with Python, both models and OCR (#114, #115)
- `fetch-models`, a models folder and an offline mode (#114)
- EmbeddingGemma 2 on `huggingface:`, embeddinggemma-300m on `local:` (#114)
- MCP `index` tool to refresh the index from the agent (#113)
- annotations: SKOS concepts, topics, `assess-skos` and `assess-topics` (#108,
  #109, #110)
- reference sets, campaigns, and questions that travel with the pages (#110,
  #117)
- skills `annotate-duckdb-vectors` and `evaluate-duckdb-vectors` (#110)
- running headers and footers of PDF pages are dropped (#116)
- the store creates the folder of its database (#115)

### Changed

- `mcp --index` answers at once and indexes in the background; `--foreground`
  waits (#112)
- `prefix.fields`, `suffix.fields` and `bm25` replace `tags.fields` and
  `tags.bm25`, with no alias (#108)
- `annotate` writes breadcrumbs and notes without a model (#108, #110)
- `init-skos` is deprecated; vocabularies are `.skos.ttl` and `.topics.yaml`
  dot files (#110)
- `chunking.max_depth` sets the heading depth (#103)
- one `Makefile` for Linux, macOS and Windows, through `uv run`
- mpnet replaces MiniLM in the benchmarks

### Fixed

- waiting for a locked database works on Windows; sources use `/` (#111)
- `mcp --index` chunks and excludes files as `index` does (#113)
- text under headings deeper than `max_depth` is indexed (#105)
- `tags` report reads the real input window of the model (#110)
- `score-audit`, `compare-results` and `evaluate-retrieval --top-k` crashes
  (#103, #108)

## v261205

The repository adopts the Spec Kit process for features, and sidematter keys
match chunk slugs more loosely.

### Added

- Spec Kit process layer, with past features retrofitted as specs (#100)
- Spec Kit commands for Claude Code and pi (#102)

### Changed

- icon links in the documentation navbar (#101)

### Fixed

- sidematter section keys match chunk slugs after reducing both to letters and
  digits (#99)

## v261130

The command line becomes one flat set of commands driven by a
`.duckdb-vectors.yaml` manifest, with Bedrock batch jobs and Anthropic and
OpenAI engines. The documentation site is restructured around tasks.

### Added

- `.duckdb-vectors.yaml` manifest, validated, with a published JSON Schema
- commands `init`, `config`, `status`, `annotate` and the question workflow,
  replacing `make kb-*`
- Bedrock batch jobs for `index`, `annotate` and `judge-passages`
- `anthropic:` and `openai:` annotation engines
- `make test-wip`, and a CI guard on `wip` marks
- documentation guards in `make lint-documentation`, a generated `llms.txt`
- quickstart tutorial, fit and concepts pages, OpenCode procedure

### Changed

- `--database` and `--embeddings` replace `--db` and `--backend`; `local:` and
  `huggingface:` replace `fastembed:` and `hf:`, aliases kept
- documentation: sidebar by task, one reference page per fact, one heading
  sequence per genre, redirects instead of stubs

### Removed

- `scripts/kb_*.py` and `make kb-*`
- page-level tag classification, which brought no measured gain

## v261129

PDF files join the tagging scripts, chunks carry reserved document metadata,
and `kb-evaluate` tests free tags with indexes kept between runs.

### Added

- PDF files in `kb-context` and `kb-tags`, written to their sidematter
- reserved metadata keys `document.title`, `document.path`,
  `section.headings`
- free tags and kept indexes in `kb-evaluate`

### Changed

- package metadata: SPDX licence, Beta status, Python 3.14
- tagged retrieval documentation rewritten in layers of solution

## v261127

Sidematter files carry tags and metadata next to a document, and tagging skips
unchanged pages.

### Added

- `<document>.sidematter.yaml` merged into chunk metadata
- `kb-context` and `kb-tags` write to sidematter and skip pages by `crc`
- procedure to reproduce the tagged retrieval benchmark

## v261119

Tagged retrieval embeds chunks with tags and section contexts, measured on four
corpora with a pre-registered test. Writes are batched and keyword indexing is
lazy, and the default `top_k` becomes 20.

### Added

- tagged retrieval: `tag_fields` and `tag_bm25`, and a `tags` report (#65)
- per-section metadata under the `sections` front matter key (#65)
- curation scripts `kb-*`, context packs, and knowledge base procedures (#65,
  #66)
- skill `transcode-to-markdown`
- benchmarks of tagged retrieval and indexing (#59)

### Changed

- batched vector writes: first index of 247 files from 17.7 s to 3.6 s (#61)
- lazy, verified keyword indexing (#60)
- default `top_k` is 20 for the SDK, the CLI and MCP
- PDF chunks carry the document information of their file
- repository layout: `fixtures/` passive, examples under `src/`, commands
  under `scripts/` (#67, #68)
- the sdist holds the package only
- performance workbook with measured figures (#59, #62)

### Fixed

- example images build again with the OCR system libraries (#67)
- pages with a date in their front matter index (#63)

## v261103

Fast repeated searches through the MCP server, and a shared knowledge base for
every Kiro workspace.

### Added

- Kiro knowledge base procedure (#55)

### Changed

- the MCP server keeps the embedding model loaded: searches from 1.25 s to
  45 ms (#57)

## v261102

A search skill for agents, one machine-readable output across the CLI, one
index shared by concurrent sessions, and DuckDB 2.0 as baseline.

### Added

- skill `search-duckdb-vectors` (#51)
- self-describing MCP server and tools; `search` returns metadata (#50)
- concurrent sessions share one database file, with a lock timeout (#56)
- HOL-Guard MCP contribution inputs (#53)

### Changed

- DuckDB 2.0 baseline; files written by 2.x are not readable by 1.x
- `--output {json,yaml}` replaces `--json` (#51)
- re-indexing an unchanged folder writes nothing: 16 s to 1 s
- Markdown chunking about 8× faster
- documentation and MCP instructions no longer say read-only (#52, #54)

## v261026

A zero-setup MCP deployment with auto-index on startup and `uvx` launch, and
the removal of the read-only store mode.

### Added

- `mcp --index <folder>` indexes before serving
- `uvx` launch in the Kilo Code procedure

### Changed

- cross-surface links between README, documentation site and PyPI
- advisory `make prune` with vulture

### Removed

- read-only store mode: `read_only`, `DUCKDB_VECTORS_READ_ONLY` and
  `ReadOnlyError`
- unused `DEFAULT_MODEL_ID` constant

## v261025

A general Hugging Face ONNX loader, composite chunking by default with MIME-type
matching, a measured performance guide, `make coverage` and a CLI `--version`
flag.

## v261024

A large feature release: measured performance guidance, a reworked embedding
backend surface, a filesystem-aware chunker contract, PDF ingestion with local
OCR, and a composite chunker for mixed folders.

## v261019

Expose retrieval over the Model Context Protocol with an MCP stdio server,
per-framework guides, a published VitePress documentation site, and README
badges.

### Metrics

- tests: 56 passed, 1 skipped
- python: 2897 lines (40 files)
- markdown: 5209 lines (44 files)

## v261017

A batteries-included install, Markdown front matter in chunk metadata, and a
chunker registry. CI runs the same `make` targets as developers.

### Metrics

- tests: 52 passed, 1 skipped
- python: 2725 lines (38 files)
- markdown: 3998 lines (36 files)

## v261014

First public release: an embeddable semantic-search building block over a local
DuckDB file, with hybrid vector and BM25 retrieval, pluggable embedding and
chunking, a CLI, and container lifecycles.

### Metrics

- tests: 39 passed, 1 skipped
- python: 2379 lines (34 files)
- markdown: 3940 lines (34 files)
