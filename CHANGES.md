# Changelog

All notable changes to `duckdb-vectors` are recorded here. Versions are
tag-driven (`vYYMMDD`); pushing a tag publishes the release to PyPI.

## Unreleased
### Added
- __Spec Kit process layer.__ The repository runs features on GitHub Spec Kit: the `/speckit.*` commands under `.opencode/commands/`, a constitution in `.specify/memory/constitution.md`, and the `gherkin` extension from pytest-agent-bdd. Every past feature is retrofitted as a spec under `specs/<issue-or-9NN>-<slug>/spec.md`, and `.specify/memory/retrofit-map.md` maps every closed issue and documentation page to its unit. `make lint-markdown` now covers `specs/`. (#100)
- __Spec Kit on three surfaces.__ `specify integration install claude` and `specify integration install pi` add `.claude/skills/speckit-*/SKILL.md` and `.pi/prompts/speckit.*.md` beside the OpenCode commands, all sharing one `.specify/` tree. The integration catalog cache under `.specify/integrations/.cache/` is ignored, since it is regenerated on every install. (#102)
### Fixed
- __Sidematter section keys.__ Keys are matched to chunk slugs after reducing both to letters and digits, so `skill-md-only` finds `skill.md-only`, `duckdb-s3` finds `duckdbs3`, and `destroy-retain` finds `destroyretain`. Their tags now reach both the embedding and the keyword index. Keys that still match no section are reported once per document with a count, instead of one warning each.

## v261130
The command line becomes one flat set of commands driven by a `.duckdb-vectors.yaml` manifest, with Bedrock batch jobs and Anthropic and OpenAI engines. The documentation site is restructured around tasks, one home per fact, and automated guards.
### Added
- __Manifest.__ An optional `.duckdb-vectors.yaml` at the root of a knowledge base holds its settings, validated by pydantic models, with `${VAR}` substitution, a refusal of literal secrets in `_api_key` and `_token` keys, and a published JSON Schema. `--manifest`, `DUCKDB_VECTORS_MANIFEST` or a walk up from the current folder find it.
- __New commands.__ `init`, `config` (origins of every value, `--schema`), `status`, `annotate`, `move-tags-to-sidematter`, `move-tags-to-frontmatter`, and the question workflow `generate-questions`, `import-questions`, `split-questions`, `pool-passages`, `judge-passages`, `audit-judge`, `score-audit`, then `evaluate-retrieval`. They replace the `make kb-*` targets.
- __Bedrock batch jobs.__ With a `batch` section, `index` (Bedrock embeddings), `annotate` and `judge-passages` queue their requests as batch jobs and exit with status 3 until the work is done. Running the same command again is the whole procedure.
- __Anthropic and OpenAI engines.__ `annotation.model` accepts `anthropic:` and `openai:` next to `bedrock:`, and `openai_base_url` reaches OpenAI-compatible servers. New extras `anthropic` and `openai`.
- __`make test-wip`.__ Runs only the tests marked `wip`, without the `model` test, and succeeds when none is marked. CI fails when a `wip` mark is left in `tests/`, and `AGENTS.md` tells agents to mark the tests they work on.
### Changed
- __CLI and settings.__ `--database` and `--embeddings` replace `--db` and `--backend`, which stay one release as hidden aliases. The prefixes `local:` and `huggingface:` replace `fastembed:` and `hf:`, which stay as aliases and record the same model identifier, so no index is re-embedded. The precedence is flag, then `DUCKDB_VECTORS_*` variable, then manifest, then default. `report` is merged into `status` and stays one release as a hidden alias.
- __Documentation: square hero image.__ The home page shows a square cartoon of a robot and a duck, cropped from the picture of the introductory blog post, in place of the wide diagram that rendered too small. The diagram stays in the README, "Is it for me?" and the communication kit.
- __Documentation: no "Moved to" sections.__ The 18 stub sections of live pages are gone, and `documentation/.vitepress/redirects.json` sends their old anchors, and those of the tagged retrieval workbook, to the new sections. `make lint-documentation` fails on a new stub, and `docs_link_check.py` checks the targets of the map. "Add a local knowledge base to your agent" ends after the query and links to "Your first agent" for the container.
- __Documentation: one heading sequence per genre.__ Step headings read `Step N: <verb> <object>`, the closing section is `Next steps` (`See also` on references), and each H1 equals its sidebar label, without the genre suffix. A page with a longer title sets `sidebar_label:`. `make lint-documentation` checks the three rules, and the developer workbook gives the sequence of each genre.
- __Documentation: no table of contents in page bodies.__ Ten pages no longer open with a list of links to their own sections, because the "On this page" aside shows it. The aside now lists H2 and H3 headings. `make lint-documentation` fails when a page has three or more such links before its first H2, and the developer workbook states the convention.
- __Documentation: sidebar by task.__ The sidebar has nine foldable groups whose names start with a verb. "Improve retrieval" is merged into "Build your knowledge base", "Deploy your agent" follows it, and the "Connect your tool" items are in alphabetical order. "Answer questions over a Markdown folder" is now "Add a local knowledge base to your agent", and "DuckDB inside" is now "Frequent questions".
- __Documentation: each fact once.__ Nine reference pages hold the facts that
  were repeated: `cli-reference`, `python-api-reference`, `mcp-reference`,
  `configuration-reference`, `embedders-reference`, `chunkers-reference`,
  `ranking-sql-reference`, `tags-reference` and `agents-reference`. Repeated
  install, index, MCP and database-path steps are include fragments
  (`_include-*.md`). The user guide shrinks to a how-to, the architecture page
  keeps the explanation, and the measurements of tagged retrieval move to
  `tagged-retrieval-results-workbook`. A new `connect-guide` compares the SDK
  and MCP paths for all integration guides, and the Connect, Recipes and
  Deploy pages show their level, time and path under the title. Every old
  heading keeps its anchor as a stub that links to the new place.
- __A front door for newcomers.__ The home page is a short landing page with
  four ways in. Three new pages answer the first questions: `fit-workbook.md`
  ("Is it for me?"), `concepts-workbook.md` (core concepts and one glossary)
  and `quickstart-tutorial.md`, a five-minute tutorial that builds its own
  corpus. `make check-quickstart` runs the tutorial's code blocks. The README
  is slimmed to a pointer into the site, and the sections that left the home
  page moved to the user guide and the architecture page.
- __Documentation site navigation.__ The sidebar is regrouped into Get started,
  Connect, Recipes, Deploy, Build a knowledge base, Improve retrieval
  (advanced), Under the hood, Research and Community, with plain labels and
  matching page titles. No URL changes. The home page links to site pages
  instead of GitHub.
- __Communication kit.__ The "Foster adoption" page becomes
  `communication-kit.md`: copy-paste pitches, facts, badges and catalog fields.
  The old URL redirects. The venue registry and submission mechanics move to
  the "Promote a release" section of `CONTRIBUTING.md`.

### Added
- __Documentation guards.__ `make lint` now runs `make lint-documentation`,
  which fails when a page is missing from the sidebar or has no `description`,
  when a page is over its word budget (600 for the home page, 1,200 for
  tutorials, 2,500 otherwise, or a `budget:` front matter value), or when
  `documentation/public/llms.txt` is stale. `llms.txt` is now generated from the
  sidebar and the page descriptions by `scripts/docs_llms_txt.py`. The sidebar
  moves to `documentation/.vitepress/sidebar.json`. `make build-documentation`
  also checks the internal links and anchors of the built site. Every page
  carries a `description`, the conventions are in the developer workbook, and
  each page footer has a "Was this page helpful? Tell us" link. Two dead links
  found by the check are fixed.

- __Knowledge base in OpenCode.__ A new procedure,
  `setup-opencode-knowledge-base-procedure.md`, wires `duckdb-vectors mcp` into
  OpenCode's global config under `mcp.servers`, with one pooled server shared
  by every open directory.

### Removed
- __`scripts/kb_*.py` and `make kb-*`.__ The commands above replace them; release v261127 keeps the old ones.
- __Page-level tag classification.__ `kb_tags.py` brought no measurable gain: its code, prompts, tests and documentation are removed.

## v261129

PDF files join the tagging scripts, chunks carry reserved document metadata, and
`kb-evaluate` tests free tags with indexes that survive between runs. The tagged
retrieval documentation is rewritten in layers of solution.


### Added

- __PDF files in `kb-context` and `kb-tags`.__ Both scripts tag PDF files next to
  Markdown pages and write to the PDF's sidematter file: one context per page
  under `pages.<n>.retrieval.context`, document tags under `retrieval`, and a
  `crc` of the file bytes. The PDF is never modified. `--from-pack` and
  `--check` cover PDF files. `PdfChunker.page_texts()` gives the text of each
  page, as the indexer reads it.
- __Reserved metadata keys.__ The chunkers add `document.title`, `document.path`
  and `section.headings` (Markdown only) to the metadata of every chunk, so that
  `--tag-field "title: $.document.title"` projects them. Etags and vectors of an
  index with no declared tag are unchanged; only the stored metadata gains keys.
- __Free tags in `kb-evaluate`.__ `--free-tags` adds the conditions T, H, P, TH
  and `TH<NAME>`; `--placements` and `--time-embedding` narrow and time them.
  `benchmark_kb_analyze --conditions` applies the rule for a default.
- __Kept indexes in `kb-evaluate`.__ `--index-dir` keeps one index per model and
  condition and reuses it by etag, so a second run on another split, or after a
  failure, embeds only the chunks it has not seen.
### Changed
- Package metadata: SPDX `license = "MIT"` with `license-files` (PEP 639),
  development status Beta, refreshed trove classifiers; `pypdf>=7.2` required,
  Python 3.14 classifier added.
- Tagged retrieval documentation rewritten in layers of solution, starting from
  `troubleshoot-retrieval-procedure.md`.
## v261127

Sidematter files carry tags and metadata next to a document, `kb-context` and
`kb-tags` skip unchanged pages through a front matter `crc`, and a new procedure
reproduces the tagged retrieval benchmark.

### Added

- __Sidematter.__ `<document>.sidematter.yaml` next to a document, merged into
  the metadata of its chunks by the Markdown and PDF chunkers; native metadata
  wins on collision. A PDF sidematter keys per-page entries under `pages`.
- __Tags and `crc` in sidematter.__ `kb-context` and `kb-tags` write there by
  default (`--write-to frontmatter` keeps the old behavior). `make kb-sidematter`
  moves `retrieval`, `sections` and `crc` out of front matter (`--reverse`
  moves them back).
- __Skip unchanged pages.__ A top-level `crc` (CRC32 of the page body) lets both
  scripts skip pages already tagged. `--force` ignores it. `kb-context --check`
  lists pages whose `crc` is missing or stale, with no model call.
- __Reproduction procedure.__ `documentation/reproduce-tagged-retrieval-procedure.md`
  explains how to reproduce the tagged retrieval benchmark.

## v261119

Tagged retrieval: chunks embedded with tags and section contexts read from the
front matter, measured with a pre-registered test on four corpora, with the
curation scripts, the procedures to build a knowledge base, and context packs
to reproduce the public results. The default `top_k` becomes 20.

### Added
- __Context packs for reproduction.__ `fixtures/benchmarks/` holds the section
  contexts written for the Anthropic code set and LegalBench-RAG, gzipped, with
  their licences and checksums, and `kb_context --from-pack` writes them into
  freshly prepared pages with no model call. A pack that names a page or a
  section the folder does not have is refused.
- __Knowledge base procedures.__ A build procedure ties together transcoding,
  tagging, indexing and inspection. The tagged retrieval guide and research note
  became one tagged retrieval workbook, the curation procedure became the
  tagging procedure, and a new inspection procedure reviews tags, their
  distribution and search results.
- __Skill `transcode-to-markdown`.__ An agent skill that converts `.docx`, `.odt`,
  `.pptx` and `.odp` files into Markdown with markitdown, run with `uvx`, ready
  to be indexed. Known limits are listed in the skill and in a new procedure
  page. PDF files are not converted, since they are indexed directly.
- __Tagged retrieval.__ Chunks are embedded with a prefix of tags projected from
  their document's frontmatter with JSONPath (`tag_fields`, `--tag-field`),
  optionally matched in the keyword index too (`tag_bm25`, `--tag-bm25`). The
  stored and returned text stay raw, only changed prefixes are re-embedded, and
  an index built without tags is unchanged. `duckdb-vectors tags` reports each
  tag's coverage, entropy and documents per value, and with `--queries FILE`
  the share of queries that mention its values, to tell effective tags from
  decorative ones. Measured gains and their limits are in the performance
  workbook, and the [tagged retrieval guide](documentation/tagged-retrieval-workbook.md)
  explains how to use it.
- __`scripts/benchmark_tagged.py`.__ A resumable benchmark of the tagged
  retrieval conditions over four datasets and five embedders, with paired
  bootstrap and McNemar tests, leave-one-tag-out and suffix ablations, and a
  reference run with LLM-written chunk contexts. `make bench-tagged` runs it.
- __Per-section metadata in Markdown front matter.__ Under the reserved
  `sections` key, a page maps a `section_path` to metadata for that section's
  chunks only; the Markdown chunker merges it into them and leaves the key out
  of chunk metadata. An entry that matches no section is logged as a warning.
  `MarkdownChunker.sections(text)` lists a page's sections (#65).
- __Knowledge-base curation scripts.__ `make kb-validation`, `kb-context`,
  `kb-tags`, `kb-batch` and `kb-evaluate` (`scripts/kb_*.py`) build a
  validation set with strata, a frozen dev/test split, pooled and LLM-judged
  golden passages and a human audit; write Anthropic's contextual header for
  every section offline, into the `sections` key; derive page tags; run the
  model requests as Bedrock batch jobs; and measure each tag set per stratum.
  Derived values sit under a `retrieval` key, in the page and in each section,
  apart from tags people write (#66). `--model fake` runs the whole path
  offline, at no cost. The
  [tagging procedure](documentation/tag-knowledge-base-procedure.md) walks
  through them (#65).
- __`scripts/benchmark_indexing.py`.__ Measures a first index, an unchanged
  re-index, and a one-file edit, with the time the database file stays locked,
  on a synthetic Markdown folder generated from a fixed seed or on a real one
  with `--folder` (#59).

### Fixed
- __The example images build again.__ Since the PDF chunker joined the base
  install, indexing in a `python:3.12-slim` image stopped at its OCR import,
  for want of the system libraries OpenCV loads. The build stages of the
  example Dockerfiles, and the Dockerfiles shown in the guides, now install
  `libxcb1`, `libgl1` and `libglib2.0-0` (#67).
- __Markdown pages with a date in their front matter now index.__ `Chunk`
  normalizes its metadata to its JSON form: dates and datetimes become ISO 8601
  text, other non-JSON values become their `str()`, and keys become strings.
  Before, an unquoted `started: 2026-05-30` stopped the whole `index_folder`
  run with a `TypeError` (#63).
### Changed
- __The source distribution holds the package only.__ The sdist carries
  `src/duckdb_vectors`, the README, the changelog and the licence, like the
  wheel; fixtures, tests, scripts and documentation stay in the repository, so
  no derived benchmark data is redistributed on PyPI.
- __Test modules are named after the code they test (#68).__ For example,
  `tests/test_duckdb_vectors_config.py` tests `src/duckdb_vectors/config.py`
  and `tests/test_scripts_kb_tags.py` tests `scripts/kb_tags.py`. The tests of
  the curation scripts are split by module, and the helpers they share are in
  `src/development/kb_testing.py`.
- __Repository layout (#67).__ `fixtures/` holds passive data only: the
  versioned prompts (`fixtures/prompts/`), the sample pages
  (`fixtures/markdown/`), PDFs and configuration templates. The runnable
  example agents, which were in `examples/`, each sit in their own folder
  under `src/` (`src/docker-rag-agent/`, `src/lambda-rag-agent/`, ...), and
  the `ping_*.sh` end-to-end checks in `scripts/`. Every command sits under
  `scripts/`: the tagged retrieval
  benchmark is now `scripts/benchmark_tagged*.py` and
  `scripts/benchmark_kb_*.py`, and `benchmarks/` is gone. Helpers shared by
  tests, benchmarks and scripts are in `src/development/`, which the wheel does
  not ship. Downloaded datasets and benchmark results live in `tmp/benchmarks/`.
- __Tagged retrieval results redone (#65).__ The first measurements used
  questions written from one passage alone, a single golden chunk per question
  and an engineering-pages baseline near its ceiling. The benchmark's
  engineering-pages loader, LLM enrichment and question generation are
  replaced by the curation scripts, and the performance workbook reports the
  new, pre-registered runs on four corpora.
- __PDF chunks carry the document information of their file.__ A non-empty
  `title`, `author`, `subject` or `keywords` in the PDF now appears in each
  chunk's metadata next to `page`, so tags such as `title: $.title` work on
  PDFs as on Markdown. Existing PDF rows are rewritten once on the next index
  (embeddings are reused).
- __Default `top_k` becomes 20__ for the SDK (`query`, was 10), the CLI `search`
  verb and the MCP `search` tool (both were 5), set by `DUCKDB_VECTORS_TOP_K`.
  Callers that relied on the old defaults now get more results; pass `top_k`
  to keep the old size.

- __Performance workbook.__ `documentation/performance-guide.md` becomes
  `documentation/performance-workbook.md` (URL `/performance-workbook`), a list
  of questions answered with measured figures first: index size, query time
  and its growth now measured to 100,000 chunks (~105 ms p50) instead of
  extrapolated, first-index and restart times on a real 247-file corpus (~3.6 s
  and ~1 s), search through the MCP server, sharing one index across sessions,
  writing from code, and model choice. The stale ~80% scan share is gone (#59).
- __`scripts/benchmark_performance.py` renamed `scripts/benchmark_queries.py`.__
  It no longer passes the removed `read_only` argument, which made it fail, and
  its synthetic chunks and queries use letter-only words so the keyword index
  holds real tokens; the full-text tokenizer drops digits (#59).
- __"How did these numbers change?" in the performance workbook.__ A table of
  the before and after figures behind each performance change (write-free
  re-index, pooled Markdown chunker, shared index, model kept loaded in the
  MCP server, deferred keyword-index rebuild, batched writes, 256-dim default),
  each pointing at the release that records it, plus a note on the rebuild
  projection that measurement proved wrong (#62).

- __Batched vector writes.__ `put_vectors` (and so `add_texts`) and
  `index_folder` now write each batch with one `DELETE ... IN` and one
  `INSERT ... SELECT unnest(...)` per 5,000 rows instead of two statements per
  chunk, inside one transaction, so a failed batch leaves no partial rows. An
  id repeated within one call keeps its last occurrence, as before, and stored
  `stamped_at` values are unchanged. On an M1 (2021): 50,000 chunks written in
  2,000-chunk `add_texts` batches went from 93 s to 19.7 s, and a first
  `index_folder` of a 247-file Markdown corpus (5,172 chunks) from 17.7 s to
  3.6 s with the default model (#61).

- __Lazy, verified keyword indexing.__ `put_vectors`, `add_texts` and
  `delete_vectors` no longer rebuild the full-text index on every call. A new
  `index_state` table in the database file records whether keyword indexing is
  current: writes mark it stale before the first row changes, and the index is
  rebuilt once, at `close()` or on the first keyword search that finds it
  stale, in any process sharing the file. A row written after the last rebuild
  used to be invisible to keyword search without any error if a writer crashed
  mid-batch; the next search now repairs it. Databases without the table count
  as current; a store with rows but no full-text index builds one. Writing in
  2,000-chunk batches is 10–20% faster (50,000 chunks: 110 s to 93 s); the
  rebuild itself is cheap (0.09 s for 50,000 chunks), and per-row writes
  remain the dominant cost (#60).

- __Documentation.__ README and the docs home page now list the Kiro knowledge
  base next to Kilo Code and link its procedure, and "read-only tool" wording
  is gone from those pages, the user guide, the six harness guides, and the
  Kilo procedure: the tools never change the indexed documents, but opening the
  index can create the database file (#58).

## v261103

Fast repeated searches through the MCP server, and a procedure for a shared
knowledge base across every Kiro workspace.

### Added

- __Kiro knowledge base procedure.__ `setup-kiro-knowledge-base-procedure.md`
  shows how to serve one folder to every Kiro IDE and Kiro CLI workspace: a
  user-level `mcp.json` entry launching `uvx duckdb-vectors mcp --index`, plus
  a global skill that routes house-practice questions to its tools (#55).

### Changed

- __MCP searches keep the embedding model loaded.__ The `mcp` server built a
  new embedder for every tool call, so each `search` reloaded the model. It
  now shares one embedder for its lifetime (also used by `--index` at
  startup), loading the model on the first search under a lock so concurrent
  first calls load it once; each call still opens and closes its own store, so
  sessions keep sharing one index. On the 5,172-chunk engineering-brain index,
  later searches went from about 1.25 s to 45 ms (median); `hf:` and other
  backends that probe their dimension no longer reload on every `report`
  (#57).

## v261102

A one-shot search skill for agents, a single machine-readable output contract
across the CLI, one index safely shared by concurrent sessions, and DuckDB 2.0
as the tested baseline.

### Breaking

- __DuckDB 2.0 baseline.__ The dependency moves from `duckdb>=1.1` to
  `duckdb>=2.0,<3`. Fresh installs were already resolving DuckDB 2.0.0; the
  range now matches what is tested and keeps a future 3.0 from arriving
  untested. DuckDB 2.0 opens databases written by 1.x, but files written under
  2.x cannot be read by DuckDB 1.x, so upgrade every process that shares a
  database file.

- __`--json` removed; `--output {json,yaml}` added.__ The `--json` flag is gone
  from every verb. `index`, `report`, and `search` now take `--output` with
  `json` (the default) or `yaml`, and the human-readable text branches are
  removed — structured output is the standard for every invocation. Scripts
  passing `--json` must drop it (JSON is already the default); pass
  `--output yaml` for YAML (#51).

### Added

- __`search-duckdb-vectors` skill.__ A `SKILL.md` under `skills/` that lets an
  agent drive the package directly — index a folder and run hybrid semantic +
  keyword search over `uvx`, or launch `duckdb-vectors mcp` in the agent's
  process space — with a self-selecting description so the agent can identify
  and leverage it (#51).
- __Self-describing MCP tools and server.__ The `search` and `report` tool
  descriptions are rewritten so an agent can decide when and how to call them,
  and `search` now returns each chunk's `metadata` alongside `chunk_id`,
  `text`, `source`, `title`, and `score`. The server itself now carries a
  `description`, an `instructions` block (scope with `report`, ground with
  `search`; documents never changed; JSON), and the installed package
  `version`, so an MCP client gets whole-server framing at the `initialize`
  handshake rather than only the per-tool descriptions. Each tool docstring
  now documents every returned field and where it comes from (#50).
- __Concurrent sessions can share one database file.__ DuckDB lets one process
  hold a file at a time and used to fail instantly when another held it, so two
  MCP servers on one index split 15/0 on queries and every query failed during
  another session's startup re-index. `VectorStore` now connects lazily, on
  first use, and retries a lock conflict with a short backoff for up to
  `lock_timeout` seconds (`DUCKDB_VECTORS_LOCK_TIMEOUT`, default 10) before
  raising the new `DatabaseLockedError`. Other I/O errors are not retried (#56).
- __HOL-Guard MCP contribution inputs.__ `fixtures/hol-guard/` stages the
  `tools/list` inventory and the reviewed per-tool policy (`review` for both
  tools, file-write and network risk disclosed) behind the HOL-Guard profile
  submitted upstream (#53).

### Changed

- __Re-indexing an unchanged folder writes nothing.__ The indexer now writes
  only chunks that are new or differ from what is stored (etag, source,
  position, title, or metadata), prunes by `chunk_id` instead of restamping
  every row, rebuilds full-text search only when rows changed, and releases the
  file while embedding. On a 247-file corpus (5,172 chunks) a no-op re-index
  went from 16–18 s holding the file throughout to about 1 s (with the pooled
  markdown chunker below) holding it for 0.02 s, and queries from another
  process during it went from 0/10 to 25/25. `IndexReport` gains a `written`
  count, also shown in the `mcp --index` startup log. A row's `stamped_at` now
  records when it was last written, not when it was last seen.
- __Markdown chunking is about 8× faster.__ `MarkdownChunker` used to open a
  DuckDB connection and load the `markdown` extension for every file, about
  85% of its time. It now keeps one connection for a whole indexing run and
  closes it in `end_indexing`: 247 files went from 7.8 s to 0.9 s, with
  identical chunks.
- __Honest MCP server instructions.__ The `initialize` instructions no longer
  call the tools read-only: they state that the tools never change the indexed
  documents, that opening the index can create an empty database file, and
  that `search` embeds the query with the configured backend (local by
  default).
- __Documentation.__ `AGENTS.md` now covers only agentic instructions and
  points to the README for usage (#52); README and the docs index drop the
  stale "opened read-only" wording left after the read-only removal, and the
  README links the Boring Steps blog post (#54).

## v261026

A zero-setup MCP deployment (auto-index on startup, `uvx` launch), the removal
of the read-only store mode, a dead-code sweep, and cross-surface navigation
across the README, docs site, and PyPI.

### Breaking

- __Read-only store mode removed.__ The `read_only` field on `Settings`, the
  `DUCKDB_VECTORS_READ_ONLY` environment variable, the `read_only` argument on
  `VectorStore`, and the `ReadOnlyError` class are all gone. A `VectorStore`
  now always opens writable and ensures its schema — one store mode for both
  reading and writing. The flag had no defined use case and blocked
  write-on-startup patterns (indexing and incremental re-indexing); callers
  passing `read_only=...` or catching `ReadOnlyError` must drop it.

### Added

- __Auto-index on MCP startup.__ `duckdb-vectors mcp --index <folder>` (with
  optional `--recursive`) indexes the folder into the database before serving,
  so an MCP deployment needs no separate indexing step. Indexing is incremental,
  so an unchanged folder is near-instant on restart; the index report is written
  to stderr, keeping stdout clean for the MCP protocol.
- __`uvx` launch for the editor use case.__ The Kilo Code knowledge-base
  procedure now launches the server with `uvx duckdb-vectors mcp --index …`, so
  an end-user needs neither a manual `pip install` nor a pre-built index.

### Changed

- __Cross-surface navigation.__ Every CLI/install documentation page now links
  PyPI inline at the point of use; the docs site gained a per-page "Edit on
  GitHub" link; the Kilo Code knowledge base is surfaced as a fourth use case.
- __Dead-code sweep.__ Added an advisory `make prune` (vulture) and removed the
  unused `DEFAULT_MODEL_ID` constant.

## v261025

A general Hugging Face embedding loader, composite-by-default chunking with
MIME-type matching, a measured performance guide spanning the embedding ladder
plus Qwen and EmbeddingGemma, a `make coverage` target, and a CLI `--version`
flag.

### Breaking

- __`CHUNKER` env var and `chunker` setting removed.__ The
  `DUCKDB_VECTORS_CHUNKER` environment variable and the `chunker` field on
  `Settings` are gone, together with the single-chunker selector. Indexing is
  now composite by default: `index_folder` dispatches each file to the
  registered chunker that claims its MIME type.
- __Chunkers claim files by MIME type instead of file suffix.__ A chunker
  declares a `mimetypes` frozenset; `FilesystemChunker.handles` resolves a
  path's MIME type via the stdlib `mimetypes.guess_type` and tests membership,
  so `.md`, `.MD`, and `.markdown` all map to `text/markdown`.
- The explicit `chunker=` argument on `index_folder` is retained as a
  code-level override for indexing a single format.

### Added

- __General Hugging Face ONNX loader.__ The `hf:<repo-id>` backend now loads the
  large majority of ONNX embedding exports, across four graph shapes handled
  additively: simple encoders, external-data ONNX (co-locating the sibling
  `model.onnx_data`), decoder-style graphs (synthesizing `position_ids` and
  feeding an empty KV-cache, e.g. Qwen3-Embedding), and full-pipeline exports
  that expose a baked-in `sentence_embedding` output (e.g. EmbeddingGemma),
  which the loader prefers over re-pooling the backbone.
- __`make coverage`__ runs the suite under `pytest-cov` and writes an HTML
  report; __`make serve-coverage`__ serves it over a local HTTP server (file
  pages need an HTTP origin). `coverage` is non-blocking for CI and suggests
  `serve-coverage` for interactive viewing.
- __CLI `--version`__ prints the tag-derived package version and exits.
- __Measured performance guide.__ A re-measured retrieval headline at the
  256-dim default (query p50 ~27 ms, embed ~0.3 ms, ~4.5 MB per 1,000 chunks on
  the reference machine), the embedding-model ladder with per-model latency and
  relevance, and measured rows for `hf:onnx-community/Qwen3-Embedding-0.6B-ONNX`
  (1024-dim) and `hf:onnx-community/embeddinggemma-300m-ONNX` (768-dim).
- An opt-in `model` pytest marker (deselected by `make test`) for real-model
  download-and-embed integration tests.

### Changed

- __Entry-point docs state Markdown and PDF indexing clearly__, and describe the
  composite chunker and MIME-type dispatch, replacing the former markdown-only
  framing.
- __Default embedding stays `fastembed:minishlab/potion-multilingual-128M`__
  (256-dim); README and `index.md` now reflect the 256-dim `FLOAT[256]` column
  and the re-measured latency rather than the previous 384-dim figures.

## v261024

A large feature release: measured performance guidance, a reworked embedding
backend surface, a filesystem-aware chunker contract, PDF ingestion with local
OCR, and a composite chunker for mixed-type folders.

### Breaking

- __Embedding backend selectors renamed.__ The `local` backend is removed with
  no alias; use `fastembed:<model>` for the bundled ONNX models and the new
  `hf:<repo-id>` loader for any Hugging Face ONNX model. The `model_identifier`
  etag prefix changes accordingly, so existing `vectors.duckdb` files and
  `DUCKDB_VECTORS_BACKEND=local` configs must be re-indexed/updated.
- __Default embedding model changed__ to `fastembed:minishlab/potion-multilingual-128M`
  (256-dim, static, multilingual) — smaller baked indexes and international
  coverage out of the box, at some relevance cost versus a contextual model.

### Added

- __Hugging Face embedding loader__ (`hf:<repo-id>`): downloads any HF ONNX
  model and runs it through the onnxruntime fastembed already vendors — no
  torch, no new runtime. Flagship example: `hf:Qwen/Qwen3-Embedding-0.6B`.
- __Multilingual embedding ladder__ via fastembed: 256 / 384 / 768 / 1024, plus
  English `bge` tiers, selectable by string.
- __Filesystem-aware chunker contract__: chunkers own the recursive folder walk
  (`chunk_folder` / `chunk_file` / `handles`) with begin/end lifecycle hooks at
  the indexing, folder, and file levels; a `FilesystemChunker` base keeps
  concrete chunkers small.
- __PDF ingestion__ (`pdf` chunker): per-page text via `pypdf`, a local RapidOCR
  fallback for scanned pages, and page-aware chunks carrying `metadata["page"]`
  and `{source}#p{N}:{pos}` ids. `pypdf`, `pypdfium2`, and `rapidocr-onnxruntime`
  ship in the base install.
- __Composite chunker__ (`composite`): indexes a mixed-type folder in one pass,
  dispatching each file to the first registered chunker that claims it; a newly
  registered chunker participates automatically.
- __Performance guide__: a measured retrieval benchmark (p50/p95 on a stated
  machine), a storage-then-compute engineering explanation, the brute-force vs
  HNSW decision, and an in-process vs network-vector-database comparison. Plus
  `scripts/benchmark_performance.py` and `scripts/benchmark_embedders.py`.
- __Real-document PDF fixtures and non-regression tests__ under `fixtures/pdf/`,
  with a synthetic scanned PDF that exercises the OCR path offline.
- __Use-case guide__: set up a local knowledge base in Kilo Code (VS Code) over
  stdio MCP.

### Changed

- __Documentation data-architecture summary__ aligned across the README, the
  website home, and the performance guide; the external blog post corrected to
  observed facts.
- __VitePress Makefile targets renamed__ to `<verb>-documentation`
  (`setup-documentation`, `serve-documentation`, `preview-documentation`) and
  cleanup consolidated into `clean`.

## v261019

Prior release. See the git history for details.
