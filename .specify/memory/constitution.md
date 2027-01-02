# duckdb-vectors Constitution

**Version**: 1.5.0 | **Ratified**: 2026-12-02 | **Last Amended**: 2027-01-02

## Core Principles

### I. Frugal and embeddable
A local DuckDB file with hybrid vector + exact-token search, no external vector
database. Prefer the stdlib and existing dependencies; a new runtime dependency
is a deliberate choice, recorded in `pyproject.toml` and justified in the commit
body. A dependency that a core format reader needs ships in the core install,
like the PDF stack and the office readers; a heavy or alternative backend (ML
models, alternate converters, provider SDKs) stays behind an optional extra.

### II. Retrieval quality is a measured ladder
Fix wrong-document results in four layers, ordered by cost: project metadata that
already exists (`--tag-field`), measure on the project's own queries
(`evaluate-retrieval`), generate tags with a model (`annotate`, into sidematter
files), keep them fresh in CI (`annotate --check`). A knowledge base's settings live
once in its `.duckdb-vectors.yaml` manifest; definitions of sidematter and reserved
keys live once, in the tags reference — link, never restate.

### III. House code conventions
Flat `src/duckdb_vectors/` layout, kept — never "fixed". Pydantic v2 `BaseModel`
for data classes, never `@dataclass`. `X | None`, never `Optional[X]`;
88-character lines; ruff and mypy clean. Run venv tools with
`UV_NO_SYNC=1 uv run`, never `.venv/bin/` paths or `source .venv/bin/activate`:
the same command works on Linux, macOS and Windows. Inject an optional boto3
`session` into boto-dependent code.

`typescript/` is the second shipped package: an SDK that gives the answers of the
Python one. It reads in web pages, and writes notes in Node. Its sources run in
Node without a build, so they avoid the syntax that needs a transformation. The
type check is strict. A new runtime dependency is justified in the commit body, as
in Python.

### IV. The verification gate is non-negotiable
`make lint` (python, typescript, markdown, documentation, dockerfile) and
`make test`, which runs both packages, before any claim of done; behavioural
changes also get an end-to-end check (index a folder, then `search`/`status`, or
exercise the affected path). User-facing text changes rebuild the docs. Single-module changes go inline; worktrees and review loops are
reserved for multi-file or high-risk work (architecture, cross-cutting refactors,
schema or embedder/chunker-registry changes).

A change of what the Python package answers when it searches, filters or reads
comes with its case in the conformance set, and the TypeScript SDK follows in the
same change.

### V. Tag-driven releases with a trace
The version comes from the `vYYMMDD` git tag via hatch-vcs — no checked-in
version string, in Python or in TypeScript; pushing a tag publishes to PyPI.
`CHANGES.md` is written at release time from the commit history, never during feature work; what a user
must know goes in the commit body. New tests enter through a `wip` mark
(`pytestmark = pytest.mark.wip` or `@pytest.mark.wip`) and `make test-wip`; no
`wip` mark survives a commit.

### VI. Documentation discipline
Pages are flat `documentation/{topic}-{genre}.md` files with a `description`, a
sidebar entry and a word budget; `make lint` enforces the rules. The user guide and
quickstart are the user-facing source of truth; AGENTS.md links to them instead of
restating. `documentation/public/llms.txt` is never hand-edited.

## Spec-Driven Workflow

- `specs/<issue>-<slug>/` hold working documents; the tests and
  `documentation/` pages stay the durable truth.
- The installed Spec Kit commands are listed in `.opencode/commands/`; the
  agent-bdd commands come from the agent-bdd extension
  (bernard357/pytest-agent-bdd#36). A spec area left unclear stays a `# TODO`,
  never a guessed step.
- A scenario needs an agent in the loop. Feature files in `features/` describe
  what a coding agent does with the MCP tools, one file per journey, bound by
  `tests/test_features_*.py`. Every deterministic check is a plain unit test.
- A requirement is covered by a unit test that cites it, or by a scenario.
  `make converge` accepts both.

## Governance

This constitution supersedes preference: plans and tasks are evaluated against
it, and violations enter the loop as appended tasks rather than silent drift. A
principle is clarified with a PATCH or MINOR bump, never silently reinterpreted;
a change of intent is a MAJOR redefinition. Amendments require a version bump
here and a matching update to AGENTS.md; CHANGES.md records the amendment at
release time, like any other change.
