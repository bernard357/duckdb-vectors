---
description: "Prerequisites, conventions and workflow for contributors to duckdb-vectors."
budget: 3200
---
# Developer workbook

For contributors: prerequisites, setup, the Makefile workflow, testing,
principles, and how changes land.

See also the [Core concepts](concepts-workbook.md) and the
[Design decisions](design-decisions-workbook.md).

## What are good first contributions?

You do not need to understand the whole codebase to help:

- __Add an embedding backend__ — the main extension point; see
  [below](#how-do-i-add-an-embedding-backend).
- __Add a chunker__ — for a format not covered well yet; see
  [below](#how-do-i-add-a-chunker).
- __Improve the docs__ — clarify a page, add a worked example agent under
  `src/`, or document a pattern.
- __Share a ranking recipe__ — a neat injectable `vector_sql` / `text_sql` for
  scoping or decay.
- __Report a rough edge__ — a clear issue with a minimal reproduction.

If unsure, open an issue first.

## What principles should a change follow?

Contributions land fastest when they fit the project's shape:

- __Do one thing well.__ This is a retrieval building block — store, index,
  search. Generation, prompting, and LLM orchestration belong in the harness.
- __Boring, composable technology.__ Prefer the standard library and DuckDB's
  own features over new dependencies. Heavy dependencies belong behind an
  optional extra.
- __Framework-agnostic.__ No hard dependency on a specific agent framework.
- __Read-mostly and fast.__ The serving path only queries the index, and answers
  in tens of milliseconds.

## How do I add an embedding backend?

The embedder registry is the main extension point. A backend is a small class
exposing `model_identifier`, `dimensions`, and `embed(texts)`, registered with
`register_embedder(name, factory)`. It can be open or closed, local or cloud —
the registry is designed for a growing set. See `src/duckdb_vectors/embedders/`
for the hashing, fastembed, and Bedrock examples, and keep heavy dependencies
behind an optional extra in `pyproject.toml`.

The core `huggingface:<repo-id>` backend (`embedders/huggingface.py`) loads the large
majority of ONNX embedding exports on the Hub across four graph shapes, all
handled additively so no working model regresses:

- __Simple encoders__ — `input_ids` / `attention_mask` (/ `token_type_ids`)
  feeding a `last_hidden_state` output (bge, e5, sentence-transformers).
- __External-data ONNX__ — larger exports whose weights sit in a sibling
  `model.onnx_data`. `snapshot_download` fetches the ONNX folder, and the
  loader copies the real files into one directory so the ONNX runtime finds the
  data file beside the graph; `hf_hub_download` of the single file would
  symlink the graph away from its data file ("External data path escapes model
  directory").
- __Decoder-style graphs__ — Qwen3-Embedding and relatives that declare
  `position_ids` and per-layer `past_key_values.*` cache inputs. The loader
  feeds `position_ids` synthesized from the attention mask (`cumsum − 1`,
  clamped at 0, int64), feeds zero-length cache tensors shaped
  `[batch, kv_heads, 0, head_dim]` with `kv_heads` / `head_dim` read as
  concrete ints from `session.get_inputs()` shapes (never hardcoded), and then
  selects the hidden-state output by name from `session.get_outputs()` —
  preferring `last_hidden_state`, else the first float output that is neither
  `logits` nor a `present.*` cache output — before pooling. The opt-in `model`
  test loads `onnx-community/Qwen3-Embedding-0.6B-ONNX` (external-data +
  decoder, 1024-dimensional `last_hidden_state`).
- __Full-pipeline exports__ — sentence-transformers models (EmbeddingGemma and
  relatives) that bake pooling and dense projection heads into the graph and
  expose a final 2-D `sentence_embedding` output beside `last_hidden_state`.
  The loader prefers that pooled output (matched by name, then any 2-D float
  output) and returns it as-is without re-pooling, so the embedding carries the
  model's dense heads instead of a bare mean-pool of the backbone — reading
  `last_hidden_state` here would be a silently wrong embedding. The opt-in
  `model` test loads `onnx-community/embeddinggemma-300m-ONNX` (768-dimensional
  `sentence_embedding`).

## How do I add a chunker?

Subclass `FilesystemChunker` and declare a `mimetypes` frozenset of the MIME
types the chunker claims (for example `frozenset({"application/pdf"})`), then
implement `chunk_file(path)` — read one file and yield its chunks with stable
ids. The base `handles(path)` resolves a path's MIME type via the stdlib
`mimetypes.guess_type` and matches it against the declared set, so a chunker
claims files by MIME type rather than by suffix; `handles` stays overridable as
a hook for refining matching when MIME detection is ambiguous. The base provides
the recursive `chunk_folder` walk, sets each chunk's `locator` from its
folder-relative path, and gives no-op defaults for the three lifecycle hook pairs
(`begin_indexing` / `end_indexing`, `begin_folder` / `end_folder`,
`begin_file` / `end_file`). The run-level pair is where to acquire and release an
expensive resource once — for example the planned PDF chunker will load a local
OCR engine in `begin_indexing` and release it in `end_indexing`, then emit one
chunk per page from `chunk_file`.

The text-level `chunk(text, source)` method stays available for feeding raw text
directly. See `src/duckdb_vectors/chunkers/` for the base and the markdown
chunker, and pass your chunker to `index_folder` or the store.

Once registered with `register_chunker`, a new chunker participates in the
`composite` chunker for free: `composite` dispatches matching files to it with
no extra wiring, so a mixed-format folder picks up your format automatically.

## What are the documentation conventions?
Documentation lives in `documentation/`, GitHub-Flavored Markdown with mermaid
(no ASCII art), ATX sentence-case headers, and fenced code blocks. The layout is
flat: every page is a `documentation/{topic}-{genre}.md` file, and there is no
sub-folder. `make lint` enforces the rules below with `make lint-documentation`.
- __One content type per page__: teach, guide, list steps, explain, or state facts.
- __The genre is the suffix of the name, and the use case decides the sidebar
  group.__ After `Get started`, one group per use case, then documents, retrieval
  quality, references, choices and community.

  | Genre | Content |
  | --- | --- |
  | `-tutorial` | Learn by doing, with one guaranteed outcome |
  | `-guide` | Teach by example for one platform or framework |
  | `-procedure` | Numbered steps toward one result |
  | `-workbook` | Questions and answers, concepts, choices |
  | `-reference` | Facts to look up, written once |

- __The record of a measure is not a page.__ It goes to the `specs/` folder of its
  feature, and `evidence-workbook.md` sums it up in one line.
- __Each genre has one heading sequence.__ A step reads `Step N: <verb> <object>`,
  with a colon. The closing section is `Next steps` on every reading page and
  `See also` on a reference. The H1 equals the sidebar label, without the genre
  suffix; a page whose title is longer than its label sets `sidebar_label:` in
  its front matter.

  | Genre | Sequence |
  | --- | --- |
  | `-tutorial` | introduction, `Step N: <verb> <object>`, `Next steps` |
  | `-guide` | `When should I use <X>?` (optional), `What you will build`, `What do you need?`, `Step N: <verb> <object>`, `Verify <...>`, `The MCP alternative` (optional), `Next steps` |
  | `-procedure` | introduction, `What do you need?`, `Step N: <verb> <object>`, optional question headings, `Next steps` |
  | `-workbook` | question headings only, plus an optional `Glossary`, then `Next steps` |
  | `-reference` | noun headings for the facts, then `See also` |

- __Each use case opens with one page__, a complete path that links to the owner
  of each detail: `manage-knowledge-with-agent-procedure` (search your own files),
  `index-code-base-procedure` (legacy system), `package-folder-for-rag-procedure`
  (agent that knows its job), `typescript-sdk-guide` (web page). What is not ready
  is marked as a preview, with a link to its issue.
- __MCP, CLI, Python and TypeScript have the same place__: a reference,
  a check in `scripts/docs_surfaces_check.py`, and a column in `connect-guide.md`. Tabs keep the order CLI, Python, MCP, TypeScript.
  The home page shows one path, MCP, and links to the three others.
- __Platform pages carry a provider prefix__, such as `aws-lambda-guide.md`.
- __Shared steps live in `_include-*.md` fragments.__ A fragment is not a page:
  it starts with no heading, is excluded from the build, and is pulled in with a
  VitePress include.
- __Every page is in the sidebar__, in `documentation/.vitepress/sidebar.json`.
- __One page owns each fact.__ A feature updates the page that owns the fact, and
  others link to it. Add a page only for a new question of a reader, named in the
  commit body.
- __Every page has a one-line `description`__ in its front matter. It feeds the
  search, the social cards and the generated `documentation/public/llms.txt`.
  Never edit `llms.txt` by hand: run `scripts/docs_llms_txt.py`.
- __Option tables and signatures are generated__ by `make build-documentation`
  and checked by `make lint`.
- __No table of contents in the body.__ The "On this page" aside shows it. A page
  opens with one or two sentences that say what the reader gets, then its first
  section.
- __Every page stays under its word budget__, counted on the body without front
  matter and fenced code: 600 words for `index.md`, 1,200 for `*-tutorial.md`,
  2,500 for the others. `budget:` in the front matter sets an exception.
- __No "Moved to" sections.__ When a section moves, delete it and add its old
  anchor to `documentation/.vitepress/redirects.json`, as `"page#old": "page#new"`,
  or `"page": "page#new"` for a whole page.
- __The examples run.__ `scripts/docs_examples_check.py`, part of
  `make lint-documentation`, runs every `sql` block on a small database, loads
  every manifest, and compares tool lists and field names with the code. Leave out
  a block that cannot run with `<!-- example: skip, <reason> -->` on the line
  before it.
- __Links and anchors are checked on the built site__ by
  `scripts/docs_link_check.py`, which `make build-documentation` runs. It also
  checks that every target of `redirects.json` exists.
## How do I open a good pull request?

- Keep each pull request focused on a single change.
- Write a clear description: what changed and why.
- Match the surrounding style; Ruff decides formatting.
- Update the README or docstrings when you change behavior.
- Run `make lint` and `make test` first; both should pass.
- Be kind in review.

## How do I report an issue?

Open an issue with what you expected and what happened, a minimal snippet or
steps to reproduce, and your Python version plus how the store was configured
(backend, and whether the file is writable).

## What are the prerequisites?

Install these before running `make setup`. uv is the one prerequisite
`make setup` cannot do without: it checks the others are present and installs
the rest. The same `Makefile` runs on Linux, macOS and Windows.

| Tool | Why | How to install |
| --- | --- | --- |
| [uv](https://docs.astral.sh/uv/) | Installs Python 3.12, creates the venv from `uv.lock`, runs the tools, builds | `curl -LsSf https://astral.sh/uv/install.sh \| sh`, `brew install uv`, or `winget install astral-sh.uv` |
| Git Bash and GNU make (Windows only) | Run the `Makefile` with the same shell as Linux and macOS | [Git for Windows](https://gitforwindows.org/), then `choco install make` or `winget install ezwinports.make`; run `make` from Git Bash |
| [Docker](https://docs.docker.com/get-docker/) | Builds and runs the example container agents | Docker Desktop, or your package manager |
| [Node.js](https://nodejs.org/) + npm | 22.18 or later. Checks and tests `typescript/`, validates the skills, and provides markdownlint-cli | nodejs.org, nvm, or your package manager |
| [hadolint](https://github.com/hadolint/hadolint) | Lints the example Dockerfiles | Per your platform — see the [hadolint install guide](https://github.com/hadolint/hadolint#install) (binary release, `hadolint/hadolint` Docker image, or a native package) |

Ruff and pytest are not prerequisites — `make setup` installs them into the
virtual environment via the `[dev]` extra.

## What does each Makefile target do?

Run `make` with no target to list them all. The essentials:

- `make setup` — check prerequisites, create the `.venv`, install tooling
- `make lint` — Ruff, mypy, TypeScript, skills, Markdown, and Dockerfile checks
- `make test` — the pytest suite, then the tests of `typescript/`
- `make test-browsers BROWSERS=chrome` — the TypeScript SDK in a real browser
- `make test-wip` — only the tests marked `wip`
- `make coverage` — the pytest suite under coverage, writing the HTML report
- `make serve-coverage` — serve the HTML coverage report in a browser
- `make converge` — assess the active feature's spec, code and documentation, and write `specs/NNN-<slug>/convergence.md`
- `make format` — apply Ruff formatting
- `make push` — rebase onto `main`, then push
- `make build` — build the wheel and sdist with uv
- `make clean` — remove build artifacts and caches (including `*.out`)

## Where does each kind of file go?

| Folder | Holds | Rule |
| --- | --- | --- |
| `src/duckdb_vectors/` | the package | the only code shipped in the wheel |
| `typescript/` | the read-only TypeScript SDK, with its tests | shipped to npm, never in the wheel; [how to release it](https://github.com/bernard357/duckdb-vectors/blob/main/CONTRIBUTING.md#release-the-typescript-sdk) |
| `src/development/` | helpers shared by tests, benchmarks and scripts: paths, dataset loaders, test helpers | importable everywhere through the editable install, never imported by the package |
| `src/<example>/` | runnable example agents, one folder each with its code, `requirements.txt` and `Dockerfile`: `docker-rag-agent`, `containerized-agent`, `lambda-rag-agent`, `agentcore-rag-agent`, `huggingface-embedder`, `pdf-index`, `skill-registry` | hyphenated names, so they never shadow an importable package; not shipped in the wheel |
| `tests/` | the pytest suite and its own small fixtures | |
| `scripts/` | every runnable command: `benchmark_*.py`, the `ping_*` end-to-end checks, maintenance utilities | run from the repository root with `python -m scripts.<name>` or a `make` target |
| `fixtures/` | passive data only: sample pages (`markdown/`, `tagged/`), PDFs, sample manifests (`manifests/`), CloudFormation templates, the Docker Agent config, a template `Dockerfile` (`docker-template/`) | no code: a `.py` or `.sh` file belongs in `src/` or `scripts/` |
| `documentation/` | the VitePress site | |
| `tmp/` | local outputs: downloaded datasets, benchmark results, curation work folders | ignored by git |

## How do I set up a development environment?

```shell
$ git clone https://github.com/bernard357/duckdb-vectors.git
$ cd duckdb-vectors
$ make setup   # checks prerequisites, creates the venv, installs tooling
```

`make setup` runs `check-prerequisites`, then `setup-python` (`uv sync` from `uv.lock` with the `bedrock` and `dev` extras, on the Python of `.python-version` unless you pass `PYTHON_VERSION=3.13`), `setup-typescript` (`npm ci` in `typescript/`) and `setup-markdownlint` (npm). `setup-hadolint` only checks whether hadolint is present. Run `make setup-python` for the Python environment alone.

## What does the lint cover?

```shell
$ make lint        # ruff check + ruff format --check + mypy, tsc, skills, markdownlint, hadolint
```

Python (Ruff lint and format, plus mypy type checking over `src/duckdb_vectors`
via `[tool.mypy]`), Markdown (markdownlint via `.markdownlint.json`), and
Dockerfiles (hadolint via `.hadolint.yaml`). mypy verifies the type annotations
the package ships behind its `py.typed` marker. Use `make format` to apply
Python formatting.

`make lint-skills` validates `skills/` with `@govcraft/agent-skills`, downloaded at the first run. To try a skill before a release, in another project: `gh skill install <this folder> <skill> --from-local --agent claude-code`. Never run `gh skill publish` without `--dry-run`: its tag would publish the package.

## How do I run the tests?

```shell
$ make test        # pytest -q, then node --test in typescript/
```

Every target runs its tools with `uv run`, which finds them in `.venv/bin` or
`.venv/Scripts`, and exports `UV_NO_SYNC=1` so a target never changes the
environment: run `make setup` again after you edit the dependencies. The
`integrate` workflow runs `make setup`, `make lint` and `make test` on Ubuntu
with Python 3.12, 3.13 and 3.14, and on Windows with 3.12 in Git Bash. It also
installs the wheel with `pip`. Any failure fails the build.

The suite uses the `hashing` backend, so it needs no model and no network.
Add a test for any behavior
you change or add; the suite under `tests/` shows the patterns (temp-file
DuckDB fixtures, deterministic embeddings).

A test module is named after the location of the code it tests: the path under
`src/`, or from the repository root for `scripts/`, with `/` replaced by `_` and
`.py` dropped. `tests/test_duckdb_vectors_config.py` tests
`src/duckdb_vectors/config.py`, `tests/test_duckdb_vectors_chunkers.py` the
`chunkers/` package as a whole, and `tests/test_duckdb_vectors_manifest.py` tests
`src/duckdb_vectors/manifest.py`. A second module for the same file adds a suffix, as in
`test_duckdb_vectors_store_ranking_sql.py`. Put the tests of a new module in the
test module of that name, and helpers several test modules share in
`src/development/` (pytest fixtures in `tests/conftest.py`).

To iterate on a few tests, mark them with `pytestmark = pytest.mark.wip` at the
top of the test module, or `@pytest.mark.wip` on one test, then run
`make test-wip`. Remove the marks once the tests pass: CI fails when a `wip` mark
is left in `tests/`.

One test is held out of this default run by the `model` marker: an opt-in
end-to-end test that downloads the real `onnx-community/Qwen3-Embedding-0.6B-ONNX`
export through the `huggingface:` backend and embeds text (external-data + decoder graph,
1024-dimensional output). `make test` runs `-m "not model"` so it stays offline
and fast; the model test never fires there. Run it explicitly when you want to
exercise the real download, external-data co-location, ONNX session, tokenizer,
position_ids / empty-KV-cache plumbing, and last-token-pooling path:

```shell
$ uv run pytest -m model   # downloads the model once (HF-cached), then embeds
```

It downloads a multi-hundred-MB model on first run and is skipped (not failed)
when the model cannot be fetched, so a disconnected run degrades to a skip. It
is also picked up automatically by `make coverage`, which runs unfiltered.

## How do I measure test coverage?

```shell
$ make coverage        # pytest --cov, write htmlcov/, print the term summary
$ make serve-coverage  # serve htmlcov/ over HTTP and open it in the browser
```

`make coverage` runs the same suite under `pytest-cov` (in the `[dev]` extra),
scoped to `src/duckdb_vectors` with line and branch measurement. It prints a
`term-missing` summary, writes an HTML report to `htmlcov/`, and then exits.

`make serve-coverage` serves `htmlcov/` over a local HTTP server and opens it in
your browser — click into a file to see which lines and branches the tests
never hit. It uses HTTP because the pages need `localStorage`,
which browsers block on a `file://` origin.
The server picks a free port on `127.0.0.1`, runs in the foreground, and prints
its URL; stop it with Ctrl-C.

The report is advisory: there is no `--cov-fail-under` gate, so `make coverage`
never fails on a low number. Both `htmlcov/` and the `.coverage` data file are
gitignored and removed by `make clean`.

## How does the converge loop keep the spec, the code and the documentation consistent?

`make converge` compares three artifacts: the spec is the intent, the tests, the
feature files and the CLI are the executable truth, and `documentation/` is the
durable prose. It assesses one feature, the folder in `.specify/feature.json` or
the one passed as an argument, and writes its snapshot to
`specs/NNN-<slug>/convergence.md`.

```shell
$ make converge
$ uv run python -m scripts.converge specs/141-repository-as-corpus --check
$ uv run python -m scripts.converge --only coverage --only generated
```

`--check` prints the report without writing it, `--only` restricts the run to
one detector (repeatable), `--json` prints the assessment, and `--docs-db` /
`--embeddings` tune the documentation index that the semantic passes search.
The exit code is 0 when everything converged, 1 when a finding is open and 2 on
a missing input. `make` returns 2 for any failure, so a commit gate runs the
script.

Four detectors fill the ledger: coverage compares the FR ids of the spec with
those that tests and scenarios cite; generated surfaces compare the manifest
schema, `llms.txt` and the CLI reference with what the code produces; vocabulary searches `documentation/` for each FR and reports
the ones no top page mentions; contradiction checks the commands, flags,
`DUCKDB_VECTORS_*` variables and paths that candidate pages claim against the
CLI, the settings and the filesystem.

A unit test cites a requirement with a mark that names the spec:

```python
@pytest.mark.requirement("170-mcp-data-surface", "FR-020")
```

A scenario, only for what an agent does with the MCP tools, uses an `@FR-xxx`
tag and the `# Source:` line of its file. `COV-SHARED` means another spec.

Each finding carries a stable id, a gap type, a severity, one authority and one
target, so one drift never gives two opposing tasks: a documented command that
no longer exists is a documentation task, a stale spec is amended. Accept a
finding by adding `- <ID> -- <reason>` under `## Accepted`, kept by the next run.
The loop only reports: it fixes nothing.

## Next steps

- [Design decisions](design-decisions-workbook): the building blocks you will touch.
- [Python API reference](python-api-reference): the public surface to keep stable.
- [Release the MCP server](release-mcp-procedure), [validate the Windows MSI](validate-windows-msi-procedure).
- [Communication kit](communication-kit): talk about a release.
