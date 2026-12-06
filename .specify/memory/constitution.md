# duckdb-vectors Constitution

**Version**: 1.0.1 | **Ratified**: 2026-12-02 | **Last Amended**: 2026-12-06

## Core Principles

### I. Frugal and embeddable
A local DuckDB file with hybrid vector + exact-token search, no external vector
database. Prefer the stdlib and existing dependencies; a new runtime dependency is a
deliberate choice, recorded in `pyproject.toml` and justified in CHANGES.md.

### II. Retrieval quality is a measured ladder
Fix wrong-document results in four layers, ordered by cost: project metadata that
already exists (`--tag-field`), measure on the project's own queries
(`evaluate-retrieval`), generate tags with a model (`annotate`, into sidematter
files), keep them fresh in CI (`annotate --check`). A knowledge base's settings live
once in its `.duckdb-vectors.yaml` manifest; definitions of sidematter and reserved
keys live once, in the tags reference — link, never restate.

### III. House code conventions
Flat `src/duckdb_vectors/` layout, kept — never "fixed". Pydantic v2 `BaseModel` for
data classes, never `@dataclass`. `X | None`, never `Optional[X]`; 88-character
lines; ruff and mypy clean. Invoke venv binaries directly, never activate. Inject an
optional boto3 `session` on boto-dependent code (the Bedrock embedder).

### IV. The verification gate is non-negotiable
`make lint` (python, markdown, documentation, dockerfile) and `make test` before any
claim of done; behavioural changes also get an end-to-end check (index a folder,
then `search`/`report`, or exercise the affected path). User-facing text changes
rebuild the docs. Single-module changes go inline; worktrees and review loops are
reserved for multi-file or high-risk work (architecture, cross-cutting refactors,
schema or embedder/chunker-registry changes).

### V. Tag-driven releases with a trace
The version comes from the `vYYMMDD` git tag via hatch-vcs — no checked-in version
string; pushing a tag publishes to PyPI. Changes are recorded in `CHANGES.md` under
`## Unreleased`. New tests enter through `pytestmark = pytest.mark.wip` and
`make test-wip`; no `wip` mark survives a commit.

### VI. Documentation discipline
Pages are flat `documentation/{topic}-{genre}.md` files with a `description`, a
sidebar entry and a word budget; `make lint` enforces the rules. The user guide and
quickstart are the user-facing source of truth; AGENTS.md links to them instead of
restating. `documentation/public/llms.txt` is never hand-edited.

## Spec-Driven Workflow

- `specs/NNN-<short-name>/` hold working documents; the tests and `documentation/`
  pages stay the durable truth.
- Acceptance scenarios drafted by `speckit.agent-bdd.draft` (bernard357/pytest-agent-bdd#36)
  become feature files in `features/` that run under `make test`; a spec area left
  unclear stays a `# TODO`, never a guessed step. `speckit.agent-bdd.scaffold` binds
  their steps and `speckit.agent-bdd.verify` reports requirements no scenario covers.

## Governance

This constitution supersedes preference: plans and tasks are evaluated against it,
and violations enter the loop as appended tasks rather than silent drift. Principles
I–IV are invariant. Amendments require a version bump here, a matching update to
AGENTS.md house conventions, and a CHANGES.md entry.
