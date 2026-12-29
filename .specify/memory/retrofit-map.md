# Retrofit map

**Created**: 2026-12-02 · **Owner issue**: #100 · **Scope**: every closed issue (#1–#98),
every `documentation/*.md` page, and the feature evidence in `CHANGES.md`.

Closed issues and documentation pages are classified as **spec-unit** (they deliver or
evidence a feature that owns a retrofitted `specs/<id>-<slug>/spec.md`) or
**traceability** (a chore, fix or doc step covered inside a unit's sources). The
documentation-site cluster (#76, #78–#97) collapses into one unit, `4-documentation-system`,
per the decision on #100. Open issues (#62, #99) are not retrofitted; #100 is the
adoption itself and needs no spec.

## Conventions for retro specs

- Location: `specs/<id>-<slug>/spec.md`; `<id>` is the primary issue number when one
  exists, a synthetic `9NN` otherwise (`901`).
- Structure follows `.specify/templates/spec-template.md`, with two retro deviations:
  the `Input` line is replaced by a `**Sources**` line citing the primary and covered
  issues, the documentation pages and the release, and `**Status**` reads
  `Complete — retrofitted (2026-12-02)`.
- Retro specs describe delivered behavior; new features start from `/speckit.specify`
  and may cite retro specs as sources.
- Gherkin drafts are deferred from the retrofit (decision on #100): no `features/`
  binding until the first real feature run proves the loop.

## Units

| Unit | Feature | Primary issue | Covered issues | Documentation pages | Releases |
| --- | --- | --- | --- | --- | --- |
| `1-core-hybrid-search` | Core hybrid search: VectorStore over one DuckDB file | #1| #10, #48 | `concepts-workbook`, `duckdb-vectors-guide`, `duckdb-vectors-primitive`, `duckdb-workbook`, `python-api-reference` | v261019 … v261102 |
| `2-injectable-ranking-sql` | Injectable ranking SQL for metadata-aware search | #2| — | `ranking-sql-reference` | v261019 |
| `4-documentation-system` | The documentation site and its guards | #4| #6, #12, #13, #14, #15, #18, #22, #23, #25, #42, #43, #46, #47, #52, #53, #54, #76, #78, #79, #80, #81, #82, #83, #84, #85, #86, #87, #88, #89, #90, #91, #93, #94, #95, #96, #97 | `_include-build-index`, `_include-db-path`, `_include-install`, `_include-mcp-entry`, `communication-kit`, `developer-workbook`, `fit-workbook`, `index`, `quickstart-tutorial`, `register-package-procedure` | v261019 … v261130 |
| `5-developer-toolchain` | The developer toolchain and repository conventions | #5| #3, #8, #9, #20, #21, #27, #31, #44, #67, #68, #74, #92 | — | v261019 … v261130 |
| `7-deployable-examples` | Deployable example agents and end-to-end pings | #7| #16, #24 | `agent-sandbox-kubernetes-guide`, `aws-bedrock-agentcore-guide`, `aws-lambda-guide`, `containerized-agent-guide`, `docker-agent-guide` | v261019 … v261119 |
| `11-chunking-pipeline` | The chunking pipeline: registry, filesystem contract, Markdown and composite | #11| #28, #33, #34, #63 | `chunkers-reference` | v261019 … v261025 |
| `17-mcp-server` | The MCP-over-stdio server | #17| #49, #50, #57 | `mcp-reference` | v261026 … v261103 |
| `19-framework-guides` | Agent-framework integration guides | #19| — | `connect-guide`, `hermes-guide`, `langchain-guide`, `langgraph-guide`, `n8n-guide`, `pydantic-ai-guide`, `strands-agent-guide` | v261019 |
| `26-embedding-backends` | Pluggable embedding backends and the model ladder | #26| #37, #38, #39, #40, #41 | `embedders-reference` | v261024 … v261025 |
| `29-pdf-ingestion` | PDF ingestion with page-aware chunks and local OCR | #29| #30 | — | v261024 |
| `32-agent-kb-recipes` | Knowledge-base setup recipes for agent tools | #32| #45, #55, #58, #77 | `setup-kilo-code-knowledge-base-procedure`, `setup-kiro-knowledge-base-procedure`, `setup-llm-wiki-to-rag-procedure`, `setup-opencode-knowledge-base-procedure`, `setup-rag-procedure` | v261024 … v261130 |
| `51-agent-skill` | The search-duckdb-vectors skill and the machine-readable output contract | #51| — | `agents-reference`, `setup-skills-search-procedure` | v261102 |
| `60-write-path-performance` | Write-path performance: lazy full-text index, batched writes, shared indexes | #60| #56, #59, #61 | `performance-workbook` | v261102 … v261119 |
| `64-tagged-retrieval` | Tagged retrieval: projected and generated tags, and their freshness | #64| #66, #70, #71, #75 | `build-knowledge-base-procedure`, `generate-contextual-tags-procedure`, `inspect-knowledge-base-procedure`, `project-tags-in-embeddings-procedure`, `tagged-retrieval-background-workbook`, `tagged-retrieval-results-workbook`, `tagged-retrieval-workbook`, `troubleshoot-retrieval-procedure` | v261119 … v261130 |
| `65-retrieval-evaluation` | Retrieval evaluation: questions, judging, audit and scoring | #65| — | `evaluate-retrieval-procedure`, `metainformation-evaluation-procedure`, `metainformation-results-workbook`, `reproduce-tagged-retrieval-procedure` | v261119 … v261130 |
| `69-transcode-skill` | The transcode-to-markdown skill | #69| — | `transcode-to-markdown-procedure` | v261119 |
| `72-sidematter` | Sidematter: produced metadata beside each document | #72| #73 | `tags-reference` | v261127 … v261130 |
| `98-flat-cli-manifest` | One flat CLI driven by a .duckdb-vectors.yaml manifest | #98| #35, #36 | `cli-reference`, `configuration-reference`, `manifest-reference` | v261130 |
| `901-bedrock-batch` | Bedrock batch jobs for embeddings and generation | — (synthetic)| — | — | v261130 |

## Issue ledger

Every closed issue, its classification and its unit. `primary` opens the unit;
`covered` means the unit's spec already speaks for this issue.

| # | State | Title | Unit | Role |
| --- | --- | --- | --- | --- |
| 1 | closed | Bootstrap duckdb-vectors: embeddable semantic-search building block for a... | `1-core-hybrid-search` | primary |
| 2 | closed | Metadata-aware search via injectable ranking SQL | `2-injectable-ranking-sql` | primary |
| 3 | closed | Add contributor onboarding: CONTRIBUTING, issue and PR templates | `5-developer-toolchain` | covered |
| 4 | closed | Build comprehensive documentation: primitive, guides, workbooks, procedures | `4-documentation-system` | primary |
| 5 | closed | Add a lean Makefile for common developer tasks | `5-developer-toolchain` | primary |
| 6 | closed | Move developer documentation into an indexed workbook; slim CONTRIBUTING | `4-documentation-system` | covered |
| 7 | closed | Add end-to-end ping scripts for Docker, Lambda, and AgentCore | `7-deployable-examples` | primary |
| 8 | closed | Verify type annotations with mypy in the lint pipeline | `5-developer-toolchain` | covered |
| 9 | closed | Set up PyPI Trusted Publishing so tagged releases publish automatically | `5-developer-toolchain` | covered |
| 10 | closed | Batteries-included install: core fastembed + typer, and Markdown frontmat... | `1-core-hybrid-search` | covered |
| 11 | closed | Add a minimal chunker registry mirroring the embedder registry | `11-chunking-pipeline` | primary |
| 12 | closed | Publish a VitePress documentation site on GitHub Pages | `4-documentation-system` | covered |
| 13 | closed | Fix 404s: use absolute GitHub links from docs to examples artefacts | `4-documentation-system` | covered |
| 14 | closed | Fix documentation lint errors: MD012 blanks and a garbled link label | `4-documentation-system` | covered |
| 15 | closed | Align the user guide with the README: config, embedders, chunkers, inject... | `4-documentation-system` | covered |
| 16 | closed | Rename the Docker agent example/guide to containerized agent | `7-deployable-examples` | covered |
| 17 | closed | Add MCP-over-stdio server (duckdb-vectors mcp) and a Docker Agent integra... | `17-mcp-server` | primary |
| 18 | closed | Polish the README: site coverage, Pages links, and a hero image | `4-documentation-system` | covered |
| 19 | closed | Add per-framework integration guides for popular agent frameworks | `19-framework-guides` | primary |
| 20 | closed | Rename workflows to action-oriented names and prune the legacy Pages pipe... | `5-developer-toolchain` | covered |
| 21 | closed | Release v261019 to PyPI | `5-developer-toolchain` | covered |
| 22 | closed | Remove explicit header anchors from documentation pages; let VitePress ow... | `4-documentation-system` | covered |
| 23 | closed | Foster agent-driven discovery and adoption: llms.txt, AGENTS.md, and a re... | `4-documentation-system` | covered |
| 24 | closed | Add Docker Agent RAG to the README alternatives | `7-deployable-examples` | covered |
| 25 | closed | Engineering guidance: in-process/stdio vs HTTP MCP latency, and container... | `4-documentation-system` | covered |
| 26 | closed | Augment embedding options: multilingual size ladder, custom-model hook, a... | `26-embedding-backends` | primary |
| 27 | closed | Rename VitePress documentation Makefile targets to <verb>-documentation | `5-developer-toolchain` | covered |
| 28 | closed | Revise the chunker contract for recursive filesystem traversal with lifec... | `11-chunking-pipeline` | covered |
| 29 | closed | Add PDF ingestion: per-page text, local OCR for scanned pages, page-aware... | `29-pdf-ingestion` | primary |
| 30 | closed | Add real-document PDF extraction fixtures and non-regression tests | `29-pdf-ingestion` | covered |
| 31 | closed | Add make coverage: HTML test-coverage report opened in the browser | `5-developer-toolchain` | covered |
| 32 | closed | Set up a local knowledge base in Kilo Code (VS Code) over stdio MCP | `32-agent-kb-recipes` | primary |
| 33 | closed | Add a composite chunker: index mixed-type folders in one pass | `11-chunking-pipeline` | covered |
| 34 | closed | Composite chunker by default and MIME-type file matching; drop the single... | `11-chunking-pipeline` | covered |
| 35 | closed | Add a --version flag to the CLI showing the tag-derived package version | `98-flat-cli-manifest` | covered |
| 36 | closed | Add a --version flag to the CLI showing the tag-derived package version | `98-flat-cli-manifest` | covered |
| 37 | closed | Load Qwen via the hf: backend: opt-in integration test, coverage lift, an... | `26-embedding-backends` | covered |
| 38 | closed | Generalize the hf: loader to load any HF ONNX embedder (external-data + d... | `26-embedding-backends` | covered |
| 39 | closed | Benchmark Qwen via the generalized hf: loader and fill the performance-gu... | `26-embedding-backends` | covered |
| 40 | closed | Prefer a baked-in sentence_embedding output over re-pooling last_hidden_s... | `26-embedding-backends` | covered |
| 41 | closed | Benchmark EmbeddingGemma via the hf: loader and add a performance-guide row | `26-embedding-backends` | covered |
| 42 | closed | Align README and index.md with the performance engineering; re-measure th... | `4-documentation-system` | covered |
| 43 | closed | Make Markdown and PDF indexing clear across README and the entry-point docs | `4-documentation-system` | covered |
| 44 | closed | Dead-code sweep over src/ (vulture + make prune), with an honest chunk() ... | `5-developer-toolchain` | covered |
| 45 | closed | Surface the Kilo Code knowledge base as a fourth use case in README and i... | `32-agent-kb-recipes` | covered |
| 46 | closed | Link to PyPI inline at every CLI/install point across the docs pages | `4-documentation-system` | covered |
| 47 | closed | Add a VitePress editLink so every docs page links to its GitHub source | `4-documentation-system` | covered |
| 48 | closed | Remove the read-only store concept package-wide | `1-core-hybrid-search` | covered |
| 49 | closed | Auto-index on mcp startup via --index, launched with uvx (zero-setup MCP) | `17-mcp-server` | covered |
| 50 | closed | Enrich MCP tool descriptions for agent selection, and return metadata fro... | `17-mcp-server` | covered |
| 51 | closed | Add a search-duckdb-vectors agent skill, and make --output {json,yaml} th... | `51-agent-skill` | primary |
| 52 | closed | Refocus AGENTS.md on agentic instructions and refresh stale content | `4-documentation-system` | covered |
| 53 | closed | Contribute duckdb-vectors to HOL-Guard as an MCP server profile | `4-documentation-system` | covered |
| 54 | closed | Link repo and PyPI to the Boring Steps blog post | `4-documentation-system` | covered |
| 55 | closed | Integrate a knowledge base in Kiro via MCP and a global skill | `32-agent-kb-recipes` | covered |
| 56 | closed | Share one index across concurrent MCP sessions; set DuckDB 2.0 baseline | `60-write-path-performance` | covered |
| 57 | closed | Keep the embedding model loaded across MCP tool calls | `17-mcp-server` | covered |
| 58 | closed | Surface the Kiro knowledge base use case in README and index.md | `32-agent-kb-recipes` | covered |
| 59 | closed | Refresh the performance guide with indexing and MCP figures; split the be... | `60-write-path-performance` | covered |
| 60 | closed | Rebuild the full-text index once per batch of writes, not on every put_ve... | `60-write-path-performance` | primary |
| 61 | closed | Batch vector writes: one DELETE and one INSERT per batch instead of two s... | `60-write-path-performance` | covered |
| 62 | open | Write and submit an InfoQ article on the performance lessons learnt engin... | — | not retrofitted |
| 63 | closed | Index Markdown pages whose front matter holds a date | `11-chunking-pipeline` | covered |
| 64 | closed | Tagged retrieval: inject frontmatter-projected tags into chunk embeddings... | `64-tagged-retrieval` | primary |
| 65 | closed | Tagged retrieval, take two: reproduce Contextual Retrieval with an offlin... | `65-retrieval-evaluation` | primary |
| 66 | closed | Rename the curation front matter key from llm to retrieval | `64-tagged-retrieval` | covered |
| 67 | closed | Regroup prompts, examples and benchmarks; add src/development for shared ... | `5-developer-toolchain` | covered |
| 68 | closed | Name test modules after the location of the code they test | `5-developer-toolchain` | covered |
| 69 | closed | Add a skill transcode-to-markdown to convert PDF, Word, OpenDocument and ... | `69-transcode-skill` | primary |
| 70 | closed | Document the knowledge base path: build, tag and inspect, with a tagged r... | `64-tagged-retrieval` | covered |
| 71 | closed | Detect stale section tags in CI with a fingerprint per section | `64-tagged-retrieval` | covered |
| 72 | closed | Sidematter: keep produced metadata in a YAML file next to each document | `72-sidematter` | primary |
| 73 | closed | Tag PDF files with kb-context and kb-tags, into their sidematter | `72-sidematter` | covered |
| 74 | closed | Review and optimize pyproject.toml: SPDX license, Beta status, classifiers | `5-developer-toolchain` | covered |
| 75 | closed | Measure tags that cost nothing: title, headings, path and existing front ... | `64-tagged-retrieval` | covered |
| 76 | closed | Rewrite the tagged retrieval docs around the problem, in layers of solution | `4-documentation-system` | covered |
| 77 | closed | Add use case: Knowledge base in OpenCode | `32-agent-kb-recipes` | covered |
| 78 | closed | Make the documentation site progressive for newcomers | `4-documentation-system` | covered |
| 79 | closed | docs: regroup the sidebar by reader journey and use plain labels | `4-documentation-system` | covered |
| 80 | closed | docs: replace the adoption procedure with a simple communication kit | `4-documentation-system` | covered |
| 81 | closed | docs: turn the home page into a short landing page and slim the README | `4-documentation-system` | covered |
| 82 | closed | docs: add a 5-minute quickstart tutorial with a self-made corpus | `4-documentation-system` | covered |
| 83 | closed | docs: add "Is it for me?" and "Core concepts" pages for newcomers | `4-documentation-system` | covered |
| 84 | closed | docs: create flat reference pages and single-source shared fragments | `4-documentation-system` | covered |
| 85 | closed | docs: split the long mixed pages into one content type each | `4-documentation-system` | covered |
| 86 | closed | docs: add a Connect overview page and plain titles for recipes | `4-documentation-system` | covered |
| 87 | closed | docs: guard the new structure with generated llms.txt, link checks and pa... | `4-documentation-system` | covered |
| 88 | closed | docs: regroup the sidebar and replace the adoption page with a communicat... | `4-documentation-system` | covered |
| 89 | closed | docs: give newcomers a front door — landing page, fit, concepts and a 5-m... | `4-documentation-system` | covered |
| 90 | closed | docs: write each fact once — reference pages, page splits and a Connect o... | `4-documentation-system` | covered |
| 91 | closed | docs: guard the documentation structure with generated llms.txt, link che... | `4-documentation-system` | covered |
| 92 | closed | Support the pytest mark wip with make test-wip and an AGENTS.md convention | `5-developer-toolchain` | covered |
| 93 | closed | docs: restructure the sidebar into foldable groups whose names start with... | `4-documentation-system` | covered |
| 94 | closed | docs: drop the tables of contents from page bodies and rely on the outlin... | `4-documentation-system` | covered |
| 95 | closed | docs: give each genre one heading sequence, and match page titles to side... | `4-documentation-system` | covered |
| 96 | closed | docs: take the "Moved to" stub sections out of live pages, and remove ove... | `4-documentation-system` | covered |
| 97 | closed | docs(site): use a square cartoon as the home page hero image | `4-documentation-system` | covered |
| 98 | closed | One flat CLI for the knowledge base, driven by a .duckdb-vectors.yaml man... | `98-flat-cli-manifest` | primary |
| 99 | open | Sidematter keys use a different slug than section_path, dropping tags and... | — | not retrofitted |
| 100 | open | Adopt the Spec Kit process layer with the Gherkin extension | — | not retrofitted |

## Documentation ledger

| Page | Unit |
| --- | --- |
| `_include-build-index.md` | `4-documentation-system` |
| `_include-db-path.md` | `4-documentation-system` |
| `_include-install.md` | `4-documentation-system` |
| `_include-mcp-entry.md` | `4-documentation-system` |
| `agent-sandbox-kubernetes-guide.md` | `7-deployable-examples` |
| `agents-reference.md` | `51-agent-skill` |
| `aws-bedrock-agentcore-guide.md` | `7-deployable-examples` |
| `aws-lambda-guide.md` | `7-deployable-examples` |
| `build-knowledge-base-procedure.md` | `64-tagged-retrieval` |
| `chunkers-reference.md` | `11-chunking-pipeline` |
| `cli-reference.md` | `98-flat-cli-manifest` |
| `communication-kit.md` | `4-documentation-system` |
| `concepts-workbook.md` | `1-core-hybrid-search` |
| `configuration-reference.md` | `98-flat-cli-manifest` |
| `connect-guide.md` | `19-framework-guides` |
| `containerized-agent-guide.md` | `7-deployable-examples` |
| `developer-workbook.md` | `4-documentation-system` |
| `docker-agent-guide.md` | `7-deployable-examples` |
| `duckdb-vectors-guide.md` | `1-core-hybrid-search` |
| `duckdb-vectors-primitive.md` | `1-core-hybrid-search` |
| `duckdb-workbook.md` | `1-core-hybrid-search` |
| `embedders-reference.md` | `26-embedding-backends` |
| `evaluate-retrieval-procedure.md` | `65-retrieval-evaluation` |
| `fit-workbook.md` | `4-documentation-system` |
| `generate-contextual-tags-procedure.md` | `64-tagged-retrieval` |
| `hermes-guide.md` | `19-framework-guides` |
| `index.md` | `4-documentation-system` |
| `inspect-knowledge-base-procedure.md` | `64-tagged-retrieval` |
| `langchain-guide.md` | `19-framework-guides` |
| `langgraph-guide.md` | `19-framework-guides` |
| `manifest-reference.md` | `98-flat-cli-manifest` |
| `mcp-reference.md` | `17-mcp-server` |
| `specs/108-section-attributes/metainformation-evaluation-procedure.md` | `108-section-attributes` |
| `specs/108-section-attributes/metainformation-results-workbook.md` | `108-section-attributes` |
| `n8n-guide.md` | `19-framework-guides` |
| `performance-workbook.md` | `60-write-path-performance` |
| `project-tags-in-embeddings-procedure.md` | `64-tagged-retrieval` |
| `pydantic-ai-guide.md` | `19-framework-guides` |
| `python-api-reference.md` | `1-core-hybrid-search` |
| `quickstart-tutorial.md` | `4-documentation-system` |
| `ranking-sql-reference.md` | `2-injectable-ranking-sql` |
| `register-package-procedure.md` | `4-documentation-system` |
| `specs/64-tagged-retrieval/reproduce-tagged-retrieval-procedure.md` | `64-tagged-retrieval` |
| `setup-kilo-code-knowledge-base-procedure.md` | `32-agent-kb-recipes` |
| `setup-kiro-knowledge-base-procedure.md` | `32-agent-kb-recipes` |
| `setup-llm-wiki-to-rag-procedure.md` | `32-agent-kb-recipes` |
| `setup-opencode-knowledge-base-procedure.md` | `32-agent-kb-recipes` |
| `setup-rag-procedure.md` | `32-agent-kb-recipes` |
| `setup-skills-search-procedure.md` | `51-agent-skill` |
| `strands-agent-guide.md` | `19-framework-guides` |
| `specs/64-tagged-retrieval/tagged-retrieval-background-workbook.md` | `64-tagged-retrieval` |
| `specs/64-tagged-retrieval/tagged-retrieval-results-workbook.md` | `64-tagged-retrieval` |
| `tagged-retrieval-workbook.md` | `64-tagged-retrieval` |
| `tags-reference.md` | `72-sidematter` |
| `transcode-to-markdown-procedure.md` | `69-transcode-skill` |
| `troubleshoot-retrieval-procedure.md` | `64-tagged-retrieval` |

## CHANGES.md release mapping

Each release section of `CHANGES.md` decomposes into the units above: v261019 seeds
`1`, `2`, `4`, `5`, `7`, `11`, `19`; v261024–v261025 add `26`, `29`, `32`, `51` work and
`98`'s `--version`; v261026–v261103 shape `17`, `51`, `60`; v261119–v261127 build
`64`, `65`, `69`, `72`; v261130 lands `98` and `901`; `Unreleased` carries the #99 fix
and this retrofit under `4`/`5`-adjacent process entries (`#100`).
