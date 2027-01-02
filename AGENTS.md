# AGENTS.md — developing duckdb-vectors

`duckdb-vectors` is a frugal, embeddable semantic-search building block for
agents: hybrid vector + exact-token search over a local DuckDB file, with no
external vector database. This file is for an agent working **in this
repository**. To learn how to **use** the package, read the
[quickstart](documentation/quickstart-tutorial.md) and the
[core concepts](documentation/concepts-workbook.md). Link to them and don't
restate them here. The binding principles are in the
[constitution](.specify/memory/constitution.md). The developer reference is the
[developer workbook](documentation/developer-workbook.md).

## Git workflow

- Ticket provider: GitHub. File and track work as GitHub issues in this repository (`gh issue`).
- Stay on the current branch: never create or switch branches unless asked.
  Run `make rebase` to resync with the trunk at any time.
- Do not push until the user asks; then publish with `make push`.
- Never stage everything: stage specific files only.
- Load the `write-git-commit` skill before committing. It drafts a conventional
  commit (`type(scope): subject`, then `refs #N`, `fixes #N` or `closes #N`),
  shows it, and waits for approval.

## Verification gate

- Drive tasks through `make` (run `make` alone to list targets). Run venv
  tools with `UV_NO_SYNC=1 uv run` (`uv run pytest`, `uv run ruff`), never
  `.venv/bin/` paths or `source .venv/bin/activate`: the same command works on
  Linux, macOS and Windows.
- Never claim a change is done before `make lint` and `make test` pass. Both run
  Node for `typescript/`, after `make setup`.
- For a behavioural change, also run an end-to-end check: index a folder, then
  `search` or `status`, or exercise the affected code path.
- When user-facing text changes, run `make build-documentation`.
- Never edit `CHANGES.md` during feature work: it is written at release time
  only, with the `release-github-version` skill, from the commit history. Put
  what a user must know (upgrade steps, breaking changes) in the commit body.

## Tests

- Test first. Mark the tests you work on with `pytestmark = pytest.mark.wip`
  (module) or `@pytest.mark.wip` (one test) and iterate with `make test-wip`.
  Remove every mark before committing: CI fails on a `wip` mark left in
  `tests/`.
- Name a test module after the code it tests: `src/duckdb_vectors/config.py`
  is tested in `tests/test_duckdb_vectors_config.py`.
- Tests use the `hashing` embedder: no network, no model download. The `model`
  marker is excluded from `make test`.
- A change of what Python answers when it searches, filters or reads, or of the
  notes that it writes, comes with its case in
  `scripts/make_conformance_set.py`, and with the same change in `typescript/`.
- In TypeScript, a test is `typescript/tests/<module>.test.ts`. It starts with
  `// Source: specs/<spec folder>/spec.md`, and a title ends with the
  requirements that it checks: `test("reads a slug [FR-014]", …)`.

## Feature work (Spec Kit)

- Run a feature through `/speckit.specify` → `/speckit.plan` →
  `/speckit.tasks` → `/speckit.implement`, with `/speckit.converge` to
  reconcile drift. Specs live in `specs/<issue>-<slug>/`. Never create a git
  branch for a feature.
- A requirement is checked by a plain unit test, marked
  `@pytest.mark.requirement("<spec folder>", "FR-xxx")`. `make converge`
  reports the requirements that nothing cites.
- A scenario needs an agent in the loop: write a feature file only for what a
  coding agent does with the MCP tools, one file per journey, never one per
  user story. When a function call, a command or a tool call can check it,
  write a unit test instead.
- For such a journey, `/speckit.agent-bdd.draft` sorts the requirements, waits
  for your choice, then writes the scenarios to `features/`, tagged `@FR-xxx`;
  `/speckit.agent-bdd.scaffold` stubs the unbound steps in
  `tests/test_features_*.py` and registers the tags;
  `/speckit.agent-bdd.verify` reports the requirements that no unit test or
  scenario cites.
  Leave an unclear step as a `# TODO`, never a guessed step.
- Small, single-module changes don't need the loop: edit, pass the gate,
  commit.

## House conventions

- Keep the `src/duckdb_vectors/` layout; don't "fix" it.
- Pydantic v2 `BaseModel` for data classes, never `@dataclass`.
- `X | None`, never `Optional[X]`. 88-character lines; ruff and mypy clean.
- Give boto-dependent code an optional, injectable boto3 `session`.
- In `typescript/`, avoid the syntax that needs a transformation (enums,
  parameter properties): Node runs the sources as they are.
- Prefer the stdlib and existing dependencies. A new runtime dependency is a
  deliberate choice, justified in the commit body: a core format reader ships
  in the core install, a heavy or alternative backend goes behind an optional
  extra in `pyproject.toml`.
- The version comes from the `vYYMMDD` git tag (hatch-vcs). Never write a
  version string. Pushing a tag publishes to PyPI: tag only when asked.

## Where files go

- `src/duckdb_vectors/` is the shipped Python package, and `typescript/` the
  SDK for npm: it reads in web pages, and writes notes in Node. What needs Node
  stays in `typescript/src/node/`. Nothing else is shipped. `src/development/` holds
  helpers for tests and scripts. `src/<example>/` holds example agents.
- `scripts/` holds every runnable command; run with `python -m scripts.<name>`.
- `fixtures/` holds passive data only, never executable helpers; a sample
  corpus that is never executed is data (see `fixtures/code/README.md`).
- `tmp/` holds local outputs (datasets, benchmark results); git ignores it.
- `notes/` holds session retrospectives.
- Documentation pages are flat `documentation/{topic}-{genre}.md` files; follow
  the [documentation conventions](documentation/developer-workbook.md#what-are-the-documentation-conventions).

## Generated files: never edit by hand

- `documentation/public/llms.txt`
- the option tables and signatures between `<!-- options: … -->` or
  `<!-- signature: … -->` and `<!-- end -->` in `documentation/`
  (`make build-documentation` rewrites them from the code)
- `.claude/skills/speckit-*`, `.opencode/commands/`, `.pi/prompts/`
  (regenerate with `specify integration upgrade`)
- `.specify/extensions/agent-bdd/` (install with `specify extension add`)
