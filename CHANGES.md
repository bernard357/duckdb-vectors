# Changelog

All notable changes to `duckdb-vectors` are recorded here. Versions are
tag-driven (`vYYMMDD`); pushing a tag publishes the release to PyPI.

## Unreleased

### Added

- __Tune every generating prompt in the manifest.__ The `prompts` section gets four keys beside `generate-section-context`: `generate-local-questions`, `generate-contextual-questions` and `generate-footnote-questions` replace the prompts of `generate-questions --local`, `--contextual` and `--footnote`, and `judge-passage-relevance` the prompt of `judge-passages`, for instance to write questions in the language of the pages. A value is the prompt text, with the placeholders of the packaged prompt, or the path of a file. Answers are cached by prompt text, so an unchanged prompt calls no model, and `validation.json` logs the label of the prompt behind each step: `query-local.v2`, or `generate-local-questions@` and a digest. A text is now recognised by any `{placeholder}`, and only `{document}` has a place, before the others. The names and versions of the packaged prompts sit in one registry, `PROMPTS`, instead of being written in each command. (#124)
- __The agent queries the knowledge base in SQL.__ The MCP server has two new read-only tools. `schema` lists the `kb_*` views with their columns, and the statements of the `.sql` folder of the pages and the reference statements, each with its description and whether it is a check. `sql` runs one of these statements by name, such as `topics`, or a `SELECT` over the views, and returns its columns and rows, at most `max_rows` (100 by default) with `truncated` set beyond. The connection is read-only and locked down with `enable_external_access = false` and `lock_configuration = true`, so a statement can neither write the database, nor reach files or the network with `COPY ... TO`, `read_csv`, `ATTACH` or `INSTALL`, nor lift the lockdown with `SET`; it lasts one call, so the other tools never see it. `report` now counts the documents, topics and subjects, and the server instructions tell the agent to learn the vocabulary of the corpus with `schema` and `sql` before it searches. A store now waits for a read-only connection of the same process, as it waits for another process, so a query never breaks the indexing job. The Windows bundle declares the new tools. (#122)
- __Shorter context prompts, measured.__ `scripts/benchmark_annotations.py --prompt FILE`, repeatable, writes the section contexts of one copy of the pages per prompt and runs the same campaigns on each copy, with a table of median words, output tokens and cost; `--seed-cache` reuses answers cached before, and a scenario set that does not project `$.context` is refused. Two prompts in `fixtures/prompts/` ask for one sentence of at most 20 words: `short`, and `short-page-language`, written in the language of the page. Measured against Anthropic's prompt with potion-256 and bge-small-384, they keep the gain on Anthropic's code set at a third of the length and of the time to embed, lose two thirds of it or more on engineering prose, and lose less than the default on a French book, where no context helps. The default prompt does not change. The [context prompt results](https://bernard357.github.io/duckdb-vectors/context-prompt-results-workbook) hold the registration and every figure. The fake model now answers any prompt with `<document>` and `<chunk>`. (#123)
- __Tune the prompt of section contexts in the manifest.__ A new top-level `prompts` section holds one key per prompt that a knowledge base tunes. `prompts.generate-section-context` replaces the prompt that `annotate` sends to write the context of each Markdown section and PDF page: its value is the prompt text, with `{document}` before `{chunk}`, or the path of a file relative to the manifest. Anthropic's prompt gives contexts of 50 to 100 words, as long as the chunks a small embedder handles well; a shorter prompt keeps the context in proportion. `init` writes the full default prompt, so it can be edited in place. Answers are cached by prompt text, a prompt equal to the default keeps the answers cached before, and `context-report.json` names the prompt that wrote the contexts. A missing file, a missing placeholder or an unknown prompt fails with its key path. (#120)
- __Query and check a knowledge base in SQL.__ The new `sql` command runs SQL over the database, read-only, with no `duckdb` binary needed: a statement given on the command line, or one named after a file. Six views, `kb_chunks`, `kb_documents`, `kb_annotations`, `kb_topics`, `kb_subjects` and `kb_projection`, give a stable surface over the chunks, their annotations and the fields the index was embedded with; `kb_annotations` writes array paths as `[*]`, like `prefix.fields`. Thirteen reference statements, kept in `fixtures/sql` and shipped with the package, answer the common questions; the seven named `check-*` are quality gates, which return one row per finding. A collection keeps its own statements in a `.sql` folder at the root of its pages, next to `.skos.ttl` and `.topics.yaml`, where a file replaces the reference statement of the same name; `sql --init` copies the reference statements there. `sql --check` runs the checks and exits 1 on a finding, so a CI pipeline can stop a bad knowledge base before agents read it. The [SQL check procedure](https://bernard357.github.io/duckdb-vectors/check-knowledge-base-with-sql-procedure) goes from a first query to a GitHub Actions workflow, and the inspection procedure now uses `sql` instead of a Python script. (#121)
- __A check of the Windows MSI on an EC2 instance with no internet access.__ `scripts/validate_windows_ec2.py`, or `make ping-windows-ec2`, starts a disposable Windows Server 2022 instance in a private subnet that reaches only Systems Manager, S3 and Bedrock through VPC endpoints. As a local standard user, it installs the MSI with no admin rights, checks the user `PATH`, checks that `config` shows the offline mode and that `huggingface.co` cannot be reached, indexes `fixtures/pdf` and expects the scanned PDF first with potion and with EmbeddingGemma 2, drives `mcp --index` with a stdio MCP client, and uninstalls the MSI. Every resource is tagged `duckdb-vectors:validation` and removed at the end, after a failure too, and `--cleanup RUN_ID` or `--cleanup all` removes what an interrupted run left. It uses the `boto3` of the development environment: no new dependency. The agent-level check with Pi is not there yet. (#118)
- __Keep a too-frequent concept out of the embeddings.__ `projection.exclude` in `.skos.yaml` lists concepts, by id or prefixed name, that stay subjects of their sections but whose labels `index` never projects, not even as the broader, narrower or related label of another concept. `assess-skos --check` now counts the sections each concept tags, as `annotate` finds them, and warns about one above `projection.max_share`, 25% by default, without failing. A fixed list, reviewed with the scheme, keeps embeddings stable and campaigns replayable, where a share computed at index time would change with the corpus. Annotation is unchanged. (#119)

### Changed

- __SKOS concepts are measured, and lose on one book.__ A test campaign on *Homo sapiens var. hortus*, 337 questions, with a scheme of 32 concepts curated by a person who knows the book, found that the concept labels before the text cost Pass@10: -0.032 and -0.038 with mpnet-768, counted after Holm, and -0.018 and -0.023 with potion-256, not counted. No interval reaches a gain. The [SKOS concepts page](https://bernard357.github.io/duckdb-vectors/skos-concepts-workbook#what-gain-can-you-expect) holds the table, and the annotations hub and the annotation skill no longer say "not measured". (#119)
- __`init` names every prompt, commented out.__ The `prompts` section that `init` writes now lists the five keys commented out, each set to the path of its reference file and followed by the label of its packaged prompt, instead of the full text of the context prompt. A knowledge base that sets no key runs the packaged prompts and gets their next versions; uncommenting a line runs the same packaged prompt, with its cached answers. Manifests written since #120 keep the text of `contextual-header.v1`, which still loads as that prompt. (#124)
- __The reference prompts sit in `fixtures/prompts/`.__ The packaged prompts move from `src/duckdb_vectors/generation/prompts/` to `fixtures/prompts/`, beside the reference SQL statements, and ship in the wheel and the sdist under `duckdb_vectors/references/prompts`. The candidate prompts `short` and `short-page-language` stay there as recipes, not as packaged prompts. (#124)
- __Section contexts move to `context`.__ `annotate` writes the context of a section at `sections.<path>.context`, and of a PDF page at `pages.<n>.context`, instead of under `retrieval.context`, so the projection reads `context: $.context`, and `init` proposes it. Every `annotate` run that writes moves a context left under `retrieval.context` to `context`, with no model call, and drops `retrieval` once empty; `annotate --check` lists the pages still to move. `retrieval` stays for document tags. __Upgrade:__ run `duckdb-vectors annotate`, replace `$.retrieval.context` with `$.context` in `prefix.fields`, scenario files and `DUCKDB_VECTORS_PREFIX_FIELDS`, then run `index`. (#120)
- __The `metadata` column has the JSON type.__ It held the same JSON as `TEXT`. The first command that opens a database written before converts the column in place, in one transaction; `sql` reads an older file as it is. Code that reads the column through the JSON functions sees no change, and the arrow operators, such as `metadata->>'$.topics'`, now need no cast. (#121)
- __`assess-skos` speaks the language of the pages.__ The labels of the proposed scheme, and the `language` of `.skos.yaml`, now take the `lang` or `language` key of the front matter, else the language whose frequent words the pages use most among English, French, German and Spanish; `--language` sets it. A French book no longer gets labels tagged `@en`. Concept ids, topic ids and namespace names fold accents into plain letters, so `Maïs` gives `mais` and not `ma-s`; files written before keep their ids. (#119)
- __`assess-skos` starts from curated topics.__ When the pages have a `.topics.yaml`, or `topics.scheme` in the manifest, every topic becomes a concept with its id, its aliases as `skos:altLabel` and its description as `skos:definition`, and none is cut to the bound of 20. A person then adds only the hierarchy. (#119)
- __Notes and topics are measured, and show no gain on one book.__ A test campaign on *Homo sapiens var. hortus*, 337 questions, potion-256 and mpnet-768, found no effect of the notes suffix or the topics suffix; English contexts cost 0.090 of Pass@10 with mpnet. The [footnotes results](https://bernard357.github.io/duckdb-vectors/footnotes-results-workbook#do-projected-annotations-help-on-this-book) hold the table; the notes, topics and model context pages, the annotations hub and the annotation skill say so. The evaluation workbook now shows a real campaign: the context of Anthropic's code set cuts failure@20 by 32%, as published. The hub and the skill now count 4 of 6 context tests that help, not 7 of 9.

### Fixed

- __A context pack applies to pages whose section ids keep their dots.__ `annotate --from-pack` refused the pack of Anthropic's code set, because the pack names `clipboard-rs` where the chunker now writes `clipboard.rs`, and wrote nothing. A pack key that differs from a section only in punctuation is now written under the section of the chunker, as `index` already matches sidematter keys. The smoke test of `fixtures/evaluation/tagged/` failed too, since its pages had no concept scheme for the SKOS scenarios: they now have one. A rehearsal on a fresh clone found both, and the [evaluation workbook](https://bernard357.github.io/duckdb-vectors/evaluation-workbook#how-do-you-replay-the-code-set-campaign) now lists every command of the replay of the code set campaign. (#119)
- __SKOS scenarios are scored with the scheme of the baseline.__ A campaign gave a scenario no SKOS scheme unless the scenario named one: `evaluate-campaign --baseline` and `scripts/benchmark_annotations.py` dropped it, so a `$.skos` projection embedded the baseline text and scored exactly no gain. A scenario now takes the scheme of the command, else that of the baseline, its `skos.scheme` or the `.skos.ttl` beside its pages, and one that projects `$.skos` with no scheme is refused. SKOS campaigns run with `--baseline` before this change measured nothing. (#119)
- __A standard user can install the Windows MSI quietly.__ The WiX template of Briefcase gives the install folder an access list that lets only administrators and SYSTEM write, and the quiet install of a user without admin rights applied it, then failed to write its first file (error 1310, then 1603). The check on EC2 found it; the release workflow installs as an admin and could not. `scripts/prepare_windows_bundle.py` now removes that component from the WiX file before `briefcase package`, and fails when a later template names it in another way. The workflow checks that the installed folder inherits its permissions. The MSI of v261209 is affected. (#118)

## v261209
Windows becomes a first-class platform: an offline MSI and a Claude Desktop extension carry Python, both embedding models and the OCR stack, CI runs on Windows, and the MCP server indexes in the background and offers an `index` tool. Retrieval gains annotations (breadcrumbs, notes, SKOS concepts, topics) with reference sets and campaigns to measure them, and PDF chunks lose their running headers and footers. __Upgrade notes:__ `mcp --index` now answers before indexing ends, so pass `--foreground` to keep the old behaviour; the MSI and the `.mcpb` are not signed, so Windows SmartScreen warns on first run; `tags.fields` and `tags.bm25` are replaced by `prefix.fields`, `suffix.fields` and `bm25`, with no alias; re-index PDF files and pages with deep headings or footnotes. This entry also covers the changes tagged as v261205, which had no section of its own.
### Added
- __A Claude Desktop extension for Windows.__ Each `v*` tag now also attaches `duckdb-vectors-windows.mcpb` to its GitHub release: an MCP bundle of the `binary` type that wraps the same frozen folder as the MSI, models included, so a Claude Desktop user installs it with a double-click, picks a documents folder in a dialog, and searches it with no network connection. The server indexes the folder and its sub-folders in the background into `%USERPROFILE%\AppData\Local\duckdb-vectors\claude-desktop.duckdb`, and offers `search`, `report` and `index`. It searches one folder with the default model; use the MSI for the CLI, other MCP clients, several folders or EmbeddingGemma 2. The bundle is not signed. `deploy-windows.yml` packs it with the `mcpb` CLI, unpacks it, and starts its server as Claude Desktop would with the new `scripts/smoke_mcp_bundle.py`, which indexes, searches and re-indexes over stdio. `scripts/prepare_windows_bundle.py --mcpb OUT` lays out the bundle. (#115)
- __A database in a new folder.__ The store now creates the folder of its database file when it does not exist, so `--database` can name a path that nothing has created yet. (#115)
- __An offline installer for Windows.__ Each `v*` tag now attaches `duckdb-vectors-YY.MM.DD.msi` to its GitHub release: about 0.9 GB with Python, the dependencies, the Visual C++ runtime, the OCR models and both embedding models, potion-multilingual-128M by default and EmbeddingGemma 2, with their licences. It installs for the current user, without admin rights, and puts `duckdb-vectors` on the user's `PATH`. The installed command uses its bundled models and the offline mode by default; a flag, a `DUCKDB_VECTORS_*` variable or a manifest key still wins. A database does not record its model yet, so search an EmbeddingGemma 2 index with the same `--embeddings` that built it. The release workflow, `deploy-windows.yml`, installs the MSI on `windows-latest` and indexes and searches with each model before it attaches the file. The MSI is not signed, so Windows SmartScreen warns on first run. (#114)
- __Run with no network.__ `fetch-models MODEL... --to DIR` downloads `local:` and `huggingface:` models, with their licence or model card, into a folder to copy to a machine with no network; files already there are not downloaded again. `embeddings.models_folder` (`DUCKDB_VECTORS_MODELS_FOLDER`) names that folder for both embedders, and `embeddings.offline` (`DUCKDB_VECTORS_OFFLINE`) forbids every download: a model absent from the folder now stops the command at once, with exit status 1 and a message naming the model, the folder and the file an interrupted fetch left out, instead of waiting on a network it cannot reach. The console script now runs `duckdb_vectors.cli:main`, which prints that message without a traceback. (#114)
- __EmbeddingGemma 2 on the `huggingface:` backend.__ `huggingface:onnx-community/embeddinggemma-2-ONNX` reads 2,048 tokens, carries the Apache 2.0 licence, and keeps the database as small as potion: the backend downloads only its quantized text model (about 0.33 GB of a 7 GB repository), feeds empty image, video and audio inputs, adds its query and passage prompts, embeds 8 passages at a time and cuts each vector to 256 values at unit length. The `huggingface:` backend takes these settings from a catalogue of known repositories, and its arguments `onnx_file`, `query_prompt`, `passage_prompt`, `max_length`, `dimensions` and `batch_size` set them for any other. A model cut to fewer values records the size in its identifier. On the HSVH reference questions it misses a third of the evidence at k=5 in vector mode, where potion misses more than half, but it indexes about 450 times slower: 13.5 minutes for 1,166 chunks on an M1 Pro, against 2 seconds. Let `mcp --index` index in the background. (#114)
- __Questions and answers travel with the pages.__ `.questions-and-answers.yaml` at the root of the pages, version 2 of the reference set, quotes its evidence instead of naming chunk ids, so one file scores any chunking of the same pages. `evaluate-retrieval` and `evaluate-campaign` read it when `--reference-set` is not given, and leave out the questions whose quotes left their page (stale) or that no chunk can match (unreachable). `check-questions-and-answers` lists stale questions and exits with status 1. `scripts/convert_questions_and_answers.py` converts questions judged by chunk id, once, with no model (#117).
- __embeddinggemma-300m on the `local:` backend.__ `local:google/embeddinggemma-300m` reads 2,048 tokens and ranks French, English, German and Spanish passages on the same subject together. fastembed lists the prompts the model was trained with but does not add them; the backend now embeds a passage as `title: none | text: …` and a query as `task: search result | query: …`. Embedders may offer `embed_query`, and search uses it. (#110)
- __Spec Kit process layer.__ The repository runs features on GitHub Spec Kit: the `/speckit.*` commands under `.opencode/commands/`, a constitution in `.specify/memory/constitution.md`, and the `agent-bdd` extension from bernard357/pytest-agent-bdd#36 (renamed from `gherkin`). Every past feature is retrofitted as a spec under `specs/<issue-or-9NN>-<slug>/spec.md`, and `.specify/memory/retrofit-map.md` maps every closed issue and documentation page to its unit. `make lint-markdown` now covers `specs/`. (#100)
- __Claude Code and pi integrations:__ the `/speckit.specify` loop is now discoverable in Claude Code (`.claude/skills/speckit-*.md`) and pi (`.pi/prompts/speckit.*.md`), in addition to OpenCode's MCP commands (`.opencode/commands/`). Both are generated by `specify integration upgrade` and should never be hand-edited. (#102)
- __Concepts from a SKOS scheme.__ `init-skos` writes a concept scheme, `skos.ttl`, and its policy, `skos.yaml`, at the root of a knowledge base, and sets `skos.scheme` in the manifest (`--skos-scheme`, `DUCKDB_VECTORS_SKOS_SCHEME`). `init-skos --check` and `status` report the findings of the scheme against its policy. `annotate` finds the labels of the scheme in each section of a Markdown page and each page of a PDF file, without a model, and writes the concepts under `skos.subject` in the sidematter; `annotate --check` reports stale subjects. `index` resolves the subjects of each chunk into the reserved `skos` key, with the labels of its concepts and the labels one step broader, narrower or related, so `prefix.fields` and `suffix.fields` can project them, for example `$.skos.broader[*]`. `index` also writes the tables `concepts`, `concept_edges` and `chunk_subjects`, and the new `graph` command prints them as Mermaid or Turtle. `evaluate-retrieval` resolves the scheme of a scenario manifest, so a SKOS projection can be scored against the baseline. The Turtle parser, `rdflib`, comes with the new optional extra `duckdb-vectors[skos]`: SKOS is a standard RDF vocabulary, and no module of the standard library reads Turtle. (#109)
- __Assess a collection before annotating it.__ `assess-skos` and `assess-topics` read the pages and propose a bounded vocabulary from their front matter, titles, headings, bold terms and link texts, with the pages each candidate covers. Case variants fold into the label, plurals into aliases, and `broader` comes from the heading hierarchy. The proposal calls no model, is the same on every run, and stops at 20 entries and a depth of three. It goes to dot files at the root of the pages, `.skos.ttl` with `.skos.yaml`, or `.topics.yaml`, and the manifest gains `skos.scheme` or `topics.scheme`. A curated file is never replaced without `--force`; `--dry-run` only prints, and `--check` validates the vocabulary in use. `make assess-skos`, `make assess-topics`, `make lint-skos` and `make lint-topics` run them on `documentation/`, whose curated vocabularies are committed, and `make lint` checks both. (#110)
- __Topics.__ `annotate` matches the labels and aliases of `.topics.yaml` in each section, whole word and case insensitive, and writes them under the reserved `topics` key of the sidematter; a page whose front matter sets `topics` is left alone. The chunkers put the topics of the page and of its section on every chunk, like `skos.subject`, so `prefix.fields` and `suffix.fields` project them with `$.topics[*]`. `fixtures/topics/` is a replayable example, with the text each chunk is embedded with. (#110)
- __Reference sets.__ `export-reference-set FILE --licence ID` writes the judged and split questions of a work folder as one portable YAML file, with a SHA-256 digest over the fields that change a score, and `import-reference-set FILE` makes such a file the questions of a work folder, its frozen split kept. Both refuse an unrated question, a valid question without golden evidence, a duplicate id or an unknown stratum, and never overwrite without `--force`. `fixtures/evaluation/reference-set.template.yaml` explains every field, and `fixtures/evaluation/tagged/` is a 14-question smoke test over `fixtures/tagged/`. (#110)
- __Campaigns.__ `evaluate-campaign --reference-set FILE --scenarios DIR` scores a folder of scenario manifests against one baseline in one run: the baseline is indexed once, one Holm correction is applied across the scenarios, and a scenario that disagrees with the baseline on `pages`, `work`, `embeddings`, `chunking` or `annotation` is refused before anything runs. It writes one result file per scenario, readable by `compare-results`, and `campaign.json` with the reference-set digest, the manifest digests, the digests of `.skos.ttl`, `.skos.yaml` and `.topics.yaml`, the git state, the model, the chunker, the p-values before and after correction, and the gains per stratum. `fixtures/scenarios/` gains `context`, `notes`, `skos-labels`, `skos-hierarchy`, `topics` and `breadcrumbs-notes-context`. (#110)
- __Retrieval annotations in the documentation.__ A new sidebar group, "Prepare retrieval annotations", holds a hub, `annotations-workbook`, that maps each symptom to a method with its cost and evidence; one page per method, `model-context-workbook`, `breadcrumbs-workbook`, `notes-workbook`, `skos-concepts-workbook` and `topics-workbook`, each with its use cases, procedure, measured gain or an explicit "not measured", cost and limits; and `evaluation-workbook`, the standard evaluation process, from the reference set to the decision rule and the mistakes of the first benchmark. The existing procedures link to them, and `evaluate-retrieval-procedure` shows a campaign. (#110)
- __Two agent skills.__ `skills/annotate-duckdb-vectors/` assesses a folder, stops for a person's review, annotates, checks the coverage and writes the scenario manifests, with the scripts `assess_collection.py`, `inspect_annotations.py` and `write_scenarios.py`. `skills/evaluate-duckdb-vectors/` validates a reference set, checks and runs a campaign, and prints every gain with its interval and provenance, with `validate_reference_set.py`, `run_campaign.py` and `summarize_campaign.py`. The scripts use the standard library and the package only, and `make lint` checks them. `search-duckdb-vectors` points to both. (#110)
- __Annotation benchmark and the #110 spec.__ `scripts/benchmark_annotations.py` repeats `evaluate-campaign` over a matrix of annotation methods, placements, keyword index and embedding models, one campaign per model, and prints one table. `specs/110-annotations-federation/` holds the spec, plan and tasks of the issue, and eight feature files in `features/` give each of its requirements, FR-036 to FR-061, an acceptance scenario. A test now checks that `.skos.ttl`, `.skos.yaml` and `.topics.yaml` are never indexed, listed as pages, counted as documentation pages or linted as Markdown, with a new `make print-markdown-files` target. (#110)
- __Running headers and footers of PDF pages are dropped.__ The `pdf` chunker drops the lines that a document repeats at the top or the bottom of its pages, such as a title, a notice or a page number, before it cuts the pages into windows, so they are no longer embedded, matched by keyword search or returned with every result. A line is dropped when it is among the first or last three lines of at least three pages and of half the pages, or half the odd or even pages; digits are ignored, so `Page 3 of 50` matches `Page 4 of 50`. Documents of fewer than four pages are left as they are. Keep the lines with `--keep-repeated-lines` on `index` and `annotate`, `DUCKDB_VECTORS_DROP_REPEATED_LINES=false`, `chunking.drop_repeated_lines: false` in the manifest, `pdf:drop_repeated_lines=false` as a chunker spec, or `PdfChunker(drop_repeated_lines=False)`; a flag wins over the variable, which wins over the manifest. `annotate` follows the same setting for the topics, concepts and contexts of PDF pages. The composite now gives each option of its spec to the chunker that declared it with `register_chunker(..., options=...)`. Run `index` again: the changed pages are embedded again, the others keep their vectors. `scripts/transcode_pdf_fixtures.py` no longer overwrites the ground truth of the OCR fixture. (#116)
- __Refresh the index from the agent.__ When the MCP server has a folder, `--index FOLDER` or a manifest that names its `pages`, it offers a third tool, `index`, which re-indexes that folder in the background and returns the `indexing` object of `report`; the agent calls `report` until the job is `idle`. A user who works only through an agent can now say "I added documents" without the CLI or a restart. The tool takes no path, so an agent cannot index another folder of the machine, and a call while a job runs returns the running job instead of starting a second one. With a manifest alone, the server does not index at start-up. A search-only server keeps its two tools. The server instructions now promise that no tool changes your documents, rather than the index. `mcp` gains `--no-recursive`, and recurses as the manifest says when neither flag is given. Leave `index` out of the tools a client approves automatically: it writes the database. (#113)
### Changed
- __One `Makefile` for Linux, macOS and Windows.__ Targets run the venv tools through `uv run` instead of `.venv/bin/`, under bash (Git Bash on Windows), and `make setup` syncs the venv from `uv.lock` with `uv sync`, which removes packages installed by hand. `.python-version` pins Python 3.12 by default, since `onnxruntime` has no wheel for the newest Python; `make setup PYTHON_VERSION=3.13` picks another. `integrate.yml` adds a Windows leg, which fails the build like the Ubuntu ones. (#111)
- __`mcp --index` indexes in the background.__ The server answered the client only once the folder was indexed, so the first index of a large folder, such as 50 PDF files of 50 pages, ran past the start-up timeout of the MCP client, and an agent with no CLI at hand could not get past it. The server now answers at once and indexes in a background thread. `report` gains an `indexing` object: `running`, `idle` or `failed` with the error, the folder, the files done out of the total, the chunks, embedded and reused counts, and the start and end times. While the job runs, `search` returns what is already indexed, with `"indexing": "running"` in its `_meta` and a last text block saying that the results may be incomplete. A failed job leaves the server up. __Pass `--foreground`__ to index the whole folder before serving, as before. To make partial results visible, `index_folder` now writes chunks in batches of whole files, `BATCH_CHUNKS` (256) at least, and takes `batch_size` and a `progress` callback; the keyword index is still rebuilt once at the end of a run, and a keyword search during the run repairs it first. Threads of one process now share one lock per database file for keyword rebuilds and row writes, which ends the catalog write-write conflicts that two threads rebuilding at once could raise. (#112)
- __mpnet replaces MiniLM in the benchmarks.__ `paraphrase-multilingual-MiniLM-L12-v2` reads 128 tokens, and 95% of the chunks of a French book, for example, are longer: it never saw the end of a chunk, nor any suffix field. `scripts/benchmark_tagged_sweep.py` runs `paraphrase-multilingual-mpnet-base-v2` (512 tokens) instead, and `scripts/benchmark_embedders.py` drops MiniLM and adds embeddinggemma. The results already published with MiniLM-384 were measured on the first 128 tokens of each chunk. (#110)
- __`annotate` without a model.__ The breadcrumbs, notes, concept subjects and topics never needed a model, but `annotate` refused to run without `annotation.model`, so writing them meant paying for contexts or faking them with `--model fake`. Without a model, `annotate` now writes them alone, says that it skipped the contexts, and sends nothing; `--no-context` does the same when a model is set. `annotate --check` then expects a current `crc` only when contexts are in use, and `--dry-run` lists the pages a run would change. (#110)
- __`init-skos` is deprecated, and vocabularies are dot files.__ `init-skos` stays one release as an alias of `assess-skos --template` and warns on stderr. The scheme and its policy are now `.skos.ttl` and `.skos.yaml` at the root of the pages, the default of `skos.scheme`; a legacy `skos.ttl` and `skos.yaml` are still read, with a warning. Rename them with `git mv skos.ttl .skos.ttl` and `git mv skos.yaml .skos.yaml`. (#110)
- __Icon links in the documentation navbar.__ The `PyPI` and `GitHub` text links at the top right of the documentation site are replaced by two icons, so GitHub no longer appears twice and the navbar takes less room on small screens. Hover or keyboard focus on an icon shows its destination, `PyPI project` or `GitHub repository`, in the navbar and in the mobile menu. (#101)
- __Constitution 1.0.1 and agent steering.__ The constitution names the `agent-bdd` commands (`draft`, `scaffold`, `verify`) in place of `speckit.gherkin.draft`. `AGENTS.md` again carries the agent instructions that were replaced by a status line: the git workflow, the verification gate, the `wip` test convention, the Spec Kit loop, the house conventions, where files go, and the generated files never to edit by hand.
- __Breadcrumbs and notes in the sidematter, placed before or after the chunk.__ `annotate` now writes two attributes for each section of a Markdown page to its sidematter, without a model, on every run: `breadcrumbs`, the titles of the headings above the section, one per line, and `notes`, the GFM footnotes that the section calls, the calls of its heading first, each as a YAML literal block with one line per entry. A value that the front matter already holds is not written, and the front matter wins. `annotate --check` also reports pages whose breadcrumbs or notes are stale, for example after `chunking.max_depth` changes. The chunker no longer moves footnote definitions or appends a `Notes:` trailer: calls and definitions stay in the chunk text. (#108)
- __`prefix.fields`, `suffix.fields` and `bm25` replace `tags.fields` and `tags.bm25`.__ A projected field goes before the chunk text (`prefix.fields`, `--prefix-field`, `DUCKDB_VECTORS_PREFIX_FIELDS`) or after it (`suffix.fields`, `--suffix-field`, `DUCKDB_VECTORS_SUFFIX_FIELDS`), and `bm25` (`--bm25/--no-bm25`, `DUCKDB_VECTORS_BM25`) matches both in keyword search. A value of several lines continues under its label, indented by two spaces. A flag wins over the environment, which wins over the manifest. __Breaking, with no alias:__ `--tag-field`, `--tag-bm25`, `DUCKDB_VECTORS_TAG_FIELDS`, `DUCKDB_VECTORS_TAG_BM25` and the `Settings` arguments `tag_fields` and `tag_bm25` are gone. The manifest keys `tags`, `chunking.footnotes` and `chunking.note_words`, and the chunker options `footnotes` and `note_words`, fail with a message that names their replacement. The reserved key `section.headings` is gone too: project `$.breadcrumbs` instead. __Run `annotate`, then re-index__ the pages that have footnotes, and any index that projected tags. `init` fills `prefix.fields` with `breadcrumbs` and `retrieval.context`, and `suffix.fields` with `notes`, when existing sidematter files hold them. (#108)
- __A scenario is a manifest.__ `evaluate-retrieval` scores one scenario, the projection of the manifest given with `--manifest`, against a baseline that projects nothing. It takes the same `--prefix-field`, `--suffix-field` and `--bm25` options as `index`, and names its result file after the stem of the manifest, with `+flags` when a flag changed it. `compare-results` compares two scenarios. `--tags`, `--free-tags` and `--placements` are removed. Ready-made scenarios for the title, the breadcrumbs and notes, and the path of a page are in `fixtures/scenarios/`, and the tagged benchmark, `scripts/benchmark_tagged.py`, takes the same manifests with `--scenario`; its `tags_bm25` condition and `--tag-field` are gone. (#108)
- __Heading depth in the manifest.__ `chunking.max_depth`, from 1 to 6 and 3 by default, sets the deepest heading that opens a section of its own, so a book with long chapters can get a section, and a contextual tag, for each subsection. Re-index and annotate again after a change. (#103)
- __Footnote questions and two-chunking comparisons.__ `generate-questions --footnote N` writes questions that need a passage and the footnote it calls. `import-questions --from WORK` copies the questions and the frozen split of another work folder, to judge them again under another chunking, and `compare-results` compares two result files on the questions they share. The local and contextual question prompts move to version 2, which writes questions in the language of the passage. A footnote question keeps the text of its note, and `judge-passages` grades the calling passage and the whole note together, so a note cut by a window does not void the question. `import-questions --from` also copies the cached answers of the judge, so a passage that both chunkings share is judged once. (#103)
### Fixed
- __`mcp --index` indexes as `index` does.__ The server ignored the chunking settings of the manifest and its exclusions, so it could chunk pages otherwise than `duckdb-vectors index`, then re-embed and prune them on the next run, and index the work folder. It now uses the same chunker and skips the same files. (#113)
- __Waiting for a locked database works on Windows.__ `VectorStore` waited for another process to release the database file only when DuckDB said `Could not set lock`, its words on Linux and macOS. On Windows DuckDB reports a held file as `Cannot open file` followed by the words of the system, in its language, so a second MCP server, search or index failed at once instead of waiting, and two processes could not take turns on one file. The store now waits there on any refusal to open a file that exists, and `DatabaseLockedError` quotes what DuckDB said. (#111)
- __`source` values use `/` on Windows too.__ The chunkers, `annotate --check`, the assessments and `move-tags` turned a page of a subfolder into `guides\setup.md` on Windows, so chunk ids, stale lists and manifest keys did not match those written on Linux or macOS. They now always read `guides/setup.md`. A `.gitattributes` keeps LF line endings in every checkout, so fixtures read the same on every system. The `path` of a free tag reads `product/beacon/setup` on Windows too, and the scripts of the annotate and evaluate skills write UTF-8, so a pipe with the cp1252 code page of Windows no longer stops them at the first `≈` or accented label. (#111)
- __Results measured on cut chunks.__ The results workbooks, and the pages that quote them, reported paraphrase-multilingual-MiniLM-L12-v2 next to potion and bge-small. That model reads 128 tokens, so 55% to 99% of the chunks of each corpus were cut before any tag was added, and its gains measured the start of each chunk only. Its results are left out, with a note that says why; the result files keep them. The counts follow: four of the six reported context tests help, the gain on contracts and SEC filings reaches +0.121 and +0.124 with bge-small, and the free tags decision table counts two models. No decision changes. (#110)
- __The input window in the `tags` report.__ The report assumed 512 tokens for every `local:` model and estimated tokens at four characters each, so it never warned that MiniLM cuts at 128. It now reads the window of the loaded model, else the one fastembed's catalogue gives, counts tokens with the tokenizer of the model, and says how many chunks exceed the window with no tag at all, which never get a suffix field embedded. The documentation said that fastembed cut every model at 512 tokens; fastembed 0.9.0 cuts MiniLM at 128 and embeddinggemma at 2,048. (#110)
- __A curated list of more than 20 topics.__ `assess-topics --max-topics` proposes up to 50 topics, but `assess-topics --check`, `annotate` and `index` refused a `.topics.yaml` of more than 20. A book of many chapters can now keep up to 50 topics; the proposal still holds 20 by default. (#110)
- __`assess-topics` and `assess-skos` on a book.__ The assessor read a comment in a code block, such as `# compute the range` in R, as a heading, and rejected every numbered heading, such as "2.2.4 Vernalisation", because its numbers counted as one-letter words. On a book split into 23 chapters it proposed one topic. Code blocks are now left out, the number of a heading is dropped, and so is a title prefix that every page shares, such as the name of the book. A collection of fewer than 30 pages is counted in sections rather than pages: a candidate qualifies when it covers two sections, a chapter title qualifies alone, and candidates are ranked by the sections they cover. Introduction, conclusion, definitions and their French forms are page furniture. (#110)
- __Input window of `local:` and `huggingface:` models.__ The `tags` report looked the window up by the legacy prefixes `fastembed:` and `hf:` only, so it never warned that a prefix pushed a chunk past the 512 tokens of the default model. Both spellings now map to 512 tokens, and `local:hashing` has no limit. (#110)
- __Sidematter section keys.__ Keys are matched to chunk slugs after reducing both to letters and digits, so `skill-md-only` finds `skill.md-only`, `duckdb-s3` finds `duckdbs3`, and `destroy-retain` finds `destroyretain`. Their tags now reach both the embedding and the keyword index. Keys that still match no section are reported once per document with a count, instead of one warning each.
- __Home paths in the manifest.__ A `pages`, `database` or `work` value that starts with `~` was joined to the folder of the manifest, as in `kb/~/questions`. It now points to the home folder, so questions can live next to the data set that they refer to.
- __`score-audit` with a passage the judge did not grade.__ A sheet written before the questions were pooled again could hold a passage that the judge never graded, and `score-audit` crashed on it. Such a passage is now left out of κ and counted in `unjudged`. (#103)
- __`compare-results` with a stratum named `all`.__ The comparison appended to the list of all questions while it read it, and never ended. The stratum `all` is now the whole set once. (#108)
- __`evaluate-retrieval --top-k` without 20.__ The summary always read k=20, so a run with other values of k crashed after writing its results. It now shows the largest k of the run.
- __Markdown: text under deep headings is indexed.__ The markdown chunker dropped every section whose heading is deeper than `max_depth` (3 by default), so a book with `####` and `#####` headings lost most of its text. That text is now appended to the nearest enclosing section, after a line with its heading, and `annotate` sees the same sections. Pages without deep headings keep the same chunks and ids. Re-index the pages that have deep headings: their chunk texts change, and so do the positions in their chunk ids. Fixes #105.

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
