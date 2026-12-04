# AGENTS.md — developing duckdb-vectors

`duckdb-vectors` is a frugal, embeddable semantic-search building block for agentic systems: hybrid vector + exact-token search over a local DuckDB file, no external vector database. This file is for an agent or agentic IDE **working in this repository**.

For what the package is and how to **use** it — installation, the `VectorStore` SDK entry point, the `duckdb-vectors mcp` tool surface, the CLI verbs, and the embedding and chunking backends — see the [five-minute quickstart](https://bernard357.github.io/duckdb-vectors/quickstart-tutorial) and the [user guide](https://bernard357.github.io/duckdb-vectors/duckdb-vectors-guide) on the documentation site (sources in `documentation/quickstart-tutorial.md` and `documentation/duckdb-vectors-guide.md`). Do not restate that material here; link to it so the files never drift apart.

## The Makefile is the toolbox

Drive common tasks through `make`; do not call the underlying tools directly:

- `make` — list common targets
- `make setup` — check prerequisites and install the Python + Node toolchain into a local `.venv`
- `make lint` / `make format` — check / apply ruff, mypy, markdownlint, hadolint
- `make test` — run the pytest suite
- `make test-wip` — run only the tests marked `wip`
- `make coverage` — run the suite under coverage
- `make build` — build the wheel and sdist (version from the git tag via hatch-vcs)
- `make build-documentation` / `make serve-documentation` — build / preview the VitePress site

Requirements: Python 3.12+ and [`uv`](https://docs.astral.sh/uv/); Node.js for the VitePress docs and `markdownlint`; `hadolint` for the Dockerfiles.

## For AI agents: how to implement changes

Prefer implementing single-file or single-module changes inline — edit the files directly against the existing `.venv`, run `make lint` and `make test` to verify, and commit. Reserve a full multi-step workflow (worktree, planner, implement-and-review loop) for multi-file or genuinely high-risk work (new architecture, cross-cutting refactors, schema or embedder/chunker-registry changes). The verification gate is non-negotiable either way: never claim a change works without running the lint/test gate, and for a behavioral change run an end-to-end check (index a folder, then `search`/`report`, or exercise the affected code path). When UI-facing or user-facing text changes, rebuild the docs with `make build-documentation`. Flag when a task looks borderline so a reviewed workflow can be chosen deliberately.

## The feature trail (Spec Kit)

Feature work runs the Spec Kit loop on `main`: `/speckit.specify` → `/speckit.plan` → `/speckit.tasks` → `/speckit.implement`, with `/speckit.converge` to reconcile drift and the constitution (`.specify/memory/constitution.md`) as the phase gate. Past features are retrofitted under `specs/` as `specs/<issue-or-9NN>-<slug>/spec.md`; every closed issue and documentation page maps to a unit in `.specify/memory/retrofit-map.md`. Accepted specs can be drafted to Gherkin with `/speckit.gherkin.draft`. Claude Code and pi run the same loop through `.claude/skills/speckit-*/` and `.pi/prompts/speckit.*.md`; OpenCode also discovers the Claude skills, so its list shows both `/speckit.*` and the `speckit-*` skills. The generated command files are never hand-edited and sit outside `MARKDOWN_FILES`; refresh them with `specify integration upgrade` instead. The trail supplements the guidance above — it does not replace the verification gate.

## Git workflow

- Never auto-commit or auto-stage — stage specific files only.
- Always load the `write-git-commit` skill before committing — it drafts the message, shows it, and waits for approval.

## House conventions

Conventions that are agent-facing and not already in the user guide:

- **Flat `src/` layout.** The package lives in `src/duckdb_vectors/` (a `src` layout). Do not "fix" it to a nested or top-level-package layout.
- **Invoke venv binaries directly** — `.venv/bin/ruff`, `.venv/bin/pytest`, `.venv/bin/mypy` — never `source .venv/bin/activate`.
- **pydantic v2 `BaseModel` for data classes** — never `@dataclass`.
- **`X | None`, never `Optional[X]`.** 88-character lines; ruff + mypy clean.
- **Inject an optional boto3 `session` parameter** on every boto-dependent function or class (the Bedrock embedder), defaulting to a module-level or default session.
- **Prefer stdlib and the existing dependencies** — a new runtime dependency is a deliberate choice, recorded in `pyproject.toml`.
- **Tag-driven releases.** The version comes from the git `vYYMMDD` tag via hatch-vcs; there is no checked-in version string. Pushing a tag publishes to PyPI. Record changes in `CHANGES.md` under `## Unreleased`.
- **TDD with `wip`.** Mark the tests you are working on with `pytestmark = pytest.mark.wip` in the test file, or `@pytest.mark.wip` on a single test. Iterate with `make test-wip`, and remove every mark before committing. CI fails when a `wip` mark is left in `tests/`.
- **Documentation.** Pages are flat `documentation/{topic}-{genre}.md` files, each with a `description`, a sidebar entry and a word budget. The rules are in the [developer workbook](documentation/developer-workbook.md#what-are-the-documentation-conventions), and `make lint` enforces them. Never edit `documentation/public/llms.txt` by hand.

## Project structure

```text
duckdb-vectors/
├── src/duckdb_vectors/   # the package (src layout)
│   ├── store.py          # the VectorStore API (hybrid vector + BM25, RRF fusion)
│   ├── indexer.py        # folder → DuckDB index, with etag reuse
│   ├── mcp_server.py     # the MCP-over-stdio server
│   ├── config.py         # Settings / DUCKDB_VECTORS_* env
│   ├── models.py         # Chunk / SearchResult pydantic models
│   ├── etag.py           # compute_etag content fingerprint
│   ├── py.typed          # ships type information
│   ├── chunkers/         # pluggable chunkers (markdown, pdf, composite default)
│   │                     # and the sidematter reader they share
│   ├── embedders/        # pluggable embedders (local, huggingface, bedrock, hashing)
│   ├── manifest.py       # the .duckdb-vectors.yaml manifest: models, discovery, JSON Schema
│   ├── cli/              # the flat duckdb-vectors command line, one module per family
│   ├── generation/       # generation engines (bedrock, anthropic, openai, fake) and prompts
│   ├── batch/            # Bedrock batch jobs for embeddings and generation
│   ├── annotation/       # annotate, move-tags-to-*, front matter and sidematter helpers
│   └── evaluation/       # questions, judging, audit, evaluate-retrieval, metrics
├── src/development/      # helpers shared by tests, benchmarks and scripts (not shipped)
├── src/<example>/        # runnable example agents: docker-rag-agent, lambda-rag-agent, ...
├── tests/                # pytest suite
├── documentation/        # the VitePress site
├── skills/               # agent skills (e.g. search-duckdb-vectors)
├── fixtures/             # passive data only: sample pages, PDFs, prompts, configs
├── scripts/              # benchmark_*.py, docs checks, end-to-end pings, maintenance
├── pyproject.toml        # metadata, deps, tag-driven version (hatch-vcs)
└── Makefile              # the task toolbox
```

The tree names the load-bearing modules an agent routinely edits, not every leaf, so routine additions do not falsify it.

## Retrieval quality

A search that returns the right kind of passage from the wrong document is fixed in four layers, ordered by cost: project the metadata that already exists (`--tag-field`), measure on your own queries (`evaluate-retrieval`), generate contextual tags with a model (`annotate`, written to sidematter files), and keep them fresh in continuous integration (`annotate --check`). The settings of a knowledge base live in its `.duckdb-vectors.yaml` manifest, defined once in `documentation/manifest-reference.md`. Start from `documentation/troubleshoot-retrieval-procedure.md`, which leads to the procedures of each layer. Sidematter and the reserved keys are defined once, in `documentation/tags-reference.md`; link to it and do not define them again.

## Pointers

- Documentation site: <https://bernard357.github.io/duckdb-vectors/>
- PyPI project: <https://pypi.org/project/duckdb-vectors/>
